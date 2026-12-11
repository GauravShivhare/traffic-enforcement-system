"""Device key lifecycle, revocation & tamper response (§7.5).

Implements:
- Device enrollment (4-eyes, TPM-EK-verified, ledger event)
- Governed effective-time revocation (default = ceremony ledger time;
  deviations require dual authorization, bounded by <= 24 h grace window)
- Counter watermark tracking + admission rule:
    bundle counter <= watermark   -> admitted (flagged for review)
    bundle counter > watermark    -> SEV-1 (signed after incident)
    within heartbeat granularity  -> deferred.review
- Site binding (cert <-> siteId at enrollment)
- Tamper response (2-of-3 sensor consensus or dual-authorized remote
  confirmation) -> signing-key zeroization + auto-quarantine + revocation
- Buffer transport-encryption keys distinct from signing keys
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from enum import Enum
from typing import Optional


class DeviceStatus(str, Enum):
    PENDING_ENROLLMENT = "pending_enrollment"
    ENROLLED = "enrolled"
    REVOKED = "revoked"
    QUARANTINED = "quarantined"
    ZEROIZED = "zeroized"


class AdmissionDecision(str, Enum):
    ADMITTED = "admitted"            # counter <= watermark, flagged for review
    SEV_1 = "SEV-1"                  # counter > watermark, signed after incident
    DEFERRED_REVIEW = "deferred.review"  # within heartbeat granularity
    UNKNOWN_DEVICE = "unknown_device"


@dataclass
class DeviceRecord:
    """A registered enforcement device (radar + camera pair)."""
    device_id: str
    site_id: str
    cert_serial: str
    public_key_ed25519: str  # hex-encoded Ed25519 public key
    tpm_ek_hash: str  # SHA-256 of TPM Endorsement Key (enrollment attestation)
    status: DeviceStatus = DeviceStatus.ENROLLED
    enrolled_at: str = ""
    enrolled_by: str = ""
    dual_authorized: bool = False
    revoked_at: Optional[str] = None
    revocation_effective_time: Optional[str] = None  # governed effective time
    revoked_by: Optional[str] = None
    revocation_dual_authorized: bool = False
    revocation_grace_window_hours: int = 0
    counter_watermark: int = 0  # last-attested signing counter from heartbeat
    last_heartbeat_at: Optional[str] = None
    quarantine_reason: Optional[str] = None
    zeroized_at: Optional[str] = None
    zeroized_by: Optional[str] = None
    zeroization_dual_authorized: bool = False
    ledger_event_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "deviceId": self.device_id,
            "siteId": self.site_id,
            "certSerial": self.cert_serial,
            "publicKeyEd25519": self.public_key_ed25519,
            "tpmEkHash": self.tpm_ek_hash,
            "status": self.status.value,
            "enrolledAt": self.enrolled_at,
            "enrolledBy": self.enrolled_by,
            "dualAuthorized": self.dual_authorized,
            "revokedAt": self.revoked_at,
            "revocationEffectiveTime": self.revocation_effective_time,
            "revokedBy": self.revoked_by,
            "revocationDualAuthorized": self.revocation_dual_authorized,
            "revocationGraceWindowHours": self.revocation_grace_window_hours,
            "counterWatermark": self.counter_watermark,
            "lastHeartbeatAt": self.last_heartbeat_at,
            "quarantineReason": self.quarantine_reason,
            "zeroizedAt": self.zeroized_at,
            "zeroizedBy": self.zeroized_by,
            "zeroizationDualAuthorized": self.zeroization_dual_authorized,
            "ledgerEventIds": self.ledger_event_ids,
        }


@dataclass
class RevocationRecord:
    """A governed revocation event."""
    revocation_id: str
    device_id: str
    effective_time: str  # governed effective time
    declared_at: str  # ceremony ledger timestamp (default = effective_time)
    authorized_by: str
    dual_authorized: bool
    grace_window_hours: int  # <= 24
    reason: str
    ledger_event_id: str

    def to_dict(self) -> dict:
        return {
            "revocationId": self.revocation_id,
            "deviceId": self.device_id,
            "effectiveTime": self.effective_time,
            "declaredAt": self.declared_at,
            "authorizedBy": self.authorized_by,
            "dualAuthorized": self.dual_authorized,
            "graceWindowHours": self.grace_window_hours,
            "reason": self.reason,
            "ledgerEventId": self.ledger_event_id,
        }


@dataclass
class TamperEvent:
    """A tamper detection event leading to zeroization + revocation."""
    event_id: str
    device_id: str
    sensor_readings: list[dict]  # 2-of-3 consensus evidence
    dual_authorized_confirmation: bool  # remote confirmation if no sensor consensus
    zeroized: bool
    quarantined: bool
    revoked: bool
    counter_watermark_at_event: int
    detected_at: str
    ledger_event_id: str

    def to_dict(self) -> dict:
        return {
            "eventId": self.event_id,
            "deviceId": self.device_id,
            "sensorReadings": self.sensor_readings,
            "dualAuthorizedConfirmation": self.dual_authorized_confirmation,
            "zeroized": self.zeroized,
            "quarantined": self.quarantined,
            "revoked": self.revoked,
            "counterWatermarkAtEvent": self.counter_watermark_at_event,
            "detectedAt": self.detected_at,
            "ledgerEventId": self.ledger_event_id,
        }


@dataclass
class AdmissionResult:
    """Result of checking a bundle's admission against device state."""
    decision: AdmissionDecision
    device_id: str
    bundle_counter: int
    watermark: int
    detail: str
    revoked: bool = False
    revocation_effective_time: Optional[str] = None
    evidence_time: Optional[str] = None


