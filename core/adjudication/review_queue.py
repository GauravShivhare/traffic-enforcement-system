"""Review queue: pending/approved/rejected adjudication items for sealed bundles.

In production this is backed by PostgreSQL (§14.4). For simulation, an in-memory
store with JSON persistence option.
"""

import json
import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Optional


class ReviewStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


@dataclass
class ReviewItem:
    """A sealed bundle awaiting human adjudication."""
    item_id: str
    bundle_id: str
    event_id: str
    device_id: str
    site_id: str
    status: ReviewStatus = ReviewStatus.PENDING
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"))
    reviewed_at: Optional[str] = None
    reviewer_id: Optional[str] = None
    reviewer_notes: Optional[str] = None
    rejection_reason: Optional[str] = None
    metadata: dict = field(default_factory=dict)  # Snapshot of violation metadata for review

    def to_dict(self) -> dict:
        return {
            "itemId": self.item_id,
            "bundleId": self.bundle_id,
            "eventId": self.event_id,
            "deviceId": self.device_id,
            "siteId": self.site_id,
            "status": self.status.value,
            "createdAt": self.created_at,
            "reviewedAt": self.reviewed_at,
            "reviewerId": self.reviewer_id,
            "reviewerNotes": self.reviewer_notes,
            "rejectionReason": self.rejection_reason,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "ReviewItem":
        return cls(
            item_id=d["itemId"],
            bundle_id=d["bundleId"],
            event_id=d["eventId"],
            device_id=d["deviceId"],
            site_id=d["siteId"],
            status=ReviewStatus(d.get("status", "pending")),
            created_at=d.get("createdAt", ""),
            reviewed_at=d.get("reviewedAt"),
            reviewer_id=d.get("reviewerId"),
            reviewer_notes=d.get("reviewerNotes"),
            rejection_reason=d.get("rejectionReason"),
            metadata=d.get("metadata", {}),
        )


class ReviewQueue:
    """In-memory review queue with optional JSON persistence."""

    def __init__(self, storage_path: Optional[str] = None):
        self.storage_path = storage_path
        self.items: dict[str, ReviewItem] = {}
        self.order: list[str] = []  # item_ids in creation order (FIFO)

        if storage_path and os.path.exists(storage_path):
            self._load()

    def add(self, item: ReviewItem) -> str:
        """Add a new pending review item."""
        self.items[item.item_id] = item
        self.order.append(item.item_id)
        if self.storage_path:
            self._persist()
        return item.item_id

    def get(self, item_id: str) -> Optional[ReviewItem]:
        return self.items.get(item_id)

    def get_pending(self) -> list[ReviewItem]:
        """Get all pending items in FIFO order."""
        return [self.items[iid] for iid in self.order if self.items[iid].status == ReviewStatus.PENDING]

    def get_all(self) -> list[ReviewItem]:
        return [self.items[iid] for iid in self.order]

    def approve(self, item_id: str, reviewer_id: str, notes: Optional[str] = None) -> ReviewItem:
        """Approve a pending review item."""
        item = self.items.get(item_id)
        if not item:
            raise KeyError(f"Review item {item_id} not found")
        if item.status != ReviewStatus.PENDING:
            raise ValueError(f"Item {item_id} already {item.status.value}")

        item.status = ReviewStatus.APPROVED
        item.reviewed_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        item.reviewer_id = reviewer_id
        item.reviewer_notes = notes

        if self.storage_path:
            self._persist()
        return item

    def reject(self, item_id: str, reviewer_id: str, reason: str,
               notes: Optional[str] = None) -> ReviewItem:
        """Reject a pending review item."""
        item = self.items.get(item_id)
        if not item:
            raise KeyError(f"Review item {item_id} not found")
        if item.status != ReviewStatus.PENDING:
            raise ValueError(f"Item {item_id} already {item.status.value}")

        item.status = ReviewStatus.REJECTED
        item.reviewed_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        item.reviewer_id = reviewer_id
        item.rejection_reason = reason
        item.reviewer_notes = notes

        if self.storage_path:
            self._persist()
        return item

    def stats(self) -> dict:
        pending = sum(1 for i in self.items.values() if i.status == ReviewStatus.PENDING)
        approved = sum(1 for i in self.items.values() if i.status == ReviewStatus.APPROVED)
        rejected = sum(1 for i in self.items.values() if i.status == ReviewStatus.REJECTED)
        return {
            "total": len(self.items),
            "pending": pending,
            "approved": approved,
            "rejected": rejected,
        }

    def _persist(self):
        if not self.storage_path:
            return
        os.makedirs(os.path.dirname(self.storage_path) if os.path.dirname(self.storage_path) else ".", exist_ok=True)
        data = {
            "items": [item.to_dict() for item in self.items.values()],
            "order": self.order,
        }
        with open(self.storage_path, "w") as f:
            json.dump(data, f, indent=2)

    def _load(self):
        with open(self.storage_path, "r") as f:
            data = json.load(f)
        self.items = {d["itemId"]: ReviewItem.from_dict(d) for d in data.get("items", [])}
        self.order = data.get("order", [])