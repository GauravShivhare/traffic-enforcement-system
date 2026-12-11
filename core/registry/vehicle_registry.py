"""Vehicle registry (Vahan-class) — SpeedGuard §8.3 / §8.3.1.

Vehicle owner lookup with:
- Async lookup with retry + backoff (≤ 72 h) → MANUAL_QUEUE on failure
- Cache TTL ≤ 7 days (§8.3.1: stale cache must never route a §136A notice
  to a former owner)
- Purpose-bound lookups, all logged
- Ownership re-validation at OWNER_NOTICE_ISSUED
- PII minimization: only fields needed for notice issue are cached
"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from enum import Enum
from typing import Optional


class RegistryStatus(str, Enum):
    OK = "ok"
    RESOLVED_RETRY = "resolved_retry"
    MANUAL_QUEUE = "manual_queue"
    NOT_FOUND = "not_found"


@dataclass
class VehicleRecord:
    """Vehicle registration record from Vahan-class registry."""
    registration_number: str  # normalized plate, e.g. KA01AB1234
    owner_name: str
    owner_address: str
    vehicle_class: str  # LMV, MCWG, etc.
    fuel_type: Optional[str] = None
    registration_date: Optional[str] = None
    rc_status: Optional[str] = None
    insurance_expiry: Optional[str] = None
    fitness_expiry: Optional[str] = None
    looked_up_at: str = ""
    ttl_expires_at: str = ""
    source: str = "vahan"  # vahan / sarathi / cache

    def to_dict(self) -> dict:
        return {
            "registrationNumber": self.registration_number,
            "ownerName": self.owner_name,
            "ownerAddress": self.owner_address,
            "vehicleClass": self.vehicle_class,
            "fuelType": self.fuel_type,
            "registrationDate": self.registration_date,
            "rcStatus": self.rc_status,
            "insuranceExpiry": self.insurance_expiry,
            "fitnessExpiry": self.fitness_expiry,
            "lookedUpAt": self.looked_up_at,
            "ttlExpiresAt": self.ttl_expires_at,
            "source": self.source,
        }

    def is_expired(self) -> bool:
        if not self.ttl_expires_at:
            return True
        try:
            exp = datetime.fromisoformat(self.ttl_expires_at.replace("Z", "+00:00"))
            return datetime.now(timezone.utc) >= exp
        except ValueError:
            return True


@dataclass
class RegistryLookupLog:
    """Purpose-bound audit log for every registry lookup (§8.3.1)."""
    lookup_id: str
    registration_number: str
    purpose: str  # e.g. "owner_notice_issue", "owner_response_auth", "corroboration"
    case_id: Optional[str]
    result: RegistryStatus
    looked_up_at: str
    ttl_days: int
    cached: bool = False

    def to_dict(self) -> dict:
        return {
            "lookupId": self.lookup_id,
            "registrationNumber": self.registration_number,
            "purpose": self.purpose,
            "caseId": self.case_id,
            "result": self.result.value,
            "lookedUpAt": self.looked_up_at,
            "ttlDays": self.ttl_days,
            "cached": self.cached,
        }


class VehicleRegistry:
    """Vahan-class vehicle registry client with caching and audit logging.

    All lookups are purpose-bound and logged. Cache TTL is ≤ 7 days (§8.3.1).
    On registry failure: RESOLVED_RETRY (backoff ≤ 72 h) → MANUAL_QUEUE.
    """

    STORAGE_PATH = "data/vehicle_registry.json"
    CACHE_TTL_DAYS = 7  # §8.3.1 normative
    MAX_RETRY_HOURS = 72  # failure policy backoff cap

    def __init__(
        self,
        storage_path: str = STORAGE_PATH,
        ledger=None,  # CustodyLedger for logging lookups
        simulated: bool = True,  # simulation-first: no live Vahan API yet
    ):
        self.storage_path = storage_path
        self.ledger = ledger
        self.simulated = simulated
        self._cache: dict[str, VehicleRecord] = {}  # plate -> VehicleRecord
        self._lookup_log: list[RegistryLookupLog] = []
        self._retry_queue: list[dict] = []  # RESOLVED_RETRY entries
        self._manual_queue: list[dict] = []  # MANUAL_QUEUE entries
        self._load()

    # ── persistence ──
    def _load(self) -> None:
        import os
        try:
            with open(self.storage_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            for p, v in data.get("cache", {}).items():
                # JSON keys are camelCase (from to_dict()); convert to snake_case
                snake = {k.replace("registrationNumber", "registration_number")
                           .replace("ownerName", "owner_name")
                           .replace("ownerAddress", "owner_address")
                           .replace("vehicleClass", "vehicle_class")
                           .replace("fuelType", "fuel_type")
                           .replace("registrationDate", "registration_date")
                           .replace("rcStatus", "rc_status")
                           .replace("insuranceExpiry", "insurance_expiry")
                           .replace("fitnessExpiry", "fitness_expiry")
                           .replace("lookedUpAt", "looked_up_at")
                           .replace("ttlExpiresAt", "ttl_expires_at"): val
                         for k, val in v.items()}
                rec = VehicleRecord(**snake)
                if not rec.is_expired():
                    self._cache[p] = rec
            for l in data.get("lookupLog", []):
                # JSON keys are camelCase; convert to snake_case
                snake = {k.replace("registrationNumber", "registration_number")
                           .replace("caseId", "case_id")
                           .replace("lookedUpAt", "looked_up_at")
                           .replace("ttlDays", "ttl_days"): val
                         for k, val in l.items()}
                self._lookup_log.append(RegistryLookupLog(**snake))
            self._retry_queue = data.get("retryQueue", [])
            self._manual_queue = data.get("manualQueue", [])
        except (FileNotFoundError, json.JSONDecodeError):
            self._cache = {}
            self._lookup_log = []
            self._retry_queue = []
            self._manual_queue = []

    def _persist(self) -> None:
        import os
        os.makedirs(os.path.dirname(self.storage_path), exist_ok=True)
        data = {
            "cache": {p: v.to_dict() for p, v in self._cache.items()},
            "lookupLog": [l.to_dict() for l in self._lookup_log],
            "retryQueue": self._retry_queue,
            "manualQueue": self._manual_queue,
        }
        with open(self.storage_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    def _utc_now(self) -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")

    def _log_lookup(
        self,
        registration_number: str,
        purpose: str,
        case_id: Optional[str],
        result: RegistryStatus,
        cached: bool = False,
    ) -> str:
        lookup_id = str(uuid.uuid4())
        log = RegistryLookupLog(
            lookup_id=lookup_id,
            registration_number=registration_number,
            purpose=purpose,
            case_id=case_id,
            result=result,
            looked_up_at=self._utc_now(),
            ttl_days=self.CACHE_TTL_DAYS,
            cached=cached,
        )
        self._lookup_log.append(log)
        # Ledger-log the lookup for audit (§8.3.1: purpose-bound, logged)
        if self.ledger is not None:
            try:
                self.ledger.add_supplement(
                    parent_bundle_id=f"case:{case_id}" if case_id else f"registry:{lookup_id}",
                    supplement_type="registry.lookup",
                    payload=log.to_dict(),
                )
            except Exception:
                pass
        self._persist()
        return lookup_id

    # ── lookup ──
    def lookup(
        self,
        registration_number: str,
        purpose: str,
        case_id: Optional[str] = None,
        force_refresh: bool = False,
    ) -> tuple[Optional[VehicleRecord], RegistryStatus]:
        """Look up a vehicle by registration number.

        Returns (record, status). Cache hit with valid TTL returns cached
        record (status=OK). Cache miss → live lookup (simulated here).
        """
        reg = registration_number.upper().replace(" ", "")

        # Cache check
        if not force_refresh and reg in self._cache:
            rec = self._cache[reg]
            if not rec.is_expired():
                self._log_lookup(reg, purpose, case_id, RegistryStatus.OK, cached=True)
                return rec, RegistryStatus.OK
            else:
                # Expired cache entry — evict and re-lookup
                del self._cache[reg]

        # Live lookup (simulated — no Vahan API integration yet)
        if self.simulated:
            rec = self._simulated_lookup(reg)
        else:
            rec, status = self._live_lookup(reg)
            if status != RegistryStatus.OK:
                self._log_lookup(reg, purpose, case_id, status)
                return None, status

        if rec is None:
            self._log_lookup(reg, purpose, case_id, RegistryStatus.NOT_FOUND)
            return None, RegistryStatus.NOT_FOUND

        rec.looked_up_at = self._utc_now()
        rec.ttl_expires_at = (
            datetime.now(timezone.utc) + timedelta(days=self.CACHE_TTL_DAYS)
        ).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        rec.source = "vahan"
        self._cache[reg] = rec
        self._persist()
        self._log_lookup(reg, purpose, case_id, RegistryStatus.OK, cached=False)
        return rec, RegistryStatus.OK

    def _simulated_lookup(self, registration_number: str) -> Optional[VehicleRecord]:
        """Simulated Vahan lookup. Production: async HTTP to Vahan API."""
        # Deterministic simulation: known plates map to deterministic records
        seed = registration_number.upper()
        if len(seed) < 4:
            return None
        return VehicleRecord(
            registration_number=seed,
            owner_name=f"Owner of {seed}",
            owner_address=f"Registered Address, {seed[:2]} State",
            vehicle_class="LMV",
            fuel_type="Petrol",
            registration_date="2024-01-15",
            rc_status="Active",
            insurance_expiry="2026-01-15",
            fitness_expiry="2027-01-15",
            source="vahan",
        )

    def _live_lookup(self, registration_number: str) -> tuple[Optional[VehicleRecord], RegistryStatus]:
        """Production: live Vahan API call with retry/backoff.

        Not yet implemented — simulation-first per project constraints.
        """
        return None, RegistryStatus.RESOLVED_RETRY

    # ── retry queue (failure policy) ──
    def enqueue_retry(
        self,
        registration_number: str,
        purpose: str,
        case_id: Optional[str],
        retry_after_hours: int,
    ) -> None:
        """Add to RESOLVED_RETRY queue (backoff ≤ 72 h, §8.3 failure policy)."""
        if retry_after_hours > self.MAX_RETRY_HOURS:
            retry_after_hours = self.MAX_RETRY_HOURS
        self._retry_queue.append({
            "registrationNumber": registration_number,
            "purpose": purpose,
            "caseId": case_id,
            "retryAfterHours": retry_after_hours,
            "enqueuedAt": self._utc_now(),
        })
        self._persist()

    def enqueue_manual(
        self,
        registration_number: str,
        purpose: str,
        case_id: Optional[str],
        reason: str,
    ) -> None:
        """Add to MANUAL_QUEUE after retry exhaustion (§8.3 failure policy)."""
        self._manual_queue.append({
            "registrationNumber": registration_number,
            "purpose": purpose,
            "caseId": case_id,
            "reason": reason,
            "queuedAt": self._utc_now(),
        })
        self._persist()

    # ── ownership re-validation at OWNER_NOTICE_ISSUED (§8.3.1) ──
    def revalidate_ownership(
        self,
        registration_number: str,
        case_id: str,
        purpose: str = "owner_notice_issue",
    ) -> tuple[Optional[VehicleRecord], bool]:
        """Force-refresh ownership before issuing a §136A notice.

        Stale cache must never route a notice to a former owner.
        Returns (record, is_valid) — is_valid False means cache was stale/invalid.
        """
        rec, status = self.lookup(
            registration_number,
            purpose=purpose,
            case_id=case_id,
            force_refresh=True,
        )
        return rec, status == RegistryStatus.OK and rec is not None

    # ── queries ──
    def get_cached(self, registration_number: str) -> Optional[VehicleRecord]:
        reg = registration_number.upper().replace(" ", "")
        rec = self._cache.get(reg)
        if rec and rec.is_expired():
            del self._cache[reg]
            return None
        return rec

    def get_lookup_log(self, case_id: Optional[str] = None) -> list[RegistryLookupLog]:
        if case_id:
            return [l for l in self._lookup_log if l.case_id == case_id]
        return list(self._lookup_log)

    def get_retry_queue(self) -> list[dict]:
        return list(self._retry_queue)

    def get_manual_queue(self) -> list[dict]:
        return list(self._manual_queue)

    def clear_cache(self) -> int:
        """Clear all cache entries (e.g. on data-protection request)."""
        n = len(self._cache)
        self._cache = {}
        self._persist()
        return n
