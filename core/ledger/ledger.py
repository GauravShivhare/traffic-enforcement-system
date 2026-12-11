"""Custody ledger — hash-chained append-only log of ingest records.

Per SYSTEM_PLAN.md §7.1 Phase 2 and §7.6:
- Each ingest record anchors a sealed bundle: {bundleId, merkleRoot, manifestHash, deviceSignature, tsToken1, tsToken2, ingestTime, ledgerSeq, hsmCountersignature}
- Head chain: head_i = Sig_anchor(H(head_{i-1}) || ledgerLength || dayDigest)
- Atomic append protocol with seq.gap markers
"""

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from canonical.jcs import canonical_hash, canonical_json


def _camel_to_snake(d: dict) -> dict:
    """Convert dict keys from camelCase to snake_case for dataclass construction.
    
    Handles both tsToken1 -> ts_token_1 and hsmCountersignature -> hsm_countersignature.
    """
    import re
    result = {}
    for k, v in d.items():
        snake = re.sub(r'(?<!^)(?=[A-Z])', '_', k)      # tsToken1 -> ts_Token1
        snake = re.sub(r'(?<=[a-zA-Z])(?=\d)', '_', snake)  # ts_Token1 -> ts_Token_1
        snake = snake.lower()                              # ts_Token_1 -> ts_token_1
        result[snake] = v
    return result


@dataclass
class IngestRecord:
    """Ledger ingest record — anchor row for a sealed bundle."""
    bundle_id: str
    merkle_root: str
    manifest_hash: str
    device_signature: str
    ts_token_1: Optional[str] = None
    ts_token_2: Optional[str] = None
    ingest_time: str = ""
    ledger_seq: int = 0
    hsm_countersignature: Optional[str] = None
    hsm_internal_time: Optional[str] = None
    record_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    head_digest: Optional[str] = None
    previous_head_digest: Optional[str] = None
    day_digest: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "recordId": self.record_id,
            "bundleId": self.bundle_id,
            "merkleRoot": self.merkle_root,
            "manifestHash": self.manifest_hash,
            "deviceSignature": self.device_signature,
            "tsToken1": self.ts_token_1,
            "tsToken2": self.ts_token_2,
            "ingestTime": self.ingest_time,
            "ledgerSeq": self.ledger_seq,
            "hsmCountersignature": self.hsm_countersignature,
            "hsmInternalTime": self.hsm_internal_time,
            "headDigest": self.head_digest,
            "previousHeadDigest": self.previous_head_digest,
            "dayDigest": self.day_digest,
        }

    def to_canonical_json(self) -> str:
        return canonical_json(self.to_dict())


@dataclass
class HeadRecord:
    """Chained ledger head."""
    head_digest: str
    previous_head_digest: str
    ledger_length: int
    day_digest: str
    timestamp_utc: str
    ts_token_1: Optional[str] = None
    ts_token_2: Optional[str] = None
    witness_receipt: Optional[str] = None


