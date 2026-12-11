"""Case lifecycle state machine — SpeedGuard §8.2.

Tracks each violation case from sealed-bundle ingest through final disposition.
Mandatory human adjudication at every gate; no notice is issued without approval.

States (normative):
  REVIEW_PENDING      — awaiting first human review
  REVIEW_VERIFIED     — reviewer verified; eligible for notice issue
  REVIEW_REJECTED     — rejected (defective evidence, wrong plate, etc.)
  REVIEW_ESCALATED    — escalated to senior reviewer
  SENIOR_REVIEW       — senior reviewer adjudicating
  OWNER_NOTICE_ISSUED — K9a owner notice issued (§136A defence window open)
  DRIVER_NOTICE_ISSUED — K9b driver notice issued (post-identity corroboration)
  OWNER_LIABLE        — owner response window lapsed → deemed owner liability
  PAID                — compounding paid, case closed
  APPEALED            — appeal filed, awaiting appeals officer
  CANCELLED           — cancelled (fraud, duplicate, system error)
  CLOSED              — final disposition (paid / appeal-decided / lapsed)

Transitions require human action (reviewer / senior / appeals officer) except:
  OWNER_NOTICE_ISSUED → OWNER_LIABLE (automatic on owner-response-window lapse)

SLA clock: 36 business hours from case.created to notice issue (K13).
"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from enum import Enum
from typing import Optional, Dict, Any


class CaseStatus(str, Enum):
    REVIEW_PENDING = "review_pending"
    REVIEW_VERIFIED = "review_verified"
    REVIEW_REJECTED = "review_rejected"
    REVIEW_ESCALATED = "review_escalated"
    SENIOR_REVIEW = "senior_review"
    OWNER_NOTICE_ISSUED = "owner_notice_issued"
    DRIVER_NOTICE_ISSUED = "driver_notice_issued"
    OWNER_LIABLE = "owner_liable"
    PAID = "paid"
    APPEALED = "appealed"
    CANCELLED = "cancelled"
    CLOSED = "closed"


class CaseEvent(str, Enum):
    """Events that drive state transitions."""
    REVIEWER_APPROVE = "reviewer_approve"
    REVIEWER_REJECT = "reviewer_reject"
    REVIEWER_ESCALATE = "reviewer_escalate"
    SENIOR_VERIFY = "senior_verify"
    SENIOR_REJECT = "senior_reject"
    ISSUE_OWNER_NOTICE = "issue_owner_notice"
    ISSUE_DRIVER_NOTICE = "issue_driver_notice"
    IDENTITY_CORROBORATED = "identity_corroborated"
    IDENTITY_CORROBORATION_FAILED = "identity_corroboration_failed"
    OWNER_RESPONSE_WINDOW_LAPSE = "owner_response_window_lapse"
    PAYMENT_RECEIVED = "payment_received"
    APPEAL_FILED = "appeal_filed"
    APPEAL_UPHELD = "appeal_upheld"
    APPEAL_CANCELLED = "appeal_cancelled"
    CANCEL_CASE = "cancel_case"
    CLOSE_CASE = "close_case"


# ── Transition matrix: (from_state, event) → to_state ──────────────────────

_TRANSITIONS: dict[tuple[CaseStatus, CaseEvent], CaseStatus] = {
    # Reviewer actions
    (CaseStatus.REVIEW_PENDING, CaseEvent.REVIEWER_APPROVE): CaseStatus.REVIEW_VERIFIED,
    (CaseStatus.REVIEW_PENDING, CaseEvent.REVIEWER_REJECT): CaseStatus.REVIEW_REJECTED,
    (CaseStatus.REVIEW_PENDING, CaseEvent.REVIEWER_ESCALATE): CaseStatus.REVIEW_ESCALATED,

    # Senior reviewer actions
    (CaseStatus.REVIEW_ESCALATED, CaseEvent.SENIOR_VERIFY): CaseStatus.REVIEW_VERIFIED,
    (CaseStatus.REVIEW_ESCALATED, CaseEvent.SENIOR_REJECT): CaseStatus.REVIEW_REJECTED,

    # Notice issue (human adjudicator)
    (CaseStatus.REVIEW_VERIFIED, CaseEvent.ISSUE_OWNER_NOTICE): CaseStatus.OWNER_NOTICE_ISSUED,

    # Identity corroboration (post-K9a driver furnishing)
    (CaseStatus.OWNER_NOTICE_ISSUED, CaseEvent.IDENTITY_CORROBORATED): CaseStatus.DRIVER_NOTICE_ISSUED,
    (CaseStatus.OWNER_NOTICE_ISSUED, CaseEvent.IDENTITY_CORROBORATION_FAILED): CaseStatus.OWNER_NOTICE_ISSUED,
    (CaseStatus.OWNER_NOTICE_ISSUED, CaseEvent.OWNER_RESPONSE_WINDOW_LAPSE): CaseStatus.OWNER_LIABLE,

    # Owner liability path
    (CaseStatus.OWNER_LIABLE, CaseEvent.PAYMENT_RECEIVED): CaseStatus.PAID,
    (CaseStatus.OWNER_LIABLE, CaseEvent.APPEAL_FILED): CaseStatus.APPEALED,
    (CaseStatus.OWNER_LIABLE, CaseEvent.CANCEL_CASE): CaseStatus.CANCELLED,

    # Driver notice path
    (CaseStatus.DRIVER_NOTICE_ISSUED, CaseEvent.PAYMENT_RECEIVED): CaseStatus.PAID,
    (CaseStatus.DRIVER_NOTICE_ISSUED, CaseEvent.APPEAL_FILED): CaseStatus.APPEALED,
    (CaseStatus.DRIVER_NOTICE_ISSUED, CaseEvent.CANCEL_CASE): CaseStatus.CANCELLED,

    # Appeal resolution
    (CaseStatus.APPEALED, CaseEvent.APPEAL_UPHELD): CaseStatus.CLOSED,
    (CaseStatus.APPEALED, CaseEvent.APPEAL_CANCELLED): CaseStatus.CLOSED,
    (CaseStatus.APPEALED, CaseEvent.PAYMENT_RECEIVED): CaseStatus.PAID,

    # Terminal closures
    (CaseStatus.PAID, CaseEvent.CLOSE_CASE): CaseStatus.CLOSED,
    (CaseStatus.CANCELLED, CaseEvent.CLOSE_CASE): CaseStatus.CLOSED,
    (CaseStatus.REVIEW_REJECTED, CaseEvent.CLOSE_CASE): CaseStatus.CLOSED,
}

# States from which notice issue is allowed
_NOTICE_ISSUE_ALLOWED = {
    CaseStatus.REVIEW_VERIFIED,   # owner notice (K9a)
    CaseStatus.OWNER_NOTICE_ISSUED,  # driver notice (K9b, post-corroboration)
}

# Terminal states
_TERMINAL_STATES = {
    CaseStatus.PAID, CaseStatus.APPEALED, CaseStatus.CANCELLED, CaseStatus.CLOSED,
}

# SLA: business hours from case.created to notice issue (K13 clock)
SLA_BUSINESS_HOURS = 36


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _add_business_hours(start_iso: str, hours: int) -> str:
    """Add N business hours (Mon-Fri 09:00-18:00, excluding weekends) to an ISO timestamp."""
    start = datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
    remaining = hours
    current = start

    # Move to start of next business day if outside hours/weekend
    def _next_business_morning(dt: datetime) -> datetime:
        while dt.weekday() >= 5 or dt.hour >= 18 or dt.hour < 9:
            # Advance to next day 09:00
            dt = dt.replace(hour=9, minute=0, second=0, microsecond=0) + timedelta(days=1)
            while dt.weekday() >= 5:
                dt = dt + timedelta(days=1)
        return dt

    current = _next_business_morning(current)

    while remaining > 0:
        day_end = current.replace(hour=18, minute=0, second=0, microsecond=0)
        seconds_left_today = (day_end - current).total_seconds() / 3600.0
        if seconds_left_today <= 0:
            current = _next_business_morning(day_end)
            continue
        use_hours = min(remaining, seconds_left_today)
        current = current + timedelta(hours=use_hours)
        remaining -= use_hours
        if remaining > 0:
            current = _next_business_morning(current)

    return current.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


@dataclass
class CaseRecord:
    """A single violation case through its full lifecycle."""

    case_id: str
    item_id: str
    bundle_id: str
    event_id: str
    device_id: str
    site_id: str
    status: CaseStatus = CaseStatus.REVIEW_PENDING

    # Timestamps
    created_at: str = field(default_factory=_utc_now)
    updated_at: str = field(default_factory=_utc_now)
    sla_deadline: Optional[str] = None  # SLA deadline for notice issue
    reviewed_at: Optional[str] = None
    senior_reviewed_at: Optional[str] = None
    notice_issued_at: Optional[str] = None
    closed_at: Optional[str] = None

    # Actors
    reviewer_id: Optional[str] = None
    senior_reviewer_id: Optional[str] = None
    appeals_officer_id: Optional[str] = None

    # Reasoning
    reviewer_notes: Optional[str] = None
    rejection_reason: Optional[str] = None
    escalation_reason: Optional[str] = None
    senior_notes: Optional[str] = None
    appeal_reason: Optional[str] = None

    # Identity corroboration (K9b)
    identity_corroborated: bool = False
    corroboration_method: Optional[str] = None  # "1:1", "1:N", "none"
    driver_identity: Optional[dict] = None

    # Notice references
    owner_notice_id: Optional[str] = None
    driver_notice_id: Optional[str] = None

    # Payment / appeal
    payment_received_at: Optional[str] = None
    challan_id: Optional[str] = None

    # SLA breach tracking
    sla_breached: bool = False
    sla_breach_at: Optional[str] = None

    # Metadata snapshot
    metadata: dict = field(default_factory=dict)

    # Transition history (audit trail)
    history: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "caseId": self.case_id,
            "itemId": self.item_id,
            "bundleId": self.bundle_id,
            "eventId": self.event_id,
            "deviceId": self.device_id,
            "siteId": self.site_id,
            "status": self.status.value,
            "createdAt": self.created_at,
            "updatedAt": self.updated_at,
            "slaDeadline": self.sla_deadline,
            "reviewedAt": self.reviewed_at,
            "seniorReviewedAt": self.senior_reviewed_at,
            "noticeIssuedAt": self.notice_issued_at,
            "closedAt": self.closed_at,
            "reviewerId": self.reviewer_id,
            "seniorReviewerId": self.senior_reviewer_id,
            "appealsOfficerId": self.appeals_officer_id,
            "reviewerNotes": self.reviewer_notes,
            "rejectionReason": self.rejection_reason,
            "escalationReason": self.escalation_reason,
            "seniorNotes": self.senior_notes,
            "appealReason": self.appeal_reason,
            "identityCorroborated": self.identity_corroborated,
            "corroborationMethod": self.corroboration_method,
            "driverIdentity": self.driver_identity,
            "ownerNoticeId": self.owner_notice_id,
            "driverNoticeId": self.driver_notice_id,
            "paymentReceivedAt": self.payment_received_at,
            "challanId": self.challan_id,
            "slaBreached": self.sla_breached,
            "slaBreachAt": self.sla_breach_at,
            "metadata": self.metadata,
            "history": self.history,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "CaseRecord":
        return cls(
            case_id=d["caseId"],
            item_id=d["itemId"],
            bundle_id=d["bundleId"],
            event_id=d["eventId"],
            device_id=d["deviceId"],
            site_id=d["siteId"],
            status=CaseStatus(d.get("status", "review_pending")),
            created_at=d.get("createdAt", ""),
            updated_at=d.get("updatedAt", ""),
            sla_deadline=d.get("slaDeadline"),
            reviewed_at=d.get("reviewedAt"),
            senior_reviewed_at=d.get("seniorReviewedAt"),
            notice_issued_at=d.get("noticeIssuedAt"),
            closed_at=d.get("closedAt"),
            reviewer_id=d.get("reviewerId"),
            senior_reviewer_id=d.get("seniorReviewerId"),
            appeals_officer_id=d.get("appealsOfficerId"),
            reviewer_notes=d.get("reviewerNotes"),
            rejection_reason=d.get("rejectionReason"),
            escalation_reason=d.get("escalationReason"),
            senior_notes=d.get("seniorNotes"),
            appeal_reason=d.get("appealReason"),
            identity_corroborated=d.get("identityCorroborated", False),
            corroboration_method=d.get("corroborationMethod"),
            driver_identity=d.get("driverIdentity"),
            owner_notice_id=d.get("ownerNoticeId"),
            driver_notice_id=d.get("driverNoticeId"),
            payment_received_at=d.get("paymentReceivedAt"),
            challan_id=d.get("challanId"),
            sla_breached=d.get("slaBreached", False),
            sla_breach_at=d.get("slaBreachAt"),
            metadata=d.get("metadata", {}),
            history=d.get("history", []),
        )

    def _record_transition(self, event: CaseEvent, actor: Optional[str], notes: Optional[str],
                           from_status: CaseStatus, to_status: CaseStatus):
        self.history.append({
            "event": event.value,
            "actor": actor,
            "notes": notes,
            "from": from_status.value,
            "to": to_status.value,
            "at": _utc_now(),
        })
        self.updated_at = _utc_now()


class CaseLifecycle:
    """Case lifecycle state machine with JSON persistence.

    Each case is created from an adjudication ReviewItem when the bundle
    completes ingest. Human reviewers drive transitions through the state
    machine. Terminal states: paid, appealed, cancelled, closed.
    """

    def __init__(self, storage_path: Optional[str] = None):
        self.storage_path = storage_path
        self.cases: dict[str, CaseRecord] = {}
        self.order: list[str] = []

        if storage_path and os.path.exists(storage_path):
            self._load()

    # ── Creation ──────────────────────────────────────────────────────────

    def create_case(self, item_id: str, bundle_id: str, event_id: str,
                    device_id: str, site_id: str,
                    metadata: Optional[dict] = None,
                    sla_business_hours: int = SLA_BUSINESS_HOURS) -> CaseRecord:
        """Create a new case in REVIEW_PENDING state."""
        case_id = str(uuid.uuid4())
        case = CaseRecord(
            case_id=case_id,
            item_id=item_id,
            bundle_id=bundle_id,
            event_id=event_id,
            device_id=device_id,
            site_id=site_id,
            status=CaseStatus.REVIEW_PENDING,
            metadata=metadata or {},
        )
        # Set SLA deadline (36 business hours from creation)
        case.sla_deadline = _add_business_hours(case.created_at, sla_business_hours)
        case._record_transition(CaseEvent.REVIEWER_APPROVE, None, "Case created",
                                CaseStatus.REVIEW_PENDING, CaseStatus.REVIEW_PENDING)

        self.cases[case_id] = case
        self.order.append(case_id)
        if self.storage_path:
            self._persist()
        return case

    # ── Query ─────────────────────────────────────────────────────────────

    def get(self, case_id: str) -> Optional[CaseRecord]:
        return self.cases.get(case_id)

    def get_by_item(self, item_id: str) -> Optional[CaseRecord]:
        for cid in self.order:
            if self.cases[cid].item_id == item_id:
                return self.cases[cid]
        return None

    def get_pending_review(self) -> list[CaseRecord]:
        """Cases awaiting first human review (REVIEW_PENDING)."""
        return [self.cases[cid] for cid in self.order
                if self.cases[cid].status == CaseStatus.REVIEW_PENDING]

    def get_escalated(self) -> list[CaseRecord]:
        """Cases awaiting senior reviewer (REVIEW_ESCALATED)."""
        return [self.cases[cid] for cid in self.order
                if self.cases[cid].status == CaseStatus.REVIEW_ESCALATED]

    def get_awaiting_notice(self) -> list[CaseRecord]:
        """Cases verified and ready for notice issue (REVIEW_VERIFIED)."""
        return [self.cases[cid] for cid in self.order
                if self.cases[cid].status == CaseStatus.REVIEW_VERIFIED]

    def get_sla_breached(self) -> list[CaseRecord]:
        """Cases past SLA deadline that haven't had a notice issued."""
        now = _utc_now()
        return [self.cases[cid] for cid in self.order
                if self.cases[cid].status in {CaseStatus.REVIEW_VERIFIED,
                                               CaseStatus.OWNER_NOTICE_ISSUED}
                and self.cases[cid].sla_deadline
                and now > self.cases[cid].sla_deadline]

    def get_all(self) -> list[CaseRecord]:
        return [self.cases[cid] for cid in self.order]

    def stats(self) -> dict:
        counts: dict[str, int] = {s.value: 0 for s in CaseStatus}
        for c in self.cases.values():
            counts[c.status.value] = counts.get(c.status.value, 0) + 1
        return {
            "total": len(self.cases),
            "byStatus": counts,
            "slaBreached": len(self.get_sla_breached()),
            "pendingReview": counts.get("review_pending", 0),
            "readyForNotice": counts.get("review_verified", 0),
            "escalated": counts.get("review_escalated", 0),
        }

    # ── Transitions ───────────────────────────────────────────────────────

    def _check_sla_breach(self, case: CaseRecord):
        if (case.sla_deadline and _utc_now() > case.sla_deadline
                and case.status not in _TERMINAL_STATES
                and case.status not in {CaseStatus.OWNER_NOTICE_ISSUED,
                                         CaseStatus.DRIVER_NOTICE_ISSUED,
                                         CaseStatus.OWNER_LIABLE}):
            if not case.sla_breached:
                case.sla_breached = True
                case.sla_breach_at = _utc_now()

    def transition(self, case_id: str, event: CaseEvent, actor: str,
                   notes: Optional[str] = None,
                   extra: Optional[dict] = None) -> CaseRecord:
        """Drive a state transition. Returns the updated CaseRecord."""
        case = self.cases.get(case_id)
        if not case:
            raise KeyError(f"Case {case_id} not found")

        if case.status in _TERMINAL_STATES:
            raise ValueError(f"Case {case_id} is already terminal ({case.status.value})")

        key = (case.status, event)
        if key not in _TRANSITIONS:
            raise ValueError(
                f"No transition from {case.status.value} on event {event.value}"
            )

        from_status = case.status
        to_status = _TRANSITIONS[key]

        # Apply state-specific side effects
        now = _utc_now()
        if event == CaseEvent.REVIEWER_APPROVE:
            case.reviewer_id = actor
            case.reviewer_notes = notes
            case.reviewed_at = now
        elif event == CaseEvent.REVIEWER_REJECT:
            case.reviewer_id = actor
            case.rejection_reason = notes or "rejected"
            case.reviewed_at = now
        elif event == CaseEvent.REVIEWER_ESCALATE:
            case.reviewer_id = actor
            case.escalation_reason = notes
        elif event == CaseEvent.SENIOR_VERIFY:
            case.senior_reviewer_id = actor
            case.senior_notes = notes
            case.senior_reviewed_at = now
        elif event == CaseEvent.SENIOR_REJECT:
            case.senior_reviewer_id = actor
            case.rejection_reason = notes or "rejected by senior"
            case.senior_reviewed_at = now
        elif event == CaseEvent.ISSUE_OWNER_NOTICE:
            case.notice_issued_at = now
        elif event == CaseEvent.IDENTITY_CORROBORATED:
            case.identity_corroborated = True
            case.corroboration_method = (extra or {}).get("method", "1:1")
            case.driver_identity = (extra or {}).get("driver_identity")
        elif event == CaseEvent.IDENTITY_CORROBORATION_FAILED:
            case.identity_corroborated = False
        elif event == CaseEvent.OWNER_RESPONSE_WINDOW_LAPSE:
            pass  # automatic; handled by caller
        elif event == CaseEvent.PAYMENT_RECEIVED:
            case.payment_received_at = now
            case.challan_id = (extra or {}).get("challan_id")
        elif event == CaseEvent.APPEAL_FILED:
            case.appeal_reason = notes
            case.appeals_officer_id = (extra or {}).get("appeals_officer_id")
        elif event == CaseEvent.APPEAL_UPHELD:
            case.appeals_officer_id = actor
        elif event == CaseEvent.APPEAL_CANCELLED:
            case.appeals_officer_id = actor
        elif event == CaseEvent.CANCEL_CASE:
            case.rejection_reason = notes or "cancelled"
        elif event == CaseEvent.CLOSE_CASE:
            case.closed_at = now

        # Record transition and update status
        case._record_transition(event, actor, notes, from_status, to_status)
        case.status = to_status

        # Re-check SLA after transition
        self._check_sla_breach(case)

        if self.storage_path:
            self._persist()
        return case

    # ── Persistence ───────────────────────────────────────────────────────

    def _persist(self):
        if not self.storage_path:
            return
        os.makedirs(os.path.dirname(self.storage_path) if os.path.dirname(self.storage_path) else ".", exist_ok=True)
        data = {
            "cases": [c.to_dict() for c in self.cases.values()],
            "order": self.order,
        }
        with open(self.storage_path, "w") as f:
            json.dump(data, f, indent=2)

    def _load(self):
        with open(self.storage_path, "r") as f:
            data = json.load(f)
        self.cases = {d["caseId"]: CaseRecord.from_dict(d) for d in data.get("cases", [])}
        self.order = data.get("order", [])
