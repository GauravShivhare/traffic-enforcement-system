"""Notice store — issued court-admissible notice packets with JSON persistence.

Only approved adjudication items proceed to notice issue (§8.2 / §12.4).
"""

import hashlib
import json
import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Optional


class NoticeStatus(str, Enum):
    ISSUED = "issued"
    DELIVERED = "delivered"
    FAILED = "failed"
    APPEALED = "appealed"
    PAID = "paid"


@dataclass
class Notice:
    """Court-admissible notice packet for a single violation."""
    notice_id: str
    item_id: str
    bundle_id: str
    event_id: str
    device_id: str
    site_id: str
    notice_type: str  # "owner" or "driver"
    status: NoticeStatus = NoticeStatus.ISSUED

    # Violation specifics
    violation_type: str = "speeding"
    speed_kmh: float = 0.0
    speed_limit_kmh: float = 0.0
    tolerance_kmh: float = 0.0
    lane: Optional[int] = None
    direction: Optional[str] = None
    timestamp_utc: str = ""
    weather: Optional[str] = None

    # Evidence references
    plate_capture: dict = field(default_factory=dict)
    driver_capture: dict = field(default_factory=dict)
    merkle_root: str = ""
    manifest_hash: str = ""
    device_signature: dict = field(default_factory=dict)
    ts_tokens: list = field(default_factory=list)

    # §136A owner notice content
    section_136a_defence_paragraph: str = ""
    owner_response_window_hours: int = 0
    driver_notice_window_days: int = 0
    payment_options: dict = field(default_factory=dict)
    appeal_rights: str = ""
    statutory_citations: list = field(default_factory=list)
    lapse_consequence: str = ""

    # Timestamps
    issued_at: str = field(default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"))
    delivered_at: Optional[str] = None
    failure_reason: Optional[str] = None

    # Integrity
    notice_hash: str = field(default="")
    signature: Optional[str] = None

    def compute_hash(self) -> str:
        """SHA-256 of canonical notice content (integrity anchor)."""
        payload = {
            "noticeId": self.notice_id,
            "bundleId": self.bundle_id,
            "eventId": self.event_id,
            "deviceId": self.device_id,
            "siteId": self.site_id,
            "noticeType": self.notice_type,
            "speedKmh": self.speed_kmh,
            "speedLimitKmh": self.speed_limit_kmh,
            "timestampUtc": self.timestamp_utc,
            "merkleRoot": self.merkle_root,
            "manifestHash": self.manifest_hash,
            "issuedAt": self.issued_at,
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()

    def to_dict(self) -> dict:
        return {
            "noticeId": self.notice_id,
            "itemId": self.item_id,
            "bundleId": self.bundle_id,
            "eventId": self.event_id,
            "deviceId": self.device_id,
            "siteId": self.site_id,
            "noticeType": self.notice_type,
            "status": self.status.value,
            "violationType": self.violation_type,
            "speedKmh": self.speed_kmh,
            "speedLimitKmh": self.speed_limit_kmh,
            "toleranceKmh": self.tolerance_kmh,
            "lane": self.lane,
            "direction": self.direction,
            "timestampUtc": self.timestamp_utc,
            "weather": self.weather,
            "plateCapture": self.plate_capture,
            "driverCapture": self.driver_capture,
            "merkleRoot": self.merkle_root,
            "manifestHash": self.manifest_hash,
            "deviceSignature": self.device_signature,
            "tsTokens": self.ts_tokens,
            "section136aDefenceParagraph": self.section_136a_defence_paragraph,
            "ownerResponseWindowHours": self.owner_response_window_hours,
            "driverNoticeWindowDays": self.driver_notice_window_days,
            "paymentOptions": self.payment_options,
            "appealRights": self.appeal_rights,
            "statutoryCitations": self.statutory_citations,
            "lapseConsequence": self.lapse_consequence,
            "issuedAt": self.issued_at,
            "deliveredAt": self.delivered_at,
            "failureReason": self.failure_reason,
            "noticeHash": self.notice_hash,
            "signature": self.signature,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Notice":
        return cls(
            notice_id=d["noticeId"],
            item_id=d["itemId"],
            bundle_id=d["bundleId"],
            event_id=d["eventId"],
            device_id=d["deviceId"],
            site_id=d["siteId"],
            notice_type=d["noticeType"],
            status=NoticeStatus(d.get("status", "issued")),
            violation_type=d.get("violationType", "speeding"),
            speed_kmh=d.get("speedKmh", 0.0),
            speed_limit_kmh=d.get("speedLimitKmh", 0.0),
            tolerance_kmh=d.get("toleranceKmh", 0.0),
            lane=d.get("lane"),
            direction=d.get("direction"),
            timestamp_utc=d.get("timestampUtc", ""),
            weather=d.get("weather"),
            plate_capture=d.get("plateCapture", {}),
            driver_capture=d.get("driverCapture", {}),
            merkle_root=d.get("merkleRoot", ""),
            manifest_hash=d.get("manifestHash", ""),
            device_signature=d.get("deviceSignature", {}),
            ts_tokens=d.get("tsTokens", []),
            section_136a_defence_paragraph=d.get("section136aDefenceParagraph", ""),
            owner_response_window_hours=d.get("ownerResponseWindowHours", 0),
            driver_notice_window_days=d.get("driverNoticeWindowDays", 0),
            payment_options=d.get("paymentOptions", {}),
            appeal_rights=d.get("appealRights", ""),
            statutory_citations=d.get("statutoryCitations", []),
            lapse_consequence=d.get("lapseConsequence", ""),
            issued_at=d.get("issuedAt", ""),
            delivered_at=d.get("deliveredAt"),
            failure_reason=d.get("failureReason"),
            notice_hash=d.get("noticeHash", ""),
            signature=d.get("signature"),
        )


class NoticeStore:
    """In-memory notice store with optional JSON persistence."""

    def __init__(self, storage_path: Optional[str] = None):
        self.storage_path = storage_path
        self.notices: dict[str, Notice] = {}
        self.order: list[str] = []  # notice_ids in creation order

        if storage_path and os.path.exists(storage_path):
            self._load()

    def add(self, notice: Notice) -> str:
        self.notices[notice.notice_id] = notice
        self.order.append(notice.notice_id)
        if self.storage_path:
            self._persist()
        return notice.notice_id

    def get(self, notice_id: str) -> Optional[Notice]:
        return self.notices.get(notice_id)

    def get_by_item(self, item_id: str) -> Optional["Notice"]:
        for nid in self.order:
            if self.notices[nid].item_id == item_id:
                return self.notices[nid]
        return None

    def get_by_item_and_type(self, item_id: str, notice_type: str) -> Optional["Notice"]:
        for nid in self.order:
            n = self.notices[nid]
            if n.item_id == item_id and n.notice_type == notice_type:
                return n
        return None

    def get_pending_delivery(self) -> list[Notice]:
        """Notices issued but not yet delivered/failed."""
        return [
            self.notices[nid]
            for nid in self.order
            if self.notices[nid].status == NoticeStatus.ISSUED
        ]

    def get_all(self) -> list[Notice]:
        return [self.notices[nid] for nid in self.order]

    def mark_delivered(self, notice_id: str) -> Notice:
        notice = self.notices.get(notice_id)
        if not notice:
            raise KeyError(f"Notice {notice_id} not found")
        notice.status = NoticeStatus.DELIVERED
        notice.delivered_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        if self.storage_path:
            self._persist()
        return notice

    def mark_failed(self, notice_id: str, reason: str) -> Notice:
        notice = self.notices.get(notice_id)
        if not notice:
            raise KeyError(f"Notice {notice_id} not found")
        notice.status = NoticeStatus.FAILED
        notice.failure_reason = reason
        if self.storage_path:
            self._persist()
        return notice

    def stats(self) -> dict:
        issued = sum(1 for n in self.notices.values() if n.status == NoticeStatus.ISSUED)
        delivered = sum(1 for n in self.notices.values() if n.status == NoticeStatus.DELIVERED)
        failed = sum(1 for n in self.notices.values() if n.status == NoticeStatus.FAILED)
        appealed = sum(1 for n in self.notices.values() if n.status == NoticeStatus.APPEALED)
        paid = sum(1 for n in self.notices.values() if n.status == NoticeStatus.PAID)
        owner = sum(1 for n in self.notices.values() if n.notice_type == "owner")
        driver = sum(1 for n in self.notices.values() if n.notice_type == "driver")
        return {
            "total": len(self.notices),
            "issued": issued,
            "delivered": delivered,
            "failed": failed,
            "appealed": appealed,
            "paid": paid,
            "ownerNotices": owner,
            "driverNotices": driver,
        }

    def _persist(self):
        if not self.storage_path:
            return
        os.makedirs(os.path.dirname(self.storage_path) if os.path.dirname(self.storage_path) else ".", exist_ok=True)
        data = {
            "notices": [n.to_dict() for n in self.notices.values()],
            "order": self.order,
        }
        with open(self.storage_path, "w") as f:
            json.dump(data, f, indent=2)

    def _load(self):
        with open(self.storage_path, "r") as f:
            data = json.load(f)
        self.notices = {d["noticeId"]: Notice.from_dict(d) for d in data.get("notices", [])}
        self.order = data.get("order", [])