"""Counter-gap analysis — §7 Piece 5.

Per-device monotonic counter tracking. Detects:
- GAP: counter jumped by more than 1 (missing records between)
- DUPLICATE: same counter seen twice (replay)
- REGRESSION: counter went backwards (possible tampering / clock reset)

Each device's last-seen counter is tracked in memory and persisted to a
JSON store. Results are emitted as CounterGapRecord entries.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

import json
import os


class GapType(Enum):
    NORMAL = "normal"        # counter == last + 1 (or first sighting)
    DUPLICATE = "duplicate"  # counter == last (replay)
    GAP = "gap"              # counter > last + 1 (missing records)
    REGRESSION = "regression"  # counter < last (went backwards)


@dataclass
class CounterGapRecord:
    """A single counter-gap analysis result for one device/event."""
    device_id: str
    event_id: str
    bundle_id: str
    counter: int
    previous_counter: Optional[int]
    gap_type: GapType
    gap_size: int  # counter - previous_counter - 1 (for GAP), 0 otherwise
    detected_at: str
    severity: str  # "info", "warning", "error", "critical"


class CounterGapAnalyzer:
    """Tracks per-device monotonic counters and detects gaps/duplicates/regressions."""

    def __init__(self, storage_path: str = "data/counter_gaps.json"):
        self.storage_path = storage_path
        self.device_last_counter: dict[str, int] = {}  # deviceId -> last counter
        self.gap_records: list[CounterGapRecord] = []
        if storage_path and os.path.exists(storage_path):
            self._load()

    def analyze(
        self,
        device_id: str,
        event_id: str,
        bundle_id: str,
        counter: int,
    ) -> CounterGapRecord:
        """Analyze a new counter value for a device. Returns the gap record."""
        prev_counter = self.device_last_counter.get(device_id)

        if prev_counter is None:
            # First sighting of this device
            gap_type = GapType.NORMAL
            gap_size = 0
            severity = "info"
        elif counter == prev_counter:
            gap_type = GapType.DUPLICATE
            gap_size = 0
            severity = "error"  # replay attack
        elif counter == prev_counter + 1:
            gap_type = GapType.NORMAL
            gap_size = 0
            severity = "info"
        elif counter > prev_counter + 1:
            gap_type = GapType.GAP
            gap_size = counter - prev_counter - 1
            severity = "warning" if gap_size <= 5 else "error"
        else:  # counter < prev_counter
            gap_type = GapType.REGRESSION
            gap_size = prev_counter - counter
            severity = "critical"  # possible tampering / clock reset

        record = CounterGapRecord(
            device_id=device_id,
            event_id=event_id,
            bundle_id=bundle_id,
            counter=counter,
            previous_counter=prev_counter,
            gap_type=gap_type,
            gap_size=gap_size,
            detected_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            severity=severity,
        )

        # Only update last counter on NORMAL or if this counter is higher
        # (for GAP we still advance; for DUPLICATE/REGRESSION we keep the
        # higher counter as the watermark)
        if prev_counter is None or counter > prev_counter:
            self.device_last_counter[device_id] = counter

        self.gap_records.append(record)
        self._persist()
        return record

    def get_device_state(self, device_id: str) -> Optional[dict]:
        """Get current counter state for a device."""
        last = self.device_last_counter.get(device_id)
        if last is None:
            return None
        return {
            "deviceId": device_id,
            "lastCounter": last,
        }

    def get_all_gaps(self) -> list[CounterGapRecord]:
        """Return all gap records (most recent first)."""
        return list(reversed(self.gap_records))

    def get_gaps_for_device(self, device_id: str) -> list[CounterGapRecord]:
        """Return gap records for a specific device."""
        return [r for r in self.gap_records if r.device_id == device_id]

    def _persist(self) -> None:
        if not self.storage_path:
            return
        os.makedirs(
            os.path.dirname(self.storage_path) if os.path.dirname(self.storage_path) else ".",
            exist_ok=True,
        )
        data = {
            "deviceLastCounter": self.device_last_counter,
            "gapRecords": [
                {
                    "deviceId": r.device_id,
                    "eventId": r.event_id,
                    "bundleId": r.bundle_id,
                    "counter": r.counter,
                    "previousCounter": r.previous_counter,
                    "gapType": r.gap_type.value,
                    "gapSize": r.gap_size,
                    "detectedAt": r.detected_at,
                    "severity": r.severity,
                }
                for r in self.gap_records
            ],
        }
        with open(self.storage_path, "w") as f:
            json.dump(data, f, indent=2)

    def _load(self) -> None:
        with open(self.storage_path, "r") as f:
            data = json.load(f)
        self.device_last_counter = data.get("deviceLastCounter", {})
        self.gap_records = []
        for g in data.get("gapRecords", []):
            self.gap_records.append(
                CounterGapRecord(
                    device_id=g["deviceId"],
                    event_id=g["eventId"],
                    bundle_id=g["bundleId"],
                    counter=g["counter"],
                    previous_counter=g.get("previousCounter"),
                    gap_type=GapType(g["gapType"]),
                    gap_size=g["gapSize"],
                    detected_at=g["detectedAt"],
                    severity=g["severity"],
                )
            )
