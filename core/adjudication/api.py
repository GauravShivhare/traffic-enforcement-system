"""Adjudication API router — human-in-the-loop review of sealed bundles.

Endpoints:
- GET  /v1/adjudicate/queue        — list pending review items
- GET  /v1/adjudicate/queue/all    — list all review items
- GET  /v1/adjudicate/item/{item_id} — get a single review item
- POST /v1/adjudicate/item/{item_id}/approve — approve a pending item
- POST /v1/adjudicate/item/{item_id}/reject  — reject a pending item
- GET  /v1/adjudicate/stats        — queue statistics
"""

from fastapi import APIRouter, HTTPException, Header
from pydantic import BaseModel, Field

from .review_queue import ReviewQueue, ReviewItem, ReviewStatus

import case_lifecycle.api as _case_lifecycle_api
from case_lifecycle.case_states import CaseEvent

router = AdjudicationRouter = APIRouter(prefix="/v1/adjudicate", tags=["adjudicate"])

# ── Review queue is injected by main.py (shared instance) ──
# review_queue is set externally via set_review_queue()
try:
    from .review_queue import ReviewQueue
    review_queue = None  # placeholder, set by main.py
except ImportError:
    review_queue = None


def set_review_queue(queue):
    """Inject the shared ReviewQueue instance from the main app."""
    global review_queue
    review_queue = queue


# ── Request/response models ──
class ApproveRequest(BaseModel):
    reviewer_id: str = Field(..., description="Human reviewer identifier")
    notes: str | None = Field(None, description="Optional reviewer notes")


class RejectRequest(BaseModel):
    reviewer_id: str = Field(..., description="Human reviewer identifier")
    reason: str = Field(..., description="Rejection reason")
    notes: str | None = Field(None, description="Optional reviewer notes")


class ReviewItemResponse(BaseModel):
    item_id: str
    bundle_id: str
    event_id: str
    device_id: str
    site_id: str
    status: str
    created_at: str
    reviewed_at: str | None = None
    reviewer_id: str | None = None
    reviewer_notes: str | None = None
    rejection_reason: str | None = None


# ── Endpoints ──
@router.get("/queue", response_model=list[ReviewItemResponse])
async def list_pending_queue():
    """List all pending review items (FIFO order)."""
    items = review_queue.get_pending()
    return [_to_response(i) for i in items]


@router.get("/queue/all", response_model=list[ReviewItemResponse])
async def list_all_queue():
    """List all review items (all statuses)."""
    items = review_queue.get_all()
    return [_to_response(i) for i in items]


@router.get("/item/{item_id}", response_model=ReviewItemResponse)
async def get_review_item(item_id: str):
    """Get a single review item by ID."""
    item = review_queue.get(item_id)
    if not item:
        raise HTTPException(status_code=404, detail=f"Review item {item_id} not found")
    return _to_response(item)


@router.post("/item/{item_id}/approve", response_model=ReviewItemResponse)
async def approve_item(item_id: str, req: ApproveRequest,
                       x_reviewer_id: str | None = Header(None, alias="X-Reviewer-Id")):
    """Approve a pending review item. Only approved bundles proceed to notice generation."""
    reviewer_id = x_reviewer_id or req.reviewer_id
    if not reviewer_id:
        raise HTTPException(status_code=400, detail="Reviewer ID required (body or X-Reviewer-Id header)")
    try:
        item = review_queue.approve(item_id, reviewer_id, req.notes)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Review item {item_id} not found")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    # Transition case lifecycle: REVIEW_PENDING → REVIEW_VERIFIED
    cl = _case_lifecycle_api.case_lifecycle
    if cl and CaseEvent:
        case = cl.get_by_item(item_id)
        if case:
            try:
                cl.transition(
                    case.case_id, CaseEvent.REVIEWER_APPROVE, reviewer_id,
                    notes=req.notes,
                )
            except ValueError:
                pass  # case may already be in a different state

    return _to_response(item)


@router.post("/item/{item_id}/reject", response_model=ReviewItemResponse)
async def reject_item(item_id: str, req: RejectRequest,
                      x_reviewer_id: str | None = Header(None, alias="X-Reviewer-Id")):
    """Reject a pending review item. Rejected bundles never generate a notice."""
    reviewer_id = x_reviewer_id or req.reviewer_id
    if not reviewer_id:
        raise HTTPException(status_code=400, detail="Reviewer ID required (body or X-Reviewer-Id header)")
    try:
        item = review_queue.reject(item_id, reviewer_id, req.reason, req.notes)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Review item {item_id} not found")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    # Transition case lifecycle: REVIEW_PENDING → REVIEW_REJECTED
    cl = _case_lifecycle_api.case_lifecycle
    if cl and CaseEvent:
        case = cl.get_by_item(item_id)
        if case:
            try:
                cl.transition(
                    case.case_id, CaseEvent.REVIEWER_REJECT, reviewer_id,
                    notes=req.reason,
                )
            except ValueError:
                pass

    return _to_response(item)


@router.get("/stats")
async def queue_stats():
    """Get review queue statistics."""
    return review_queue.stats()


# ── Helpers ──
def _to_response(item: ReviewItem) -> ReviewItemResponse:
    return ReviewItemResponse(
        item_id=item.item_id,
        bundle_id=item.bundle_id,
        event_id=item.event_id,
        device_id=item.device_id,
        site_id=item.site_id,
        status=item.status.value,
        created_at=item.created_at,
        reviewed_at=item.reviewed_at,
        reviewer_id=item.reviewer_id,
        reviewer_notes=item.reviewer_notes,
        rejection_reason=item.rejection_reason,
    )