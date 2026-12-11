"""Owner-response API — SpeedGuard §8.3.

Endpoints:
- POST /v1/owner-response/otp/send — send OTP to registered mobile (Vahan-linked)
- POST /v1/owner-response/otp/verify — verify OTP + issue portal token
- POST /v1/cases/{case_id}/owner-response — furnish driver identity / contest / pay
  (requires valid portal token; signed owner declaration captured; ledger-logged)

Simulation-first: OTP is generated and stored server-side (no SMS gateway yet).
DigiLocker integration is a stub (production: real DigiLocker API).
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Header
from pydantic import BaseModel, Field, ConfigDict
from typing import Optional
from datetime import datetime, timezone, timedelta
import uuid
import hashlib
import json
import os

router = APIRouter(prefix="/v1/owner-response", tags=["owner-response"])

def _camel(string: str) -> str:
    parts = string.split("_")
    return parts[0] + "".join(p.title() for p in parts[1:])


# ── Shared instances injected by main.py ──
vehicle_registry = None  # type: ignore[assignment]
ledger = None  # type: ignore[assignment]
case_lifecycle = None  # type: ignore[assignment]


def set_instances(vr, lc, cl):
    global vehicle_registry, ledger, case_lifecycle
    vehicle_registry = vr
    ledger = lc
    case_lifecycle = cl


# ── In-memory OTP store (production: Redis with TTL) ──
_otp_store: dict[str, dict] = {}  # phone -> {otp, expires_at, attempts}
_portal_tokens: dict[str, dict] = {}  # token -> {phone, reg, expires_at, case_id}
OTP_TTL_MINUTES = 10
PORTAL_TOKEN_TTL_MINUTES = 30


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _ledger_event(event_type: str, case_id: str, payload: dict) -> str:
    if ledger is None:
        return ""
    try:
        result = ledger.add_supplement(
            parent_bundle_id=f"case:{case_id}",
            supplement_type="owner.response",
            payload={**payload, "timestampUtc": _utc_now()},
        )
        return str(result.get("ledgerSeq", ""))
    except Exception:
        return ""


# ── Models ──
class SendOTPRequest(BaseModel):
    registration_number: str = Field(..., description="Vehicle registration number (plate)")
    case_id: str = Field(..., description="Case ID")
    purpose: str = Field("owner_response_auth", description="Auth purpose")
    model_config = ConfigDict(populate_by_name=True, alias_generator=_camel)


class SendOTPResponse(BaseModel):
    status: str
    masked_phone: str
    otp_ttl_minutes: int
    lookup_id: Optional[str] = None
    model_config = ConfigDict(populate_by_name=True, alias_generator=_camel)


class VerifyOTPRequest(BaseModel):
    registration_number: str
    otp: str
    case_id: str
    model_config = ConfigDict(populate_by_name=True, alias_generator=_camel)


class VerifyOTPResponse(BaseModel):
    status: str
    portal_token: str
    token_ttl_minutes: int
    model_config = ConfigDict(populate_by_name=True, alias_generator=_camel)


class OwnerResponseRequest(BaseModel):
    case_id: str
    action: str = Field(..., description="furnish_driver | contest | pay")
    driver_identity: Optional[dict] = Field(None, description="Corroborated driver identity")
    declaration_text: str = Field(..., description="Signed owner declaration")
    declaration_signature: str = Field(..., description="Owner's digital signature")
    notes: Optional[str] = None
    model_config = ConfigDict(populate_by_name=True, alias_generator=_camel)


class OwnerResponseResponse(BaseModel):
    status: str
    case_id: str
    action: str
    ledger_event_id: str
    next_state: Optional[str] = None
    model_config = ConfigDict(populate_by_name=True, alias_generator=_camel)


# ── Endpoints ──
@router.post("/otp/send", response_model=SendOTPResponse)
async def send_otp(req: SendOTPRequest):
    """Send OTP to the registered mobile linked to the vehicle (Vahan lookup).

    Registry lookup is purpose-bound and logged (§8.3.1).
    """
    if vehicle_registry is None:
        raise HTTPException(status_code=500, detail="Vehicle registry not initialized")

    reg = req.registration_number.upper().replace(" ", "")

    # Look up vehicle (purpose-bound, cached ≤ 7 days, logged)
    rec, status = vehicle_registry.lookup(
        registration_number=reg,
        purpose="owner_response_auth",
        case_id=req.case_id,
    )

    if status != "ok" or rec is None:
        # Failure policy: RESOLVED_RETRY → MANUAL_QUEUE
        vehicle_registry.enqueue_retry(
            registration_number=reg,
            purpose="owner_response_auth",
            case_id=req.case_id,
            retry_after_hours=24,
        )
        raise HTTPException(
            status_code=404,
            detail=f"Vehicle {reg} not found in registry — queued for manual resolution",
        )

    # Simulated OTP: deterministic from phone + time window (production: SMS gateway)
    # Masked phone for display
    masked_phone = "XXXXXX" + rec.owner_name[-4:] if rec.owner_name else "XXXXXX"

    otp = hashlib.sha256(
        f"{rec.owner_name}|{reg}|{_utc_now()[:16]}".encode()
    ).hexdigest()[:6]

    _otp_store[reg] = {
        "otp": otp,
        "expiresAt": (
            datetime.now(timezone.utc) + timedelta(minutes=OTP_TTL_MINUTES)
        ).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        "attempts": 0,
        "caseId": req.case_id,
    }

    # Ledger-log OTP send
    _ledger_event(
        "owner.otp_sent",
        req.case_id,
        {
            "registrationNumber": reg,
            "ownerName": rec.owner_name,
            "maskedPhone": masked_phone,
        },
    )

    return {
        "status": "otp_sent",
        "maskedPhone": masked_phone,
        "otpTtlMinutes": OTP_TTL_MINUTES,
        "lookupId": vehicle_registry.get_lookup_log(req.case_id)[-1].lookup_id
        if vehicle_registry.get_lookup_log(req.case_id)
        else None,
    }


@router.post("/otp/verify", response_model=VerifyOTPResponse)
async def verify_otp(req: VerifyOTPRequest):
    """Verify OTP and issue a short-lived portal token (≤ 30 min TTL)."""
    reg = req.registration_number.upper().replace(" ", "")
    store = _otp_store.get(reg)
    if not store:
        raise HTTPException(status_code=400, detail="No OTP sent for this registration")

    if store["attempts"] >= 3:
        raise HTTPException(status_code=403, detail="Too many OTP attempts — request a new OTP")

    try:
        exp = datetime.fromisoformat(store["expiresAt"].replace("Z", "+00:00"))
        if datetime.now(timezone.utc) >= exp:
            raise HTTPException(status_code=403, detail="OTP expired — request a new OTP")
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid OTP state")

    store["attempts"] += 1
    if store["otp"] != req.otp:
        raise HTTPException(status_code=403, detail="Invalid OTP")

    # OTP verified — issue portal token
    token = str(uuid.uuid4())
    _portal_tokens[token] = {
        "phone": reg,
        "caseId": req.case_id,
        "ownerName": store.get("ownerName", ""),
        "expiresAt": (
            datetime.now(timezone.utc) + timedelta(minutes=PORTAL_TOKEN_TTL_MINUTES)
        ).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
    }

    # Consume OTP
    del _otp_store[reg]

    _ledger_event(
        "owner.otp_verified",
        req.case_id,
        {"registrationNumber": reg, "tokenIssued": True},
    )

    return {
        "status": "verified",
        "portalToken": token,
        "tokenTtlMinutes": PORTAL_TOKEN_TTL_MINUTES,
    }


def _validate_portal_token(
    authorization: Optional[str], case_id: str
) -> dict:
    """Validate the portal token from Authorization: Bearer <token>."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")
    token = authorization.split(" ", 1)[1]
    entry = _portal_tokens.get(token)
    if not entry:
        raise HTTPException(status_code=401, detail="Invalid or expired portal token")
    if entry["caseId"] != case_id:
        raise HTTPException(status_code=403, detail="Token not valid for this case")
    try:
        exp = datetime.fromisoformat(entry["expiresAt"].replace("Z", "+00:00"))
        if datetime.now(timezone.utc) >= exp:
            raise HTTPException(status_code=403, detail="Portal token expired — re-authenticate")
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid token state")
    return entry


