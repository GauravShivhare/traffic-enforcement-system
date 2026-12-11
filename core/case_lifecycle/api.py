"""Case lifecycle API router — SpeedGuard §8.2 human-in-the-loop case management.

Endpoints:
- POST  /v1/cases                              — create case from review item
- GET   /v1/cases                              — list all cases
- GET   /v1/cases/pending                      — cases awaiting first review
- GET   /v1/cases/escalated                    — cases awaiting senior review
- GET   /v1/cases/ready-for-notice             — cases verified, ready for notice issue
- GET   /v1/cases/sla-breached                 — cases past SLA deadline
- GET   /v1/cases/{case_id}                    — get a case record
- GET   /v1/cases/item/{item_id}               — get case by adjudication item
- POST  /v1/cases/{case_id}/transition         — drive a state transition
- POST  /v1/cases/{case_id}/approve            — reviewer approve
- POST  /v1/cases/{case_id}/reject             — reviewer reject
- POST  /v1/cases/{case_id}/escalate           — reviewer escalate to senior
- POST  /v1/cases/{case_id}/senior-verify      — senior reviewer verify
- POST  /v1/cases/{case_id}/senior-reject      — senior reviewer reject
- POST  /v1/cases/{case_id}/issue-owner-notice — issue owner notice (K9a)
- POST  /v1/cases/{case_id}/corroborate        — identity corroborated (K9b path)
- POST  /v1/cases/{case_id}/corroboration-failed — identity corroboration failed
- POST  /v1/cases/{case_id}/owner-window-lapse — owner response window lapsed
- POST  /v1/cases/{case_id}/pay                — payment received
- POST  /v1/cases/{case_id}/appeal             — appeal filed
- POST  /v1/cases/{case_id}/appeal-decided     — appeal upheld/cancelled
- POST  /v1/cases/{case_id}/cancel             — cancel case
- POST  /v1/cases/{case_id}/close              — close case
- GET   /v1/cases/stats                        — case lifecycle statistics
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import Optional, Any

from .case_states import (
    CaseLifecycle, CaseRecord, CaseStatus, CaseEvent,
    _utc_now, SLA_BUSINESS_HOURS,
)

router = CaseRouter = APIRouter(prefix="/v1/cases", tags=["cases"])

# ── Shared instance injected by main.py ───────────────────────────────────
case_lifecycle: Optional[CaseLifecycle] = None  # type: ignore[assignment]


def set_case_lifecycle(lifecycle: CaseLifecycle):
    global case_lifecycle
    case_lifecycle = lifecycle


# ── Request/response models ──────────────────────────────────────────────

class CreateCaseRequest(BaseModel):
    item_id: str = Field(..., description="Adjudication review item ID")
    bundle_id: str = Field(..., description="Sealed bundle ID")
    event_id: str = Field(..., description="Event ID")
    device_id: str = Field(..., description="Device ID")
    site_id: str = Field(..., description="Site ID")
    metadata: dict = Field(default_factory=dict, description="Violation metadata snapshot")
    sla_business_hours: int = Field(SLA_BUSINESS_HOURS, description="SLA business hours for notice issue")


class TransitionRequest(BaseModel):
    event: Optional[str] = Field(None, description="CaseEvent value driving the transition (overridden by convenience endpoints)")
    actor: str = Field(..., description="Human actor identifier")
    notes: Optional[str] = Field(None, description="Optional notes")
    extra: dict = Field(default_factory=dict, description="Extra event-specific data")


class CaseResponse(BaseModel):
    case_id: str
    item_id: str
    bundle_id: str
    event_id: str
    device_id: str
    site_id: str
    status: str
    created_at: str
    updated_at: str
    sla_deadline: Optional[str] = None
    sla_breached: bool = False


# ── Endpoints ─────────────────────────────────────────────────────────────

@router.post("", response_model=CaseResponse, status_code=201)
async def create_case(req: CreateCaseRequest):
    """Create a new case from an adjudication review item."""
    if not case_lifecycle:
        raise HTTPException(status_code=500, detail="Case lifecycle not initialized")
    case = case_lifecycle.create_case(
        item_id=req.item_id,
        bundle_id=req.bundle_id,
        event_id=req.event_id,
        device_id=req.device_id,
        site_id=req.site_id,
        metadata=req.metadata,
        sla_business_hours=req.sla_business_hours,
    )
    return _to_response(case)


@router.get("", response_model=list[CaseResponse])
async def list_cases():
    """List all cases."""
    if not case_lifecycle:
        raise HTTPException(status_code=500, detail="Case lifecycle not initialized")
    return [_to_response(c) for c in case_lifecycle.get_all()]


@router.get("/pending", response_model=list[CaseResponse])
async def list_pending_review():
    """Cases awaiting first human review (REVIEW_PENDING)."""
    if not case_lifecycle:
        raise HTTPException(status_code=500, detail="Case lifecycle not initialized")
    return [_to_response(c) for c in case_lifecycle.get_pending_review()]


@router.get("/escalated", response_model=list[CaseResponse])
async def list_escalated():
    """Cases awaiting senior reviewer (REVIEW_ESCALATED)."""
    if not case_lifecycle:
        raise HTTPException(status_code=500, detail="Case lifecycle not initialized")
    return [_to_response(c) for c in case_lifecycle.get_escalated()]


@router.get("/ready-for-notice", response_model=list[CaseResponse])
async def list_ready_for_notice():
    """Cases verified and ready for notice issue (REVIEW_VERIFIED)."""
    if not case_lifecycle:
        raise HTTPException(status_code=500, detail="Case lifecycle not initialized")
    return [_to_response(c) for c in case_lifecycle.get_awaiting_notice()]


@router.get("/sla-breached", response_model=list[CaseResponse])
async def list_sla_breached():
    """Cases past SLA deadline without notice issued."""
    if not case_lifecycle:
        raise HTTPException(status_code=500, detail="Case lifecycle not initialized")
    return [_to_response(c) for c in case_lifecycle.get_sla_breached()]


@router.get("/stats")
async def case_stats():
    """Case lifecycle statistics."""
    if not case_lifecycle:
        raise HTTPException(status_code=500, detail="Case lifecycle not initialized")
    return case_lifecycle.stats()


@router.get("/{case_id}", response_model=dict)
async def get_case(case_id: str):
    """Get a full case record by ID."""
    if not case_lifecycle:
        raise HTTPException(status_code=500, detail="Case lifecycle not initialized")
    case = case_lifecycle.get(case_id)
    if not case:
        raise HTTPException(status_code=404, detail=f"Case {case_id} not found")
    return case.to_dict()


@router.get("/item/{item_id}", response_model=dict)
async def get_case_by_item(item_id: str):
    """Get the case linked to an adjudication item."""
    if not case_lifecycle:
        raise HTTPException(status_code=500, detail="Case lifecycle not initialized")
    case = case_lifecycle.get_by_item(item_id)
    if not case:
        raise HTTPException(status_code=404, detail=f"No case for item {item_id}")
    return case.to_dict()


@router.post("/{case_id}/transition", response_model=CaseResponse)
async def transition_case(case_id: str, req: TransitionRequest):
    """Drive an arbitrary state transition via CaseEvent."""
    if not case_lifecycle:
        raise HTTPException(status_code=500, detail="Case lifecycle not initialized")
    try:
        event = CaseEvent(req.event)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Unknown event: {req.event}")
    try:
        case = case_lifecycle.transition(case_id, event, req.actor,
                                         notes=req.notes, extra=req.extra)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Case {case_id} not found")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return _to_response(case)


# ── Convenience transitions ──────────────────────────────────────────────

@router.post("/{case_id}/approve", response_model=CaseResponse)
async def approve_case(case_id: str, req: TransitionRequest):
    """Reviewer approves the case (REVIEW_PENDING → REVIEW_VERIFIED)."""
    req.event = CaseEvent.REVIEWER_APPROVE.value
    return await transition_case(case_id, req)


@router.post("/{case_id}/reject", response_model=CaseResponse)
async def reject_case(case_id: str, req: TransitionRequest):
    """Reviewer rejects the case (REVIEW_PENDING → REVIEW_REJECTED)."""
    req.event = CaseEvent.REVIEWER_REJECT.value
    return await transition_case(case_id, req)


@router.post("/{case_id}/escalate", response_model=CaseResponse)
async def escalate_case(case_id: str, req: TransitionRequest):
    """Reviewer escalates to senior reviewer (REVIEW_PENDING → REVIEW_ESCALATED)."""
    req.event = CaseEvent.REVIEWER_ESCALATE.value
    return await transition_case(case_id, req)


@router.post("/{case_id}/senior-verify", response_model=CaseResponse)
async def senior_verify(case_id: str, req: TransitionRequest):
    """Senior reviewer verifies (REVIEW_ESCALATED → REVIEW_VERIFIED)."""
    req.event = CaseEvent.SENIOR_VERIFY.value
    return await transition_case(case_id, req)


@router.post("/{case_id}/senior-reject", response_model=CaseResponse)
async def senior_reject(case_id: str, req: TransitionRequest):
    """Senior reviewer rejects (REVIEW_ESCALATED → REVIEW_REJECTED)."""
    req.event = CaseEvent.SENIOR_REJECT.value
    return await transition_case(case_id, req)


@router.post("/{case_id}/issue-owner-notice", response_model=CaseResponse)
async def issue_owner_notice(case_id: str, req: TransitionRequest):
    """Issue owner notice (REVIEW_VERIFIED → OWNER_NOTICE_ISSUED)."""
    req.event = CaseEvent.ISSUE_OWNER_NOTICE.value
    return await transition_case(case_id, req)


@router.post("/{case_id}/corroborate", response_model=CaseResponse)
async def corroborate_identity(case_id: str, req: TransitionRequest):
    """Identity corroborated (OWNER_NOTICE_ISSUED → DRIVER_NOTICE_ISSUED)."""
    req.event = CaseEvent.IDENTITY_CORROBORATED.value
    return await transition_case(case_id, req)


@router.post("/{case_id}/corroboration-failed", response_model=CaseResponse)
async def corroboration_failed(case_id: str, req: TransitionRequest):
    """Identity corroboration failed (stays OWNER_NOTICE_ISSUED)."""
    req.event = CaseEvent.IDENTITY_CORROBORATION_FAILED.value
    return await transition_case(case_id, req)


@router.post("/{case_id}/owner-window-lapse", response_model=CaseResponse)
async def owner_window_lapse(case_id: str, req: TransitionRequest):
    """Owner response window lapsed (OWNER_NOTICE_ISSUED → OWNER_LIABLE)."""
    req.event = CaseEvent.OWNER_RESPONSE_WINDOW_LAPSE.value
    return await transition_case(case_id, req)


@router.post("/{case_id}/pay", response_model=CaseResponse)
async def record_payment(case_id: str, req: TransitionRequest):
    """Payment received (OWNER_LIABLE / DRIVER_NOTICE_ISSUED → PAID)."""
    req.event = CaseEvent.PAYMENT_RECEIVED.value
    return await transition_case(case_id, req)


@router.post("/{case_id}/appeal", response_model=CaseResponse)
async def file_appeal(case_id: str, req: TransitionRequest):
    """Appeal filed (OWNER_LIABLE / DRIVER_NOTICE_ISSUED → APPEALED)."""
    req.event = CaseEvent.APPEAL_FILED.value
    return await transition_case(case_id, req)


@router.post("/{case_id}/appeal-decided", response_model=CaseResponse)
async def appeal_decided(case_id: str, req: TransitionRequest):
    """Appeal decided (APPEALED → CLOSED)."""
    if req.extra.get("upheld", True):
        req.event = CaseEvent.APPEAL_UPHELD.value
    else:
        req.event = CaseEvent.APPEAL_CANCELLED.value
    return await transition_case(case_id, req)


@router.post("/{case_id}/cancel", response_model=CaseResponse)
async def cancel_case(case_id: str, req: TransitionRequest):
    """Cancel case (→ CANCELLED)."""
    req.event = CaseEvent.CANCEL_CASE.value
    return await transition_case(case_id, req)


@router.post("/{case_id}/close", response_model=CaseResponse)
async def close_case(case_id: str, req: TransitionRequest):
    """Close case (terminal → CLOSED)."""
    req.event = CaseEvent.CLOSE_CASE.value
    return await transition_case(case_id, req)


# ── Helpers ───────────────────────────────────────────────────────────────

def _to_response(case: CaseRecord) -> CaseResponse:
    return CaseResponse(
        case_id=case.case_id,
        item_id=case.item_id,
        bundle_id=case.bundle_id,
        event_id=case.event_id,
        device_id=case.device_id,
        site_id=case.site_id,
        status=case.status.value,
        created_at=case.created_at,
        updated_at=case.updated_at,
        sla_deadline=case.sla_deadline,
        sla_breached=case.sla_breached,
    )
