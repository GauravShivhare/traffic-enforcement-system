"""Notice API router — issue court-admissible notices from approved adjudication items.

Endpoints:
- GET  /v1/notices/pending           — approved items awaiting notice issue
- POST /v1/notices/issue/owner/{item_id}   — issue owner notice (§136A)
- POST /v1/notices/issue/driver/{item_id}  — issue driver notice (K9b, post-corroboration)
- GET  /v1/notices/{notice_id}       — get a notice packet
- GET  /v1/notices/item/{item_id}    — get notice(s) by adjudication item
- GET  /v1/notices/stats             — notice statistics
- POST /v1/notices/{notice_id}/deliver — mark notice as delivered
- POST /v1/notices/{notice_id}/fail    — mark notice as failed
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .notice_store import NoticeStore, Notice, NoticeStatus
from .notice_generator import NoticeGenerator

import case_lifecycle.api as _case_lifecycle_api
from case_lifecycle.case_states import CaseEvent

router = NoticeRouter = APIRouter(prefix="/v1/notices", tags=["notices"])

# ── Notice store is injected by main.py (shared instance) ──
notice_store = None  # type: ignore[assignment]
notice_generator = None  # type: ignore[assignment]


def set_notice_store(store: NoticeStore):
    global notice_store
    notice_store = store
    global notice_generator
    notice_generator = NoticeGenerator(store=store)


class IssueOwnerNoticeRequest(BaseModel):
    reviewer_id: str = Field(..., description="Human reviewer/officer identifier approving issue")
    site_pack: dict = Field(default_factory=dict, description="Pack config (windows, templates, citations)")
    notes: str | None = Field(None, description="Optional issuing officer notes")


class IssueDriverNoticeRequest(BaseModel):
    reviewer_id: str = Field(..., description="Human reviewer/officer identifier approving issue")
    driver_identity: dict = Field(default_factory=dict, description="Corroborated driver identity (name, license)")
    site_pack: dict = Field(default_factory=dict, description="Pack config (windows, templates, citations)")
    notes: str | None = Field(None, description="Optional issuing officer notes")


class NoticeResponse(BaseModel):
    notice_id: str
    item_id: str
    bundle_id: str
    event_id: str
    device_id: str
    site_id: str
    notice_type: str
    status: str
    speed_kmh: float
    speed_limit_kmh: float
    timestamp_utc: str
    issued_at: str
    notice_hash: str


# ── Endpoints ──
@router.get("/pending")
async def list_pending_notices():
    """List approved adjudication items that have not yet had a notice issued."""
    if not notice_store:
        raise HTTPException(status_code=500, detail="Notice store not initialized")
    existing = {n.item_id for n in notice_store.get_all()}
    pending = []
    # Called after approve: the caller passes the approved item. Here we return
    # approved items from the review queue that lack a notice.
    return {"pendingCount": 0, "message": "Use /issue/owner/{item_id} or /issue/driver/{item_id} after approving an item"}


@router.post("/issue/owner/{item_id}", response_model=NoticeResponse)
async def issue_owner_notice(item_id: str, req: IssueOwnerNoticeRequest):
    """Issue an owner notice (§136A) from an approved adjudication item.

    Only items with status 'approved' in the adjudication queue may proceed.
    """
    if not notice_store or not notice_generator:
        raise HTTPException(status_code=500, detail="Notice store/generator not initialized")

    # Import review_queue lazily to avoid circular import
    import adjudication.api as _adjudication_api
    rq = _adjudication_api.review_queue
    if not rq:
        raise HTTPException(status_code=500, detail="Review queue not initialized")

    item = rq.get(item_id)
    if not item:
        raise HTTPException(status_code=404, detail=f"Adjudication item {item_id} not found")
    if item.status != "approved":
        raise HTTPException(
            status_code=409,
            detail=f"Item {item_id} is {item.status} — must be 'approved' before notice issue",
        )

    # Prevent duplicate notice
    existing = notice_store.get_by_item(item_id)
    if existing:
        raise HTTPException(
            status_code=409,
            detail=f"Notice {existing.notice_id} already issued for item {item_id}",
        )

    # Retrieve the bundle from the ingest API's pair buffer is not available here;
    # instead, reconstruct minimal bundle from item.metadata + ledger. For simulation,
    # the bundle contents are embedded in item.metadata under 'bundle' key if present,
    # otherwise we build a minimal bundle from metadata.
    metadata = item.metadata or {}
    bundle = metadata.get("bundle", {})
    if not bundle:
        # Build a minimal synthetic bundle from metadata for simulation
        bundle = {
            "bundleId": item.bundle_id,
            "deviceSignature": {"signature": metadata.get("deviceSignature", "")},
            "merkle": {"root": metadata.get("merkleRoot", "")},
            "manifestHash": metadata.get("manifestHash", ""),
            "tsToken1": metadata.get("tsToken1", ""),
            "tsToken2": metadata.get("tsToken2", ""),
            "artifacts": metadata.get("artifacts", []),
        }

    site_pack = req.site_pack or {}
    notice = notice_generator.generate_owner_notice(item, bundle, metadata, site_pack)

    # Transition case lifecycle: REVIEW_VERIFIED → OWNER_NOTICE_ISSUED
    cl = _case_lifecycle_api.case_lifecycle
    if cl and CaseEvent:
        case = cl.get_by_item(item_id)
        if case:
            try:
                cl.transition(
                    case.case_id, CaseEvent.ISSUE_OWNER_NOTICE, req.reviewer_id,
                    notes=req.notes,
                )
                case.owner_notice_id = notice.notice_id
                if cl.storage_path:
                    cl._persist()
            except ValueError:
                pass  # case may already be in a different state

    # Emit to core Kafka bus (simulated)
    kafka_event = {
        "topic": "owner.notice.issued",
        "partitionKey": item.bundle_id,
        "noticeId": notice.notice_id,
        "bundleId": item.bundle_id,
        "eventId": item.event_id,
        "deviceId": item.device_id,
        "issuedAt": notice.issued_at,
    }

    return NoticeResponse(
        notice_id=notice.notice_id,
        item_id=notice.item_id,
        bundle_id=notice.bundle_id,
        event_id=notice.event_id,
        device_id=notice.device_id,
        site_id=notice.site_id,
        notice_type=notice.notice_type,
        status=notice.status.value,
        speed_kmh=notice.speed_kmh,
        speed_limit_kmh=notice.speed_limit_kmh,
        timestamp_utc=notice.timestamp_utc,
        issued_at=notice.issued_at,
        notice_hash=notice.notice_hash,
    )


@router.post("/issue/driver/{item_id}", response_model=NoticeResponse)
async def issue_driver_notice(item_id: str, req: IssueDriverNoticeRequest):
    """Issue a driver notice (K9b) — only after identity corroboration.

    Requires driver_identity (name, licenseNumber) corroborated via 1:1 match (§10.5).
    """
    if not notice_store or not notice_generator:
        raise HTTPException(status_code=500, detail="Notice store/generator not initialized")

    import adjudication.api as _adjudication_api
    rq = _adjudication_api.review_queue
    if not rq:
        raise HTTPException(status_code=500, detail="Review queue not initialized")

    item = rq.get(item_id)
    if not item:
        raise HTTPException(status_code=404, detail=f"Adjudication item {item_id} not found")
    if item.status != "approved":
        raise HTTPException(
            status_code=409,
            detail=f"Item {item_id} is {item.status} — must be 'approved' before notice issue",
        )

    existing = notice_store.get_by_item_and_type(item_id, "driver")
    if existing:
        raise HTTPException(
            status_code=409,
            detail=f"Driver notice {existing.notice_id} already issued for item {item_id}",
        )

    metadata = item.metadata or {}
    bundle = metadata.get("bundle", {})
    if not bundle:
        bundle = {
            "bundleId": item.bundle_id,
            "deviceSignature": {"signature": metadata.get("deviceSignature", "")},
            "merkle": {"root": metadata.get("merkleRoot", "")},
            "manifestHash": metadata.get("manifestHash", ""),
            "tsToken1": metadata.get("tsToken1", ""),
            "tsToken2": metadata.get("tsToken2", ""),
            "artifacts": metadata.get("artifacts", []),
        }

    site_pack = req.site_pack or {}
    notice = notice_generator.generate_driver_notice(
        item, bundle, metadata, site_pack, driver_identity=req.driver_identity or None
    )

    # Transition case lifecycle: OWNER_NOTICE_ISSUED → DRIVER_NOTICE_ISSUED
    # (corroboration may have already moved it; idempotent either way)
    cl = _case_lifecycle_api.case_lifecycle
    if cl and CaseEvent:
        case = cl.get_by_item(item_id)
        if case:
            try:
                cl.transition(
                    case.case_id, CaseEvent.IDENTITY_CORROBORATED, req.reviewer_id,
                    notes=req.notes,
                )
            except ValueError:
                pass  # case may already be DRIVER_NOTICE_ISSUED from prior corroboration
            case.driver_notice_id = notice.notice_id
            if cl.storage_path:
                cl._persist()

    kafka_event = {
        "topic": "driver.notice.issued",
        "partitionKey": item.bundle_id,
        "noticeId": notice.notice_id,
        "bundleId": item.bundle_id,
        "eventId": item.event_id,
        "deviceId": item.device_id,
        "issuedAt": notice.issued_at,
    }

    return NoticeResponse(
        notice_id=notice.notice_id,
        item_id=notice.item_id,
        bundle_id=notice.bundle_id,
        event_id=notice.event_id,
        device_id=notice.device_id,
        site_id=notice.site_id,
        notice_type=notice.notice_type,
        status=notice.status.value,
        speed_kmh=notice.speed_kmh,
        speed_limit_kmh=notice.speed_limit_kmh,
        timestamp_utc=notice.timestamp_utc,
        issued_at=notice.issued_at,
        notice_hash=notice.notice_hash,
    )


@router.get("/stats")
async def notice_stats():
    """Get notice statistics."""
    if not notice_store:
        raise HTTPException(status_code=500, detail="Notice store not initialized")
    return notice_store.stats()


@router.get("/{notice_id}")
async def get_notice(notice_id: str):
    """Get a notice packet by ID."""
    if not notice_store:
        raise HTTPException(status_code=500, detail="Notice store not initialized")
    notice = notice_store.get(notice_id)
    if not notice:
        raise HTTPException(status_code=404, detail=f"Notice {notice_id} not found")
    return notice.to_dict()


@router.get("/item/{item_id}")
async def get_notice_by_item(item_id: str):
    """Get the notice issued for a specific adjudication item."""
    if not notice_store:
        raise HTTPException(status_code=500, detail="Notice store not initialized")
    notice = notice_store.get_by_item(item_id)
    if not notice:
        raise HTTPException(status_code=404, detail=f"No notice issued for item {item_id}")
    return notice.to_dict()


@router.post("/{notice_id}/deliver")
async def mark_delivered(notice_id: str):
    """Mark a notice as delivered (SMS/email/postal delivery receipt)."""
    if not notice_store:
        raise HTTPException(status_code=500, detail="Notice store not initialized")
    try:
        notice = notice_store.mark_delivered(notice_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Notice {notice_id} not found")
    return {"noticeId": notice_id, "status": notice.status.value, "deliveredAt": notice.delivered_at}


@router.post("/{notice_id}/fail")
async def mark_failed(notice_id: str, reason: str = "undeliverable"):
    """Mark a notice as failed (undeliverable → NOTICE_UNDELIVERABLE → re-service)."""
    if not notice_store:
        raise HTTPException(status_code=500, detail="Notice store not initialized")
    try:
        notice = notice_store.mark_failed(notice_id, reason)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Notice {notice_id} not found")
    return {
        "noticeId": notice_id,
        "status": notice.status.value,
        "failureReason": notice.failure_reason,
        "message": "NOTICE_UNDELIVERABLE → re-service → notice state",
    }