@router.post("/cases/{case_id}/respond", response_model=OwnerResponseResponse)
async def owner_respond(
    case_id: str,
    req: OwnerResponseRequest,
    authorization: Optional[str] = Header(None),
):
    """Submit owner response: furnish driver identity / contest / pay.

    Requires valid portal token (OTP-verified). Captures signed owner
    declaration with perjury-style wording. Furnishing event is ledger-logged.
    Drives the §8.2 case state machine.
    """
    if case_lifecycle is None:
        raise HTTPException(status_code=500, detail="Case lifecycle not initialized")

    # Validate portal token
    token_entry = _validate_portal_token(authorization, case_id)

    # Validate action
    valid_actions = {"furnish_driver", "contest", "pay"}
    if req.action not in valid_actions:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid action '{req.action}' — must be one of {sorted(valid_actions)}",
        )

    # For furnish_driver, driver identity is required
    if req.action == "furnish_driver" and not req.driver_identity:
        raise HTTPException(
            status_code=400,
            detail="driverIdentity is required for furnish_driver action",
        )

    # Ledger-log the furnishing event (§8.3: signed declaration, ledger-logged)
    ledger_seq = _ledger_event(
        "owner.response_submitted",
        case_id,
        {
            "action": req.action,
            "actorPhone": token_entry.get("phone"),
            "driverIdentity": req.driver_identity,
            "declarationText": req.declaration_text,
            "declarationSignature": req.declaration_signature,
            "notes": req.notes,
        },
    )

    # Drive case state machine
    from case_lifecycle.case_states import CaseEvent

    event_map = {
        "furnish_driver": CaseEvent.IDENTITY_CORROBORATED
        if req.driver_identity
        else CaseEvent.IDENTITY_CORROBORATION_FAILED,
        "contest": CaseEvent.APPEAL_FILED,
        "pay": CaseEvent.PAYMENT_RECEIVED,
    }
    event = event_map[req.action]

    try:
        case_lifecycle.transition(case_id=case_id, event=event, actor=token_entry.get("phone", "owner"), notes=req.notes)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"State transition failed: {str(e)}")

    # Determine next state
    case = case_lifecycle.get_case(case_id) if hasattr(case_lifecycle, "get_case") else None
    next_state = case.status.value if case else None

    return {
        "status": "accepted",
        "caseId": case_id,
        "action": req.action,
        "ledgerEventId": ledger_seq,
        "nextState": next_state,
    }


@router.get("/token/validate")
async def validate_token(
    authorization: Optional[str] = Header(None),
    case_id: Optional[str] = None,
):
    """Validate a portal token (client-side check before submitting response)."""
    if not case_id:
        raise HTTPException(status_code=400, detail="Missing caseId query parameter")
    try:
        entry = _validate_portal_token(authorization, case_id)
        return {
            "valid": True,
            "caseId": case_id,
            "expiresAt": entry["expiresAt"],
            "ownerName": entry.get("ownerName"),
        }
    except HTTPException:
        return {"valid": False}
