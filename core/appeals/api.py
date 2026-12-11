"""Appeals API — SpeedGuard §8.3 (appeals branch of public API).

Endpoints:
- POST /v1/appeals — file an appeal against a notice
- GET /v1/appeals/{appeal_id} — get appeal status
- GET /v1/cases/{case_id}/appeals — list appeals for a case

Simulation-first: appeals are stored locally; production: routed to tribunal system.
All appeal filings are ledger-logged for audit.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime, timezone
import uuid

router = APIRouter(prefix="/v1/appeals", tags=["appeals"])

# ── Shared instances ──
ledger = None  # type: ignore[assignment]
case_lifecycle = None  # type: ignore[assignment]


def set_instances(lc, cl):
    global ledger, case_lifecycle
    ledger = lc
    case_lifecycle = cl


# ── In-memory appeal store (production: DB) ──
_appeals: dict[str, dict] = {}


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _ledger_event(case_id: str, payload: dict) -> str:
    if ledger is None:
        return ""
    try:
        result = ledger.add_supplement(
            parent_bundle_id=f"case:{case_id}",
            supplement_type="appeal",
            payload={**payload, "timestampUtc": _utc_now()},
        )
        return str(result.get("ledgerSeq", ""))
    except Exception:
        return ""


# ── Models ──
class AppealStatus(str):
    FILED = "filed"
    UNDER_REVIEW = "under_review"
    UPHELD = "upheld"
    DISMISSED = "dismissed"
    WITHDRAWN = "withdrawn"


class FileAppealRequest(BaseModel):
    case_id: str = Field(..., description="Case ID being appealed")
    grounds: str = Field(..., description="Appeal grounds text")
    evidence_ids: List[str] = Field(default=[], description="Referenced evidence bundle IDs")
    requested_relief: str = Field(..., description="Relief sought (dismissal, reduction, etc.)")
    appellant_name: str = Field(..., description="Appellant name")
    appellant_contact: str = Field(..., description="Appellant contact (phone/email)")


class FileAppealResponse(BaseModel):
    status: str
    appeal_id: str
    case_id: str
    appeal_status: str
    filed_at: str
    ledger_event_id: str


class AppealResponse(BaseModel):
    appeal_id: str
    case_id: str
    grounds: str
    evidence_ids: List[str]
    requested_relief: str
    appellant_name: str
    appellant_contact: str
    status: str
    filed_at: str
    decided_at: Optional[str] = None
    decision_reason: Optional[str] = None


# ── Endpoints ──
@router.post("", response_model=FileAppealResponse)
async def file_appeal(req: FileAppealRequest):
    """File an appeal against a notice.

    Creates appeal record, ledger-logs the filing, and (if case lifecycle
    is initialized) advances the case state to APPEAL_FILED.
    """
    appeal_id = str(uuid.uuid4())
    now = _utc_now()

    # Ledger-log the appeal filing
    ledger_seq = _ledger_event(
        req.case_id,
        {
            "appealId": appeal_id,
            "grounds": req.grounds,
            "evidenceIds": req.evidence_ids,
            "requestedRelief": req.requested_relief,
            "appellantName": req.appellant_name,
            "action": "appeal_filed",
        },
    )

    # Drive case state machine
    if case_lifecycle is not None:
        try:
            from case_lifecycle.case_states import CaseEvent
            case_lifecycle.transition(
                case_id=req.case_id,
                event=CaseEvent.APPEAL_FILED,
                actor=req.appellant_name,
                notes=f"Appeal {appeal_id} filed: {req.requested_relief}",
            )
        except Exception:
            pass  # state transition non-fatal for appeal recording

    appeal = {
        "appeal_id": appeal_id,
        "case_id": req.case_id,
        "grounds": req.grounds,
        "evidence_ids": req.evidence_ids,
        "requested_relief": req.requested_relief,
        "appellant_name": req.appellant_name,
        "appellant_contact": req.appellant_contact,
        "status": AppealStatus.FILED,
        "filed_at": now,
        "decided_at": None,
        "decision_reason": None,
        "ledger_event_id": ledger_seq,
    }
    _appeals[appeal_id] = appeal

    return {
        "status": "filed",
        "appeal_id": appeal_id,
        "case_id": req.case_id,
        "appeal_status": AppealStatus.FILED,
        "filed_at": now,
        "ledger_event_id": ledger_seq,
    }


@router.get("/{appeal_id}", response_model=AppealResponse)
async def get_appeal(appeal_id: str):
    """Get appeal status by appeal ID."""
    appeal = _appeals.get(appeal_id)
    if not appeal:
        raise HTTPException(status_code=404, detail=f"Appeal {appeal_id} not found")
    return appeal


@router.get("/cases/{case_id}")
async def list_appeals_for_case(case_id: str):
    """List all appeals for a case."""
    appeals = [a for a in _appeals.values() if a["case_id"] == case_id]
    return {"caseId": case_id, "appeals": appeals}
