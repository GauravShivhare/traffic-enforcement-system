"""TSA pending token store — both-or-queue (§7.4).

When either accredited TSA is unreachable, the case queues with `tsa.deferred`.
Late token arrival is appended as a linked typed `ingest-record.supplement`
— never a mutation of an already-appended record.
"""

import json
import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from canonical.jcs import canonical_hash


@dataclass
class PendingTokenCase:
    """A case waiting for TSA token(s)."""

    case_id: str
    bundle_id: str
    event_id: str
    device_id: str
    merkle_root: str
    manifest_hash: str
    device_signature: str
    ts_token_1: Optional[str] = None
    ts_token_2: Optional[str] = None
    hsm_countersignature: Optional[str] = None
    hsm_internal_time: Optional[str] = None
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%S.%fZ"
        )
    )
    fulfilled_at: Optional[str] = None
    status: str = "tsa.deferred"  # tsa.deferred → tsa.fulfilled


class TsaPendingStore:
    """JSON-persisted store of cases awaiting TSA token(s)."""

    def __init__(self, storage_path: str = "data/tsa_pending.json"):
        self.storage_path = storage_path
        self.cases: dict[str, PendingTokenCase] = {}
        self.order: list[str] = []
        if storage_path and os.path.exists(storage_path):
            self._load()

    def add(self, case: PendingTokenCase) -> None:
        self.cases[case.case_id] = case
        if case.case_id not in self.order:
            self.order.append(case.case_id)
        self._persist()

    def get(self, case_id: str) -> Optional[PendingTokenCase]:
        return self.cases.get(case_id)

    def get_by_bundle(self, bundle_id: str) -> Optional[PendingTokenCase]:
        for c in self.cases.values():
            if c.bundle_id == bundle_id:
                return c
        return None

    def get_pending(self) -> list[PendingTokenCase]:
        return [self.cases[cid] for cid in self.order if self.cases[cid].status == "tsa.deferred"]

    def fulfill(
        self,
        case_id: str,
        ts_token_1: Optional[str] = None,
        ts_token_2: Optional[str] = None,
        hsm_countersignature: Optional[str] = None,
        hsm_internal_time: Optional[str] = None,
    ) -> Optional[PendingTokenCase]:
        """Mark a deferred case as fulfilled with arrived tokens."""
        case = self.cases.get(case_id)
        if not case:
            return None
        if ts_token_1:
            case.ts_token_1 = ts_token_1
        if ts_token_2:
            case.ts_token_2 = ts_token_2
        if hsm_countersignature:
            case.hsm_countersignature = hsm_countersignature
        if hsm_internal_time:
            case.hsm_internal_time = hsm_internal_time
        case.fulfilled_at = datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%S.%fZ"
        )
        case.status = "tsa.fulfilled"
        self._persist()
        return case

    def _persist(self) -> None:
        if not self.storage_path:
            return
        os.makedirs(
            os.path.dirname(self.storage_path) if os.path.dirname(self.storage_path) else ".",
            exist_ok=True,
        )
        data = {
            "cases": {cid: c.to_dict() if hasattr(c, "to_dict") else c.__dict__ for cid, c in self.cases.items()},
            "order": self.order,
        }
        with open(self.storage_path, "w") as f:
            json.dump(data, f, indent=2)

    def _load(self) -> None:
        with open(self.storage_path, "r") as f:
            data = json.load(f)
        self.order = data.get("order", [])
        for cid, cdata in data.get("cases", {}).items():
            self.cases[cid] = PendingTokenCase(**cdata)


# Add to_dict to PendingTokenCase (post-hoc for clean serialization)
def _pending_to_dict(self) -> dict:
    return {
        "caseId": self.case_id,
        "bundleId": self.bundle_id,
        "eventId": self.event_id,
        "deviceId": self.device_id,
        "merkleRoot": self.merkle_root,
        "manifestHash": self.manifest_hash,
        "deviceSignature": self.device_signature,
        "tsToken1": self.ts_token_1,
        "tsToken2": self.ts_token_2,
        "hsmCountersignature": self.hsm_countersignature,
        "hsmInternalTime": self.hsm_internal_time,
        "createdAt": self.created_at,
        "fulfilledAt": self.fulfilled_at,
        "status": self.status,
    }


PendingTokenCase.to_dict = _pending_to_dict