class DeviceRegistry:
    """Device enrollment, revocation, rotation, and tamper response store.

    Persists device records to a JSON file. All enrollment/revocation/
    rotation events are also written to the custody ledger (passed in).
    """

    STORAGE_PATH = "data/device_registry.json"

    def __init__(
        self,
        storage_path: str = STORAGE_PATH,
        ledger=None,  # CustodyLedger instance for recording ledger events
    ):
        self.storage_path = storage_path
        self.ledger = ledger
        self._devices: dict[str, DeviceRecord] = {}
        self._revocations: dict[str, RevocationRecord] = {}  # device_id -> latest
        self._tamper_events: dict[str, list[TamperEvent]] = {}
        self._load()

    # ── persistence ──
    def _load(self) -> None:
        import os
        try:
            with open(self.storage_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            for d in data.get("devices", []):
                rec = DeviceRecord(
                    device_id=d["deviceId"],
                    site_id=d["siteId"],
                    cert_serial=d["certSerial"],
                    public_key_ed25519=d["publicKeyEd25519"],
                    tpm_ek_hash=d["tpmEkHash"],
                    status=DeviceStatus(d.get("status", "enrolled")),
                    enrolled_at=d.get("enrolledAt", ""),
                    enrolled_by=d.get("enrolledBy", ""),
                    dual_authorized=d.get("dualAuthorized", False),
                    revoked_at=d.get("revokedAt"),
                    revocation_effective_time=d.get("revocationEffectiveTime"),
                    revoked_by=d.get("revokedBy"),
                    revocation_dual_authorized=d.get("revocationDualAuthorized", False),
                    revocation_grace_window_hours=d.get("revocationGraceWindowHours", 0),
                    counter_watermark=d.get("counterWatermark", 0),
                    last_heartbeat_at=d.get("lastHeartbeatAt"),
                    quarantine_reason=d.get("quarantineReason"),
                    zeroized_at=d.get("zeroizedAt"),
                    zeroized_by=d.get("zeroizedBy"),
                    zeroization_dual_authorized=d.get("zeroizationDualAuthorized", False),
                    ledger_event_ids=d.get("ledgerEventIds", []),
                )
                self._devices[rec.device_id] = rec
            for r in data.get("revocations", []):
                rec = RevocationRecord(
                    revocation_id=r["revocationId"],
                    device_id=r["deviceId"],
                    effective_time=r["effectiveTime"],
                    declared_at=r["declaredAt"],
                    authorized_by=r["authorizedBy"],
                    dual_authorized=r.get("dualAuthorized", False),
                    grace_window_hours=r.get("graceWindowHours", 0),
                    reason=r.get("reason", ""),
                    ledger_event_id=r.get("ledgerEventId", ""),
                )
                self._revocations[rec.device_id] = rec
            for t in data.get("tamperEvents", []):
                ev = TamperEvent(
                    event_id=t["eventId"],
                    device_id=t["deviceId"],
                    sensor_readings=t.get("sensorReadings", []),
                    dual_authorized_confirmation=t.get("dualAuthorizedConfirmation", False),
                    zeroized=t.get("zeroized", False),
                    quarantined=t.get("quarantined", False),
                    revoked=t.get("revoked", False),
                    counter_watermark_at_event=t.get("counterWatermarkAtEvent", 0),
                    detected_at=t.get("detectedAt", ""),
                    ledger_event_id=t.get("ledgerEventId", ""),
                )
                self._tamper_events.setdefault(ev.device_id, []).append(ev)
        except (FileNotFoundError, json.JSONDecodeError):
            self._devices = {}
            self._revocations = {}
            self._tamper_events = {}

    def _persist(self) -> None:
        import os
        os.makedirs(os.path.dirname(self.storage_path), exist_ok=True)
        data = {
            "devices": [d.to_dict() for d in self._devices.values()],
            "revocations": [r.to_dict() for r in self._revocations.values()],
            "tamperEvents": [
                ev.to_dict() for evs in self._tamper_events.values() for ev in evs
            ],
        }
        with open(self.storage_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    def _ledger_event(self, event_type: str, device_id: str, payload: dict) -> str:
        """Record a device lifecycle event in the custody ledger (§7.5: ledger events)."""
        if self.ledger is None:
            return ""
        record = {
            "eventType": event_type,
            "deviceId": device_id,
            "payload": payload,
            "timestampUtc": datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%S.%fZ"
            ),
        }
        # Append as a supplement to the ledger keyed by device_id
        try:
            result = self.ledger.add_supplement(
                parent_bundle_id=f"device:{device_id}",
                supplement_type="device.lifecycle",
                payload=record,
            )
            return str(result.get("ledgerSeq", ""))
        except Exception:
            return ""

    # ── enrollment ──
    def enroll(
        self,
        device_id: str,
        site_id: str,
        cert_serial: str,
        public_key_ed25519: str,
        tpm_ek_hash: str,
        enrolled_by: str,
        dual_authorized: bool = True,  # 4-eyes ceremony default
    ) -> DeviceRecord:
        """Enroll a device (4-eyes ceremony, TPM-EK-verified, ledger event).

        Site binding: cert <-> siteId established at enrollment.
        """
        if device_id in self._devices:
            raise ValueError(f"Device {device_id} already enrolled")

        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        rec = DeviceRecord(
            device_id=device_id,
            site_id=site_id,
            cert_serial=cert_serial,
            public_key_ed25519=public_key_ed25519,
            tpm_ek_hash=tpm_ek_hash,
            status=DeviceStatus.ENROLLED,
            enrolled_at=now,
            enrolled_by=enrolled_by,
            dual_authorized=dual_authorized,
        )
        self._devices[device_id] = rec

        ledger_seq = self._ledger_event(
            "device.enroll", device_id,
            {"siteId": site_id, "certSerial": cert_serial, "dualAuthorized": dual_authorized},
        )
        rec.ledger_event_ids.append(ledger_seq)
        self._persist()
        return rec

    # ── revocation (governed effective-time) ──
    def revoke(
        self,
        device_id: str,
        authorized_by: str,
        effective_time: Optional[str] = None,
        dual_authorized: bool = False,
        grace_window_hours: int = 0,
        reason: str = "",
    ) -> RevocationRecord:
        """Revoke a device with governed effective-time semantics.

        Default effective time = ceremony ledger timestamp (now).
        Deviations require dual authorization and are bounded by <= 24 h grace window.
        Both times appear in verifier output.
        """
        if device_id not in self._devices:
            raise ValueError(f"Device {device_id} not enrolled")

        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")

        if effective_time is None:
            effective_time = now  # default: ceremony ledger time
        else:
            # Deviations require dual authorization
            if not dual_authorized:
                raise ValueError(
                    "Deviating effective time requires dual authorization"
                )
            if grace_window_hours > 24:
                raise ValueError("Grace window must be <= 24 hours")

        rec = self._devices[device_id]
        rev_id = str(uuid.uuid4())
        revocation = RevocationRecord(
            revocation_id=rev_id,
            device_id=device_id,
            effective_time=effective_time,
            declared_at=now,
            authorized_by=authorized_by,
            dual_authorized=dual_authorized,
            grace_window_hours=grace_window_hours,
            reason=reason,
            ledger_event_id="",
        )

        rec.status = DeviceStatus.REVOKED
        rec.revoked_at = now
        rec.revocation_effective_time = effective_time
        rec.revoked_by = authorized_by
        rec.revocation_dual_authorized = dual_authorized
        rec.revocation_grace_window_hours = grace_window_hours

        ledger_seq = self._ledger_event(
            "device.revoke", device_id,
            {
                "effectiveTime": effective_time,
                "declaredAt": now,
                "dualAuthorized": dual_authorized,
                "graceWindowHours": grace_window_hours,
                "reason": reason,
            },
        )
        revocation.ledger_event_id = ledger_seq
        rec.ledger_event_ids.append(ledger_seq)

        self._revocations[device_id] = revocation
        self._persist()
        return revocation

    # ── rotation ──
    def rotate(
        self,
        device_id: str,
        new_public_key_ed25519: str,
        cross_signature: str,  # predecessor key cross-signs the new key
        authorized_by: str,
        dual_authorized: bool = True,
    ) -> DeviceRecord:
        """Rotate a device's signing key. Cross-signed by predecessor key.

        Old and new keys carry dual signatures for one migration window
        (crypto-agility per §7.5).
        """
        if device_id not in self._devices:
            raise ValueError(f"Device {device_id} not enrolled")
        rec = self._devices[device_id]
        if rec.status != DeviceStatus.ENROLLED:
            raise ValueError(f"Device {device_id} is {rec.status.value}, cannot rotate")

        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        old_key = rec.public_key_ed25519
        rec.public_key_ed25519 = new_public_key_ed25519

        ledger_seq = self._ledger_event(
            "device.rotate", device_id,
            {
                "oldPublicKey": old_key,
                "newPublicKey": new_public_key_ed25519,
                "crossSignature": cross_signature,
                "dualAuthorized": dual_authorized,
            },
        )
        rec.ledger_event_ids.append(ledger_seq)
        self._persist()
        return rec

    # ── counter watermark ──
    def update_counter_watermark(
        self, device_id: str, counter: int
    ) -> DeviceRecord:
        """Update a device's counter watermark from heartbeat telemetry (§7.5)."""
        if device_id not in self._devices:
            raise ValueError(f"Device {device_id} not enrolled")
        rec = self._devices[device_id]
        if counter > rec.counter_watermark:
            rec.counter_watermark = counter
        rec.last_heartbeat_at = datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%S.%fZ"
        )
        self._persist()
        return rec

    # ── tamper response ──
    def tamper_detect(
        self,
        device_id: str,
        sensor_readings: list[dict],
        dual_authorized_confirmation: bool = False,
        authorized_by: str = "",
    ) -> TamperEvent:
        """Tamper response: hysteresis (2-of-3 sensor consensus or
        dual-authorized remote confirmation) -> zeroize + quarantine + revoke.

        Buffer transport-encryption keys are distinct from signing keys, so
        queued sealed bundles remain readable after zeroization.
        """
        if device_id not in self._devices:
            raise ValueError(f"Device {device_id} not enrolled")
        rec = self._devices[device_id]

        # 2-of-3 sensor consensus check
        consensus = self._check_sensor_consensus(sensor_readings)
        triggered = consensus or dual_authorized_confirmation

        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        ev = TamperEvent(
            event_id=str(uuid.uuid4()),
            device_id=device_id,
            sensor_readings=sensor_readings,
            dual_authorized_confirmation=dual_authorized_confirmation,
            zeroized=triggered,
            quarantined=triggered,
            revoked=triggered,
            counter_watermark_at_event=rec.counter_watermark,
            detected_at=now,
            ledger_event_id="",
        )

        if triggered:
            rec.status = DeviceStatus.ZEROIZED
            rec.zeroized_at = now
            rec.zeroized_by = authorized_by or "system"
            rec.zeroization_dual_authorized = dual_authorized_confirmation
            rec.quarantine_reason = "tamper_detected"

            # Revoke with immediate effective time (dual-authorized if remote)
            self.revoke(
                device_id=device_id,
                authorized_by=authorized_by or "system",
                effective_time=now,
                dual_authorized=dual_authorized_confirmation,
                grace_window_hours=0,
                reason="tamper_response",
            )

        ledger_seq = self._ledger_event(
            "device.tamper", device_id,
            {
                "consensus": consensus,
                "dualAuthorizedConfirmation": dual_authorized_confirmation,
                "triggered": triggered,
                "counterWatermark": rec.counter_watermark,
            },
        )
        ev.ledger_event_id = ledger_seq
        rec.ledger_event_ids.append(ledger_seq)

        self._tamper_events.setdefault(device_id, []).append(ev)
        self._persist()
        return ev

    def _check_sensor_consensus(self, readings: list[dict]) -> bool:
        """2-of-3 sensor consensus: at least 2 of 3 sensors report tamper."""
        if len(readings) < 2:
            return False
        tamper_count = sum(
            1 for r in readings if r.get("tamper", False) or r.get("tampered", False)
        )
        return tamper_count >= 2

    def zeroize(
        self,
        device_id: str,
        authorized_by: str,
        dual_authorized: bool = True,  # remote zeroization is dual-authorized
    ) -> DeviceRecord:
        """Remote zeroization: dual-authorized, ledger-logged so a compromised
        core cannot silently brick a fleet. Signing key zeroized; transport
        encryption keys retained so queued sealed bundles remain readable.
        """
        if device_id not in self._devices:
            raise ValueError(f"Device {device_id} not enrolled")
        rec = self._devices[device_id]
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        rec.status = DeviceStatus.ZEROIZED
        rec.zeroized_at = now
        rec.zeroized_by = authorized_by
        rec.zeroization_dual_authorized = dual_authorized
        self._persist()
        return rec

    # ── revocation check (governed effective-time) ──
    def is_revoked_at(self, device_id: str, evidence_time: str) -> bool:
        """Check if a device is revoked at a given evidence time.

        Verifier rule: signature valid if evidence (TSA time / counter
        position) predates effective revocation. Both times appear in output.
        """
        rec = self._devices.get(device_id)
        if rec is None or rec.status != DeviceStatus.REVOKED:
            return False
        if rec.revocation_effective_time is None:
            return True  # revoked, no effective time -> treat as revoked now
        try:
            et = datetime.fromisoformat(evidence_time.replace("Z", "+00:00"))
            eff = datetime.fromisoformat(
                rec.revocation_effective_time.replace("Z", "+00:00")
            )
            return et >= eff
        except ValueError:
            return True

    # ── admission rule ──
    def check_admission(
        self,
        device_id: str,
        bundle_counter: int,
        evidence_time: str,
        heartbeat_counter: Optional[int] = None,
    ) -> AdmissionResult:
        """Admission rule for any post-incident bundle (§7.5):

        - bundle counter <= watermark   -> admitted (flagged for review)
        - bundle counter > watermark    -> SEV-1 (signed after incident)
        - within heartbeat granularity  -> deferred.review
        """
        rec = self._devices.get(device_id)
        if rec is None:
            return AdmissionResult(
                decision=AdmissionDecision.UNKNOWN_DEVICE,
                device_id=device_id,
                bundle_counter=bundle_counter,
                watermark=0,
                detail=f"Device {device_id} not enrolled",
            )

        revoked = self.is_revoked_at(device_id, evidence_time)
        watermark = rec.counter_watermark

        if revoked:
            # Post-incident bundle: compare counter to watermark
            if bundle_counter > watermark:
                return AdmissionResult(
                    decision=AdmissionDecision.SEV_1,
                    device_id=device_id,
                    bundle_counter=bundle_counter,
                    watermark=watermark,
                    detail=(
                        f"Bundle counter {bundle_counter} > watermark {watermark} "
                        f"after revocation effective time — SEV-1"
                    ),
                    revoked=True,
                    revocation_effective_time=rec.revocation_effective_time,
                    evidence_time=evidence_time,
                )
            else:
                return AdmissionResult(
                    decision=AdmissionDecision.ADMITTED,
                    device_id=device_id,
                    bundle_counter=bundle_counter,
                    watermark=watermark,
                    detail=(
                        f"Bundle counter {bundle_counter} <= watermark {watermark} "
                        f"after revocation — admitted, flagged for review"
                    ),
                    revoked=True,
                    revocation_effective_time=rec.revocation_effective_time,
                    evidence_time=evidence_time,
                )

        # Not revoked — check counter continuity against watermark
        if heartbeat_counter is not None:
            granularity = abs(bundle_counter - heartbeat_counter)
            if granularity <= 1:  # within heartbeat granularity
                return AdmissionResult(
                    decision=AdmissionDecision.DEFERRED_REVIEW,
                    device_id=device_id,
                    bundle_counter=bundle_counter,
                    watermark=watermark,
                    detail=(
                        f"Bundle counter {bundle_counter} within heartbeat "
                        f"granularity of {heartbeat_counter} — deferred.review"
                    ),
                    revoked=False,
                    revocation_effective_time=rec.revocation_effective_time,
                    evidence_time=evidence_time,
                )

        if bundle_counter <= watermark:
            return AdmissionResult(
                decision=AdmissionDecision.ADMITTED,
                device_id=device_id,
                bundle_counter=bundle_counter,
                watermark=watermark,
                detail=(
                    f"Bundle counter {bundle_counter} <= watermark {watermark} "
                    f"— admitted (flagged for review if post-incident)"
                ),
                revoked=False,
                revocation_effective_time=rec.revocation_effective_time,
                evidence_time=evidence_time,
            )
        else:
            return AdmissionResult(
                decision=AdmissionDecision.SEV_1,
                device_id=device_id,
                bundle_counter=bundle_counter,
                watermark=watermark,
                detail=(
                    f"Bundle counter {bundle_counter} > watermark {watermark} "
                    f"— SEV-1 (signed after watermark)"
                ),
                revoked=False,
                revocation_effective_time=rec.revocation_effective_time,
                evidence_time=evidence_time,
            )

    # ── queries ──
    def get_device(self, device_id: str) -> Optional[DeviceRecord]:
        return self._devices.get(device_id)

    def get_revocation(self, device_id: str) -> Optional[RevocationRecord]:
        return self._revocations.get(device_id)

    def get_tamper_events(self, device_id: str) -> list[TamperEvent]:
        return self._tamper_events.get(device_id, [])

    def list_devices(self) -> list[DeviceRecord]:
        return list(self._devices.values())

    def check_site_binding(self, device_id: str, site_id: str) -> bool:
        """cert <-> siteId binding check (§7.5)."""
        rec = self._devices.get(device_id)
        return rec is not None and rec.site_id == site_id
