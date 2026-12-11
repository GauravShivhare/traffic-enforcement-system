"""Time integrity checking — §7 Piece 5.

Cross-checks timestamps across the evidence chain:
- deviceClock (source, offsetNs, holdover) from violation metadata
- deviceSignature.signedAt from the bundle
- HSM internal_time from countersignature
- TSA signing_time from both RFC 3161 tokens
- ingest time (ledger ingest_time)

Detects:
- CLOCK_SKEW: device clock offset beyond threshold
- HOLDOVER: device in holdover mode (no GNSS/PTP sync)
- TSA_BEFORE_INGEST: TSA signing time after ingest time (impossible)
- HSM_BEFORE_INGEST: HSM internal time after ingest time (impossible)
- DEVICE_AFTER_INGEST: device signed after ingest time (impossible)
- OUT_OF_ORDER: ledger sequence vs timestamp ordering violated
- FUTURE_TIMESTAMP: any timestamp in the future relative to now
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from enum import Enum
from typing import Optional

import json
import os


class ViolationType(Enum):
    OK = "ok"
    CLOCK_SKEW = "clock_skew"
    HOLDOVER = "holdover"
    TSA_AFTER_INGEST = "tsa_after_ingest"
    HSM_AFTER_INGEST = "hsm_after_ingest"
    DEVICE_AFTER_INGEST = "device_after_ingest"
    OUT_OF_ORDER = "out_of_order"
    FUTURE_TIMESTAMP = "future_timestamp"


@dataclass
class TimeViolationRecord:
    """A single time integrity violation result."""
    event_id: str
    bundle_id: str
    device_id: str
    violation_type: ViolationType
    severity: str  # "info", "warning", "error", "critical"
    detail: str
    detected_at: str
    # Raw timestamps for audit
    device_signed_at: Optional[str] = None
    hsm_internal_time: Optional[str] = None
    tsa_signing_time_1: Optional[str] = None
    tsa_signing_time_2: Optional[str] = None
    ingest_time: Optional[str] = None
    ledger_seq: Optional[int] = None


class TimeIntegrityChecker:
    """Cross-checks timestamps across the evidence chain."""

    # Thresholds
    CLOCK_SKEW_THRESHOLD_NS = 100_000  # 100 microseconds
    TIME_TOLERANCE_SEC = 5  # 5 seconds tolerance for cross-source comparison

    def __init__(self, storage_path: str = "data/time_violations.json"):
        self.storage_path = storage_path
        self.violations: list[TimeViolationRecord] = []
        self._last_ingest_time_by_device: dict[str, str] = {}
        if storage_path and os.path.exists(storage_path):
            self._load()

    def check(
        self,
        event_id: str,
        bundle_id: str,
        device_id: str,
        ledger_seq: int,
        ingest_time: str,
        # Device clock info (from violation metadata)
        clock_source: Optional[str] = None,
        clock_offset_ns: Optional[int] = None,
        clock_holdover: Optional[bool] = None,
        # Device signature time (from bundle)
        device_signed_at: Optional[str] = None,
        # HSM countersignature time
        hsm_internal_time: Optional[str] = None,
        # TSA signing times
        tsa_signing_time_1: Optional[str] = None,
        tsa_signing_time_2: Optional[str] = None,
    ) -> list[TimeViolationRecord]:
        """Run all time integrity checks. Returns list of violations (empty = all OK)."""
        violations: list[TimeViolationRecord] = []
        now = datetime.now(timezone.utc)

        def _parse(ts: Optional[str]) -> Optional[datetime]:
            if not ts:
                return None
            try:
                # Handle both ...Z and no-Z formats
                ts_clean = ts.replace("Z", "+00:00")
                return datetime.fromisoformat(ts_clean)
            except Exception:
                return None

        def _add(vtype: ViolationType, severity: str, detail: str) -> None:
            violations.append(
                TimeViolationRecord(
                    event_id=event_id,
                    bundle_id=bundle_id,
                    device_id=device_id,
                    violation_type=vtype,
                    severity=severity,
                    detail=detail,
                    detected_at=now.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                    device_signed_at=device_signed_at,
                    hsm_internal_time=hsm_internal_time,
                    tsa_signing_time_1=tsa_signing_time_1,
                    tsa_signing_time_2=tsa_signing_time_2,
                    ingest_time=ingest_time,
                    ledger_seq=ledger_seq,
                )
            )

        # ── 1. Clock skew / holdover check ──
        if clock_holdover:
            _add(
                ViolationType.HOLDOVER,
                "warning",
                f"Device {device_id} in holdover mode (no GNSS/PTP sync)",
            )

        if clock_offset_ns is not None and abs(clock_offset_ns) > self.CLOCK_SKEW_THRESHOLD_NS:
            _add(
                ViolationType.CLOCK_SKEW,
                "warning" if abs(clock_offset_ns) < 1_000_000 else "error",
                f"Device clock offset {clock_offset_ns} ns exceeds threshold "
                f"{self.CLOCK_SKEW_THRESHOLD_NS} ns",
            )

        # ── 2. Parse timestamps ──
        dt_device = _parse(device_signed_at)
        dt_hsm = _parse(hsm_internal_time)
        dt_tsa_1 = _parse(tsa_signing_time_1)
        dt_tsa_2 = _parse(tsa_signing_time_2)
        dt_ingest = _parse(ingest_time)

        # ── 3. Future timestamp check ──
        for label, dt in [
            ("deviceSignedAt", dt_device),
            ("hsmInternalTime", dt_hsm),
            ("tsaSigningTime1", dt_tsa_1),
            ("tsaSigningTime2", dt_tsa_2),
            ("ingestTime", dt_ingest),
        ]:
            if dt and dt > now + timedelta(seconds=self.TIME_TOLERANCE_SEC):
                _add(
                    ViolationType.FUTURE_TIMESTAMP,
                    "error",
                    f"{label} ({dt.isoformat()}) is in the future",
                )

        # ── 4. Ordering checks ──
        # TSA signing time must be <= ingest time (TSA timestamps the bundle before ingest)
        for label, dt_tsa in [("TSA-1", dt_tsa_1), ("TSA-2", dt_tsa_2)]:
            if dt_tsa and dt_ingest and dt_tsa > dt_ingest + timedelta(seconds=self.TIME_TOLERANCE_SEC):
                _add(
                    ViolationType.TSA_AFTER_INGEST,
                    "error",
                    f"{label} signing time ({dt_tsa.isoformat()}) is after ingest time ({dt_ingest.isoformat()})",
                )

        # HSM internal time must be <= ingest time
        if dt_hsm and dt_ingest and dt_hsm > dt_ingest + timedelta(seconds=self.TIME_TOLERANCE_SEC):
            _add(
                ViolationType.HSM_AFTER_INGEST,
                "error",
                f"HSM internal time ({dt_hsm.isoformat()}) is after ingest time ({dt_ingest.isoformat()})",
            )

        # Device signed at must be <= ingest time
        if dt_device and dt_ingest and dt_device > dt_ingest + timedelta(seconds=self.TIME_TOLERANCE_SEC):
            _add(
                ViolationType.DEVICE_AFTER_INGEST,
                "error",
                f"Device signed at ({dt_device.isoformat()}) is after ingest time ({dt_ingest.isoformat()})",
            )

        # ── 5. Out-of-order check (per device) ──
        prev_ingest = self._last_ingest_time_by_device.get(device_id)
        if prev_ingest and dt_ingest:
            dt_prev = _parse(prev_ingest)
            if dt_prev and dt_ingest < dt_prev:
                _add(
                    ViolationType.OUT_OF_ORDER,
                    "warning",
                    f"Ingest time ({dt_ingest.isoformat()}) is before previous "
                    f"ingest for device {device_id} ({dt_prev.isoformat()})",
                )

        # Update watermark
        if dt_ingest:
            self._last_ingest_time_by_device[device_id] = ingest_time

        # ── 6. Record violations ──
        if not violations:
            violations.append(
                TimeViolationRecord(
                    event_id=event_id,
                    bundle_id=bundle_id,
                    device_id=device_id,
                    violation_type=ViolationType.OK,
                    severity="info",
                    detail="All time integrity checks passed",
                    detected_at=now.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                    device_signed_at=device_signed_at,
                    hsm_internal_time=hsm_internal_time,
                    tsa_signing_time_1=tsa_signing_time_1,
                    tsa_signing_time_2=tsa_signing_time_2,
                    ingest_time=ingest_time,
                    ledger_seq=ledger_seq,
                )
            )

        self.violations.extend(violations)
        self._persist()
        return violations

    def get_violations(self) -> list[TimeViolationRecord]:
        """Return all violations (most recent first)."""
        return list(reversed(self.violations))

    def get_violations_for_device(self, device_id: str) -> list[TimeViolationRecord]:
        """Return violations for a specific device."""
        return [v for v in self.violations if v.device_id == device_id]

    def _persist(self) -> None:
        if not self.storage_path:
            return
        os.makedirs(
            os.path.dirname(self.storage_path) if os.path.dirname(self.storage_path) else ".",
            exist_ok=True,
        )
        data = {
            "violations": [
                {
                    "eventId": v.event_id,
                    "bundleId": v.bundle_id,
                    "deviceId": v.device_id,
                    "violationType": v.violation_type.value,
                    "severity": v.severity,
                    "detail": v.detail,
                    "detectedAt": v.detected_at,
                    "deviceSignedAt": v.device_signed_at,
                    "hsmInternalTime": v.hsm_internal_time,
                    "tsaSigningTime1": v.tsa_signing_time_1,
                    "tsaSigningTime2": v.tsa_signing_time_2,
                    "ingestTime": v.ingest_time,
                    "ledgerSeq": v.ledger_seq,
                }
                for v in self.violations
            ],
            "lastIngestTimeByDevice": self._last_ingest_time_by_device,
        }
        with open(self.storage_path, "w") as f:
            json.dump(data, f, indent=2)

    def _load(self) -> None:
        with open(self.storage_path, "r") as f:
            data = json.load(f)
        self.violations = []
        for v in data.get("violations", []):
            self.violations.append(
                TimeViolationRecord(
                    event_id=v["eventId"],
                    bundle_id=v["bundleId"],
                    device_id=v["deviceId"],
                    violation_type=ViolationType(v["violationType"]),
                    severity=v["severity"],
                    detail=v["detail"],
                    detected_at=v["detectedAt"],
                    device_signed_at=v.get("deviceSignedAt"),
                    hsm_internal_time=v.get("hsmInternalTime"),
                    tsa_signing_time_1=v.get("tsaSigningTime1"),
                    tsa_signing_time_2=v.get("tsaSigningTime2"),
                    ingest_time=v.get("ingestTime"),
                    ledger_seq=v.get("ledgerSeq"),
                )
            )
        self._last_ingest_time_by_device = data.get("lastIngestTimeByDevice", {})