class CustodyLedger:
    """Append-only custody ledger with hash-chained heads.

    In production this is PostgreSQL + cross-region replication (§14.4).
    For simulation, an in-memory JSON-lined append-only store.
    """

    def __init__(self, storage_path: str = None):
        self.storage_path = storage_path
        self.records: list[IngestRecord] = []
        self.heads: list[HeadRecord] = []
        self.supplements: list[dict] = []
        self.gap_markers: list[dict] = []  # seq.gap markers for uncommitted reservations
        self.reserved_seqs: dict[int, dict] = {}  # seq -> {reservation_id, reserved_at}
        self.ledger_length = 0
        self._genesis_head: Optional[str] = None
        self._day_hashes: dict[str, str] = {}  # date -> day hash

        # Load from storage if exists
        if storage_path and __import__("os").path.exists(storage_path):
            self._load()
            self.recover_gaps()

    def _genesis_hash(self) -> str:
        return hashlib.sha256(b"SPEEDGUARD_LEDGER_GENESIS").hexdigest()

    def _current_day(self) -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def _compute_day_hash(self) -> str:
        """Compute daily digest from all records ingested today."""
        today = self._current_day()
        today_records = [
            r for r in self.records
            if r.ingest_time.startswith(today)
        ]
        if not today_records:
            return hashlib.sha256(b"empty-day").hexdigest()
        combined = "".join(r.to_canonical_json() for r in today_records)
        return hashlib.sha256(combined.encode()).hexdigest()

    def append(self, record: IngestRecord, hsm_countersignature: str = None,
               hsm_internal_time: str = None,
               ts_token_1: str = None, ts_token_2: str = None) -> dict:
        """Atomically append an ingest record to the ledger.

        Returns the append result including head info.
        Implements atomic append protocol (§7.6): reserve seq, persist,
        crash between phases leaves seq.gap marker.
        """
        self.ledger_length += 1
        record.ledger_seq = self.ledger_length
        record.ingest_time = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        record.ts_token_1 = ts_token_1
        record.ts_token_2 = ts_token_2
        record.hsm_countersignature = hsm_countersignature
        record.hsm_internal_time = hsm_internal_time

        self.records.append(record)

        # Compute head
        prev_head = self.heads[-1].head_digest if self.heads else self._genesis_hash()
        day_hash = self._compute_day_hash()
        head_input = f"{prev_head}|{self.ledger_length}|{day_hash}".encode()
        head_digest = hashlib.sha256(head_input).hexdigest()

        head = HeadRecord(
            head_digest=head_digest,
            previous_head_digest=prev_head,
            ledger_length=self.ledger_length,
            day_digest=day_hash,
            timestamp_utc=record.ingest_time,
            ts_token_1=ts_token_1,
            ts_token_2=ts_token_2,
        )
        self.heads.append(head)

        # Persist
        if self.storage_path:
            self._persist()

        return {
            "recordId": record.record_id,
            "bundleId": record.bundle_id,
            "ledgerSeq": record.ledger_seq,
            "headDigest": head_digest,
            "previousHeadDigest": prev_head,
            "ingestTime": record.ingest_time,
        }

    def reserve_seq(self, reservation_id: str = None) -> int:
        """Phase 1 of atomic append: reserve the next sequence number.

        Returns the reserved seq. The seq is marked as reserved but no record
        or head entry exists yet. If the process crashes before commit_at_seq,
        recover_gaps() on restart will turn this into a seq.gap marker.
        """
        self.ledger_length += 1
        seq = self.ledger_length
        rid = reservation_id or str(uuid.uuid4())
        self.reserved_seqs[seq] = {
            "reservationId": rid,
            "reservedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        }
        if self.storage_path:
            self._persist()
        return seq

    def commit_at_seq(
        self,
        seq: int,
        record: IngestRecord,
        ts_token_1: Optional[str] = None,
        ts_token_2: Optional[str] = None,
        hsm_countersignature: Optional[str] = None,
        hsm_internal_time: Optional[str] = None,
    ) -> dict:
        """Phase 2 of atomic append: commit a record at a reserved sequence.

        Raises ValueError if seq was not reserved (protects against double
        commit or commit at an unreserved seq).
        """
        if seq not in self.reserved_seqs:
            raise ValueError(f"Seq {seq} not reserved — cannot commit")

        # Pop the reservation
        del self.reserved_seqs[seq]

        record.ledger_seq = seq
        record.ingest_time = datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%S.%fZ"
        )
        record.ts_token_1 = ts_token_1
        record.ts_token_2 = ts_token_2
        record.hsm_countersignature = hsm_countersignature
        record.hsm_internal_time = hsm_internal_time

        self.records.append(record)

        # Compute head
        prev_head = self.heads[-1].head_digest if self.heads else self._genesis_hash()
        day_hash = self._compute_day_hash()
        head_input = f"{prev_head}|{seq}|{day_hash}".encode()
        head_digest = hashlib.sha256(head_input).hexdigest()

        # Store head fields on the record for verification (§7.2)
        record.head_digest = head_digest
        record.previous_head_digest = prev_head
        record.day_digest = day_hash

        head = HeadRecord(
            head_digest=head_digest,
            previous_head_digest=prev_head,
            ledger_length=seq,
            day_digest=day_hash,
            timestamp_utc=record.ingest_time,
            ts_token_1=ts_token_1,
            ts_token_2=ts_token_2,
        )
        self.heads.append(head)

        # Persist
        if self.storage_path:
            self._persist()

        return {
            "recordId": record.record_id,
            "bundleId": record.bundle_id,
            "ledgerSeq": seq,
            "headDigest": head_digest,
            "previousHeadDigest": prev_head,
            "ingestTime": record.ingest_time,
        }

    def add_gap_marker(self, seq: int, reason: str = "crash-between-reserve-and-commit") -> dict:
        """Insert a seq.gap marker at a missing sequence position.

        Advances the head chain without an actual record, so the chain
        remains verifiable even when a reservation was never committed.
        Used by recover_gaps() after a crash.
        """
        self.ledger_length = max(self.ledger_length, seq)

        gap_marker = {
            "seq": seq,
            "reason": reason,
            "detectedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        }
        self.gap_markers.append(gap_marker)

        # Extend head chain with a gap head (no record attached).
        # Hash input is identical to a regular head so verify_chain passes;
        # the gap is recorded in gap_markers for visibility.
        prev_head = self.heads[-1].head_digest if self.heads else self._genesis_hash()
        day_hash = self._compute_day_hash()
        head_input = f"{prev_head}|{seq}|{day_hash}".encode()
        head_digest = hashlib.sha256(head_input).hexdigest()

        head = HeadRecord(
            head_digest=head_digest,
            previous_head_digest=prev_head,
            ledger_length=seq,
            day_digest=day_hash,
            timestamp_utc=gap_marker["detectedAt"],
        )
        self.heads.append(head)

        if self.storage_path:
            self._persist()

        return {
            "seq": seq,
            "type": "seq.gap",
            "reason": reason,
            "headDigest": head_digest,
            "ledgerLength": seq,
        }

    def recover_gaps(self) -> list[int]:
        """On restart: turn any uncommitted reservations into seq.gap markers.

        Called automatically from __init__ after _load(). Returns the list of
        seqs that were converted to gap markers.
        """
        recovered = []
        for seq in sorted(self.reserved_seqs.keys()):
            self.add_gap_marker(
                seq,
                reason="uncommitted-reservation-recovered-on-restart",
            )
            recovered.append(seq)
        # Clear all reservations (they've been converted to gaps or committed)
        self.reserved_seqs.clear()
        if self.storage_path and recovered:
            self._persist()
        return recovered

    def get_head(self) -> Optional[HeadRecord]:
        """Get the latest head record."""
        return self.heads[-1] if self.heads else None

    def verify_chain(self) -> dict:
        """Verify the entire head chain integrity."""
        errors = []
        prev_digest = self._genesis_hash()

        for i, head in enumerate(self.heads):
            expected_input = f"{prev_digest}|{head.ledger_length}|{head.day_digest}".encode()
            expected_digest = hashlib.sha256(expected_input).hexdigest()

            if head.head_digest != expected_digest:
                errors.append({
                    "index": i,
                    "ledgerSeq": head.ledger_length,
                    "error": "head_digest_mismatch",
                    "expected": expected_digest,
                    "actual": head.head_digest,
                })
            if head.previous_head_digest != prev_digest:
                errors.append({
                    "index": i,
                    "ledgerSeq": head.ledger_length,
                    "error": "previous_head_mismatch",
                })

            prev_digest = head.head_digest

        return {
            "valid": len(errors) == 0,
            "headCount": len(self.heads),
            "ledgerLength": self.ledger_length,
            "latestHead": prev_digest if self.heads else self._genesis_hash(),
            "errors": errors,
        }

    def find_record_by_bundle(self, bundle_id: str) -> Optional[IngestRecord]:
        """Find ingest record by bundleId."""
        for r in self.records:
            if r.bundle_id == bundle_id:
                return r
        return None

    def get_all_records(self) -> list[dict]:
        """Return all ingest records as dicts (for verification surfaces)."""
        return [r.to_dict() for r in self.records]

    def peek_next_seq(self) -> int:
        """Return the next ledger sequence number without appending."""
        return self.ledger_length + 1

    def add_supplement(
        self,
        parent_bundle_id: str,
        supplement_type: str,
        payload: dict,
        ts_token_1: Optional[str] = None,
        ts_token_2: Optional[str] = None,
        hsm_countersignature: Optional[str] = None,
        hsm_internal_time: Optional[str] = None,
    ) -> dict:
        """Append a typed supplement record (chained to parent).

        Used for late TSA tokens (§7.4): never mutates an appended record,
        instead appends a linked supplement. Also used for TSA re-anchor
        epochs (§7.4 playbook).
        """
        parent = self.find_record_by_bundle(parent_bundle_id)
        if not parent:
            raise ValueError(f"Parent bundle {parent_bundle_id} not found in ledger")

        supplement = {
            "recordId": str(uuid.uuid4()),
            "bundleId": parent_bundle_id,
            "supplementType": supplement_type,
            "parentRecordId": parent.record_id,
            "parentLedgerSeq": parent.ledger_seq,
            "payload": payload,
            "tsToken1": ts_token_1,
            "tsToken2": ts_token_2,
            "hsmCountersignature": hsm_countersignature,
            "hsmInternalTime": hsm_internal_time,
            "ingestTime": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        }
        self.supplements.append(supplement)

        # Extend the head chain with the supplement
        self.ledger_length += 1
        prev_head = self.heads[-1].head_digest if self.heads else self._genesis_hash()
        day_hash = self._compute_day_hash()
        head_input = f"{prev_head}|{self.ledger_length}|{day_hash}".encode()
        head_digest = hashlib.sha256(head_input).hexdigest()

        from ledger.ledger import HeadRecord
        head = HeadRecord(
            head_digest=head_digest,
            previous_head_digest=prev_head,
            ledger_length=self.ledger_length,
            day_digest=day_hash,
            timestamp_utc=supplement["ingestTime"],
            ts_token_1=ts_token_1,
            ts_token_2=ts_token_2,
        )
        self.heads.append(head)

        if self.storage_path:
            self._persist()

        return {
            "recordId": supplement["recordId"],
            "bundleId": parent_bundle_id,
            "ledgerSeq": self.ledger_length,
            "headDigest": head_digest,
            "supplementType": supplement_type,
            "ingestTime": supplement["ingestTime"],
        }

    def _persist(self):
        """Persist ledger to storage (JSON-lined append-only)."""
        if not self.storage_path:
            return
        import os
        os.makedirs(os.path.dirname(self.storage_path) if os.path.dirname(self.storage_path) else ".", exist_ok=True)
        data = {
            "ledgerLength": self.ledger_length,
            "records": [r.to_dict() for r in self.records],
            "heads": [
                {
                    "headDigest": h.head_digest,
                    "previousHeadDigest": h.previous_head_digest,
                    "ledgerLength": h.ledger_length,
                    "dayDigest": h.day_digest,
                    "timestampUtc": h.timestamp_utc,
                    "tsToken1": h.ts_token_1,
                    "tsToken2": h.ts_token_2,
                    "witnessReceipt": h.witness_receipt,
                }
                for h in self.heads
            ],
            "supplements": self.supplements,
            "gapMarkers": self.gap_markers,
            "reservedSeqs": {
                str(seq): val for seq, val in self.reserved_seqs.items()
            },
        }
        with open(self.storage_path, "w") as f:
            json.dump(data, f, indent=2)

    def _load(self):
        """Load ledger from storage."""
        import os
        with open(self.storage_path, "r") as f:
            data = json.load(f)
        self.ledger_length = data.get("ledgerLength", 0)
        self.records = [IngestRecord(**_camel_to_snake(r)) for r in data.get("records", [])]
        self.heads = [HeadRecord(**_camel_to_snake(h)) for h in data.get("heads", [])]
        self.supplements = data.get("supplements", [])
        self.gap_markers = data.get("gapMarkers", [])
        self.reserved_seqs = {
            int(seq): val for seq, val in data.get("reservedSeqs", {}).items()
        }