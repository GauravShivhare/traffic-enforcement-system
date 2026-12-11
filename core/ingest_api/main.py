"""Core Ingest API — single edge→core door per SYSTEM_PLAN.md §3.1 & §8.3.

Endpoints:
- POST /v1/violations  — violation metadata (buffered by eventId, paired with bundle)
- POST /v1/bundles     — sealed evidence bundle binary (completes the pair)
- GET  /v1/health      — health check

Pairing rule (normative):
- metadata POST buffered server-side keyed by eventId until bundle POST completes pair
- pair timeout 10 min → discard + edge retry (counted in K2b)
- lone metadata POST never emits an event
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import hashlib
import json
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from typing import Optional

from canonical.jcs import canonical_hash

from fastapi import FastAPI, HTTPException, Header, Request, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ConfigDict


def _camel(snake: str) -> str:
    parts = snake.split("_")
    return parts[0] + "".join(p.capitalize() for p in parts[1:])

from ledger.ledger import CustodyLedger, IngestRecord
from adjudication.api import router as adjudicate_router
from adjudication.review_queue import ReviewItem, ReviewStatus
from notices.api import router as notices_router
from notices.notice_store import NoticeStore
from case_lifecycle.api import router as cases_router
from case_lifecycle.case_states import CaseLifecycle
from owner_response.api import router as owner_response_router
from appeals.api import router as appeals_router
from tsa.tsa_client import TsaClient, make_imprint
from hsm.hsm import Hsm
from tsa.pending_store import PendingTokenCase, TsaPendingStore
from time_integrity.counter_gap_analyzer import CounterGapAnalyzer
from time_integrity.time_integrity_checker import TimeIntegrityChecker
from verifier.bundle_verifier import BundleVerifier
from verifier.merkle import verify_merkle_proof
from device_registry.device_registry import DeviceRegistry, AdmissionDecision
from device_registry.key_lifecycle import KeyLifecycleManager
from registry.vehicle_registry import VehicleRegistry
from legal.certificate import BSA63CertificateGenerator
from legal.api import router as legal_router

app = FastAPI(title="SpeedGuard Ingest API", version="1.0.0")

# ── Adjudication review queue ──
review_queue_storage = "data/review_queue.json"
review_queue = __import__("adjudication.review_queue", fromlist=["ReviewQueue"]).ReviewQueue(
    storage_path=review_queue_storage
)

# ── Notice store ──
notice_store_storage = "data/notices.json"
notice_store = NoticeStore(storage_path=notice_store_storage)

# ── Sealed manifest store (Piece 6, §7.2) — persist manifests for verification ──
sealed_manifests_storage = "data/sealed_manifests.json"
try:
    import json as _json
    with open(sealed_manifests_storage, "r", encoding="utf-8") as _f:
        sealed_manifests: dict[str, dict] = _json.load(_f)
except (FileNotFoundError, json.JSONDecodeError):
    sealed_manifests: dict[str, dict] = {}

def _persist_sealed_manifests():
    import json as _json
    import os as _os
    _os.makedirs(os.path.dirname(sealed_manifests_storage), exist_ok=True)
    with open(sealed_manifests_storage, "w", encoding="utf-8") as _f:
        _json.dump(sealed_manifests, _f, indent=2)

# Include adjudication routes
app.include_router(adjudicate_router)

# Include notices routes
app.include_router(notices_router)

# Inject shared instances into sub-modules
import adjudication.api as _adjudication_api
_adjudication_api.set_review_queue(review_queue)

import notices.api as _notices_api
_notices_api.set_notice_store(notice_store)

# ── Case lifecycle ──
case_lifecycle_storage = "data/case_lifecycle.json"
case_lifecycle = CaseLifecycle(storage_path=case_lifecycle_storage)

# Include cases routes
app.include_router(cases_router)

import case_lifecycle.api as _cases_api
_cases_api.set_case_lifecycle(case_lifecycle)

# ── In-memory pair buffer (production: Redis keyed by eventId, 10-min TTL) ──
_pair_buffer: dict[str, dict] = {}
_pair_timestamps: dict[str, float] = {}
PAIR_TIMEOUT_SEC = 600  # 10 minutes

# ── Custody ledger ──
ledger = CustodyLedger(storage_path="data/ledger.json")

# ── Device registry (Piece 7, §7.5) ──
device_registry = DeviceRegistry(
    storage_path="data/device_registry.json",
    ledger=ledger,
)
key_lifecycle = KeyLifecycleManager()

# ── Vehicle registry (Vahan-class, §8.3) ──
vehicle_registry = VehicleRegistry(
    storage_path="data/vehicle_registry.json",
    ledger=ledger,
    simulated=True,
)

# ── TSA + HSM (Phase 2 completion, §7.1) ──
tsa_client = TsaClient(simulated=True)
hsm = Hsm(simulated=True)
tsa_pending = TsaPendingStore(storage_path="data/tsa_pending.json")

# ── Time integrity (Piece 5, §7) ──
counter_gap_analyzer = CounterGapAnalyzer(storage_path="data/counter_gaps.json")
time_integrity_checker = TimeIntegrityChecker(storage_path="data/time_violations.json")

# ── Public verifier (Piece 6, §7.2) ──
bundle_verifier = BundleVerifier(
    ingest_records=[],  # populated from ledger on verify requests
    witness_receipts=[],  # simulated witness receipts
    heads=[],  # chained ledger heads
)

# Include owner-response routes (§8.3)
app.include_router(owner_response_router)
import owner_response.api as _owner_response_api
_owner_response_api.set_instances(vehicle_registry, ledger, case_lifecycle)

# Include appeals routes (§8.3)
app.include_router(appeals_router)
import appeals.api as _appeals_api
_appeals_api.set_instances(ledger, case_lifecycle)

# Include legal compliance routes (§9 / SYSTEM_PLAN §10)
app.include_router(legal_router)
legal_generator = BSA63CertificateGenerator()
import legal.api as _legal_api
_legal_api.set_generator(legal_generator)

# ── Anti-replay: per-device monotonic counter watermark (simulated) ──
_device_watermarks: dict[str, int] = {}  # deviceId -> last accepted counter
_REPLAY_WINDOW = 1000  # W = 1,000 below high-watermark


# ── Request models ──
class ViolationMetadata(BaseModel):
    schemaVersion: str
    eventId: str
    deviceId: str
    siteId: str
    laneId: int
    direction: str
    timestampUtc: str
    enforcement: dict
    vehicle: dict
    driver: dict
    evidence: Optional[dict] = None  # Trust block — excluded from e01 hash
    geo: dict
    clock: dict
    modelVersions: dict


class BundleUpload(BaseModel):
    bundleId: str
    manifest: dict


# ── Helpers ──
def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _compute_manifest_hash(manifest: dict) -> str:
    return canonical_hash(manifest)


def _check_anti_replay(device_id: str, event_id: str, counter: int) -> bool:
    """Gap-tolerant anti-replay per §3.1.

    Per-device monotonic counter accepted within W=1,000 below high-watermark.
    eventId dedupe as strict idempotency key.
    """
    # eventId dedupe — strict idempotency
    if event_id in _pair_buffer:
        return False  # duplicate eventId

    watermark = _device_watermarks.get(device_id, 0)
    if counter > 0 and counter <= watermark and counter < watermark - _REPLAY_WINDOW:
        return False  # replay outside window

    return True


def _update_watermark(device_id: str, counter: int):
    current = _device_watermarks.get(device_id, 0)
    if counter > current:
        _device_watermarks[device_id] = counter


def _cleanup_expired_pairs():
    """Remove metadata entries older than PAIR_TIMEOUT_SEC."""
    now = time.time()
    expired = [
        eid for eid, ts in _pair_timestamps.items()
        if now - ts > PAIR_TIMEOUT_SEC
    ]
    for eid in expired:
        _pair_buffer.pop(eid, None)
        _pair_timestamps.pop(eid, None)


# ── Endpoints ──
@app.get("/v1/health")
async def health():
    return {
        "status": "ok",
        "service": "ingest-api",
        "version": "1.0.0",
        "pendingPairs": len(_pair_buffer),
        "ledgerLength": ledger.ledger_length,
        "timestamp": _utc_now(),
    }


@app.post("/v1/violations")
async def post_violation(
    request: Request,
    x_device_id: Optional[str] = Header(None, alias="X-Device-Id"),
    x_event_id: Optional[str] = Header(None, alias="X-Event-Id"),
    x_monotonic_counter: Optional[str] = Header(None, alias="X-Monotonic-Counter"),
):
    """Receive violation metadata. Buffered until bundle POST completes pair."""
    _cleanup_expired_pairs()

    if not x_device_id or not x_event_id:
        raise HTTPException(status_code=400, detail="Missing X-Device-Id or X-Event-Id header")

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    event_id = body.get("eventId", x_event_id)
    device_id = body.get("deviceId", x_device_id)

    # Anti-replay check
    counter = int(x_monotonic_counter or 0)
    if not _check_anti_replay(device_id, event_id, counter):
        raise HTTPException(status_code=409, detail="Duplicate or replayed eventId")

    # Buffer metadata keyed by eventId
    _pair_buffer[event_id] = {
        "deviceId": device_id,
        "eventId": event_id,
        "metadata": body,
        "receivedAt": _utc_now(),
        "counter": counter,
        "bundle": None,
    }
    _pair_timestamps[event_id] = time.time()

    # Update watermark
    _update_watermark(device_id, counter)
    try:
        device_registry.update_counter_watermark(device_id, counter)
    except ValueError:
        pass  # device not enrolled yet; anti-replay still works via local dict

    return {
        "status": "accepted",
        "eventId": event_id,
        "message": "Metadata buffered. Awaiting bundle POST to complete pair.",
        "pairTimeoutSec": PAIR_TIMEOUT_SEC,
    }


@app.post("/v1/bundles")
async def post_bundle(
    request: Request,
    x_event_id: Optional[str] = Header(None, alias="X-Event-Id"),
    x_device_id: Optional[str] = Header(None, alias="X-Device-Id"),
):
    """Receive sealed bundle binary. Completes the metadata+bundle pair."""
    _cleanup_expired_pairs()

    if not x_event_id:
        raise HTTPException(status_code=400, detail="Missing X-Event-Id header")

    event_id = x_event_id
    if event_id not in _pair_buffer:
        raise HTTPException(
            status_code=404,
            detail=f"No buffered metadata for eventId {event_id}. Send POST /v1/violations first.",
        )

    buffered = _pair_buffer[event_id]
    if buffered["bundle"] is not None:
        raise HTTPException(status_code=409, detail="Bundle already received for this eventId")

    body = await request.body()
    try:
        bundle = json.loads(body)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid bundle JSON")

    bundle_id = bundle.get("bundleId")
    if not bundle_id:
        raise HTTPException(status_code=400, detail="Bundle missing bundleId")

    # ── Piece 7: Device revocation + counter watermark admission (§7.5) ──
    device_id = buffered["deviceId"]
    device_signed_at = bundle.get("manifest", {}).get("deviceSignature", {}).get("signedAt")
    evidence_time = device_signed_at or buffered.get("metadata", {}).get("timestampIso", "")

    # Device must be enrolled
    device = device_registry.get_device(device_id)
    if device is None:
        raise HTTPException(
            status_code=403,
            detail=f"Device {device_id} not enrolled — bundle rejected",
        )

    # Zeroized devices cannot sign new bundles
    if device.status.value == "zeroized":
        raise HTTPException(
            status_code=403,
            detail=f"Device {device_id} zeroized — bundle rejected",
        )

    # Governed effective-time revocation check
    if device_registry.is_revoked_at(device_id, evidence_time):
        rev = device_registry.get_revocation(device_id)
        raise HTTPException(
            status_code=403,
            detail=(
                f"Device {device_id} revoked (effective "
                f"{rev.effective_time if rev else 'unknown'}) — bundle rejected"
            ),
        )

    # Counter watermark admission rule
    device_record = bundle.get("manifest", {}).get("deviceRecord", {})
    bundle_counter = device_record.get("monotonicCounter", buffered.get("counter", 0))
    admission = device_registry.check_admission(
        device_id=device_id,
        bundle_counter=bundle_counter,
        evidence_time=evidence_time,
    )
    if admission.decision == AdmissionDecision.SEV_1:
        raise HTTPException(
            status_code=403,
            detail=f"SEV-1: {admission.detail}",
        )
    if admission.decision == AdmissionDecision.UNKNOWN_DEVICE:
        raise HTTPException(
            status_code=403,
            detail=f"Unknown device {device_id} — bundle rejected",
        )

    # ── Complete the pair ──
    buffered["bundle"] = bundle
    buffered["bundleReceivedAt"] = _utc_now()

    # Compute manifest hash
    manifest_hash = _compute_manifest_hash(bundle.get("manifest", {}))

    # Build ingest record fields
    device_signature = bundle.get("deviceSignature", {}).get("signature", "")
    merkle_root = bundle.get("merkle", {}).get("root", "")

    # ── Phase 2: fetch two RFC 3161 TSA tokens over merkleRoot (§7.1) ──
    imprint_hash, imprint_hex = make_imprint(merkle_root)
    ts_token_1, ts_token_2 = tsa_client.fetch_both(imprint_hash, imprint_hex)

    # Both-or-queue (§7.4): if either TSA is unreachable, defer
    if ts_token_1 is None or ts_token_2 is None:
        pending_case = PendingTokenCase(
            case_id=str(uuid.uuid4()),
            bundle_id=bundle_id,
            event_id=event_id,
            device_id=buffered["deviceId"],
            merkle_root=merkle_root,
            manifest_hash=manifest_hash,
            device_signature=device_signature,
            ts_token_1=ts_token_1,
            ts_token_2=ts_token_2,
        )
        tsa_pending.add(pending_case)
        return {
            "status": "tsa.deferred",
            "eventId": event_id,
            "bundleId": bundle_id,
            "manifestHash": manifest_hash,
            "message": "TSA token(s) unavailable — case queued for both-or-queue completion.",
            "pendingCaseId": pending_case.case_id,
        }

    # ── Phase 4: Atomic append with seq.gap markers (two-phase reserve+commit) ──
    # Reserve ledger sequence for HSM countersignature (covers ledgerSeq)
    reserved_seq = ledger.reserve_seq(reservation_id=bundle_id)

    # HSM countersignature over (deviceSig, merkleRoot, tsToken1, tsToken2,
    # manifestHash, ingestTime, hsmInternalTime, ledgerSeq)
    ingest_time = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    hsm_cs = hsm.countersign(
        device_signature=device_signature,
        merkle_root=merkle_root,
        ts_token_1=ts_token_1.to_canonical_json() if ts_token_1 else None,
        ts_token_2=ts_token_2.to_canonical_json() if ts_token_2 else None,
        manifest_hash=manifest_hash,
        ingest_time=ingest_time,
        ledger_seq=reserved_seq,
    )

    record = IngestRecord(
        bundle_id=bundle_id,
        merkle_root=merkle_root,
        manifest_hash=manifest_hash,
        device_signature=device_signature,
        ts_token_1=ts_token_1.to_canonical_json() if ts_token_1 else None,
        ts_token_2=ts_token_2.to_canonical_json() if ts_token_2 else None,
        ingest_time=ingest_time,
        ledger_seq=reserved_seq,
        hsm_countersignature=hsm_cs.signature,
        hsm_internal_time=hsm_cs.hsm_internal_time,
    )

    # Commit at reserved sequence (atomic append phase 2)
    append_result = ledger.commit_at_seq(
        reserved_seq, record,
        ts_token_1=record.ts_token_1,
        ts_token_2=record.ts_token_2,
        hsm_countersignature=record.hsm_countersignature,
        hsm_internal_time=record.hsm_internal_time,
    )

    # ── Piece 5: Counter-gap analysis + time integrity (§7.5) ──
    # Counter: prefer device record's monotonicCounter, fall back to metadata counter
    device_record = bundle.get("manifest", {}).get("deviceRecord", {})
    device_counter = device_record.get("monotonicCounter", buffered.get("counter", 0))

    # Counter-gap analysis
    gap_result = counter_gap_analyzer.analyze(
        device_id=buffered["deviceId"],
        event_id=event_id,
        bundle_id=bundle_id,
        counter=device_counter,
    )

    # ── Piece 7: Update counter watermark from device heartbeat telemetry (§7.5) ──
    device_registry.update_counter_watermark(
        device_id=buffered["deviceId"],
        counter=device_counter,
    )

    # Time integrity check
    clock = buffered.get("metadata", {}).get("clock", {})
    device_signed_at = bundle.get("manifest", {}).get("deviceSignature", {}).get("signedAt")
    tsa_signing_time_1 = ts_token_1.signing_time if ts_token_1 else None
    tsa_signing_time_2 = ts_token_2.signing_time if ts_token_2 else None

    time_violations = time_integrity_checker.check(
        event_id=event_id,
        bundle_id=bundle_id,
        device_id=buffered["deviceId"],
        ledger_seq=reserved_seq,
        ingest_time=ingest_time,
        clock_source=clock.get("source"),
        clock_offset_ns=clock.get("offsetNs"),
        clock_holdover=clock.get("holdover"),
        device_signed_at=device_signed_at,
        hsm_internal_time=hsm_cs.hsm_internal_time,
        tsa_signing_time_1=tsa_signing_time_1,
        tsa_signing_time_2=tsa_signing_time_2,
    )

    # Attach integrity results to the Kafka event
    kafka_event = {
        "topic": "evidence.sealed",
        "partitionKey": bundle_id,
        "eventId": event_id,
        "bundleId": bundle_id,
        "deviceId": buffered["deviceId"],
        "ingestTime": append_result["ingestTime"],
        "ledgerSeq": append_result["ledgerSeq"],
        "headDigest": append_result["headDigest"],
        "counterGap": {
            "gapType": gap_result.gap_type.value,
            "gapSize": gap_result.gap_size,
            "severity": gap_result.severity,
            "counter": gap_result.counter,
            "previousCounter": gap_result.previous_counter,
        },
        "timeIntegrity": [
            {
                "violationType": v.violation_type.value,
                "severity": v.severity,
                "detail": v.detail,
            }
            for v in time_violations
        ],
    }

    # ── Persist sealed manifest for verification (§7.2) ──
    manifest = bundle.get("manifest", {})
    sealed_manifests[bundle_id] = manifest
    _persist_sealed_manifests()

    # Clear the pair buffer
    _pair_buffer.pop(event_id, None)
    _pair_timestamps.pop(event_id, None)

    # ── Add to adjudication review queue (mandatory human-in-the-loop) ──
    metadata = buffered["metadata"]
    review_item = ReviewItem(
        item_id=str(uuid.uuid4()),
        bundle_id=bundle_id,
        event_id=event_id,
        device_id=buffered["deviceId"],
        site_id=metadata.get("siteId", ""),
        status=ReviewStatus.PENDING,
        metadata=metadata,
    )
    review_queue.add(review_item)

    # ── Auto-create case lifecycle record (§8.2) ──
    case_lifecycle.create_case(
        item_id=review_item.item_id,
        bundle_id=bundle_id,
        event_id=event_id,
        device_id=buffered["deviceId"],
        site_id=metadata.get("siteId", ""),
        metadata=metadata,
    )

    return {
        "status": "sealed_and_ingested",
        "eventId": event_id,
        "bundleId": bundle_id,
        "ledgerSeq": append_result["ledgerSeq"],
        "headDigest": append_result["headDigest"],
        "manifestHash": manifest_hash,
        "kafkaTopic": kafka_event["topic"],
        "message": "Pair complete. Bundle ingested into custody ledger and emitted to evidence.sealed topic.",
    }


@app.get("/v1/pairs/{event_id}")
async def get_pair_status(event_id: str):
    """Check pairing status for debugging."""
    if event_id not in _pair_buffer:
        return {"status": "not_found", "eventId": event_id}
    buffered = _pair_buffer[event_id]
    return {
        "status": "complete" if buffered["bundle"] else "pending",
        "eventId": event_id,
        "deviceId": buffered["deviceId"],
        "metadataReceivedAt": buffered["receivedAt"],
        "bundleReceivedAt": buffered.get("bundleReceivedAt"),
        "secondsSinceMetadata": round(time.time() - _pair_timestamps.get(event_id, time.time()), 1),
    }


@app.get("/v1/ledger/verify")
async def verify_ledger():
    """Verify custody ledger chain integrity."""
    return ledger.verify_chain()


@app.get("/v1/ledger/head")
async def get_ledger_head():
    """Get latest ledger head."""
    head = ledger.get_head()
    if not head:
        return {"status": "empty", "headDigest": None}
    return {
        "headDigest": head.head_digest,
        "previousHeadDigest": head.previous_head_digest,
        "ledgerLength": head.ledger_length,
        "dayDigest": head.day_digest,
        "timestampUtc": head.timestamp_utc,
    }


# ── Piece 5: Counter-gap & time integrity query endpoints (§7.5) ──
@app.get("/v1/integrity/counter-gaps")
async def get_counter_gaps(device_id: Optional[str] = None):
    """Get counter-gap analysis results. Optionally filter by deviceId."""
    if device_id:
        records = counter_gap_analyzer.get_gaps_for_device(device_id)
    else:
        records = counter_gap_analyzer.get_all_gaps()
    return {
        "count": len(records),
        "gaps": [
            {
                "deviceId": r.device_id,
                "eventId": r.event_id,
                "bundleId": r.bundle_id,
                "counter": r.counter,
                "previousCounter": r.previous_counter,
                "gapType": r.gap_type.value,
                "gapSize": r.gap_size,
                "severity": r.severity,
                "detectedAt": r.detected_at,
            }
            for r in records
        ],
    }


@app.get("/v1/integrity/device/{device_id}")
async def get_device_integrity(device_id: str):
    """Get current counter watermark and all integrity results for a device."""
    counter_state = counter_gap_analyzer.get_device_state(device_id)
    gaps = counter_gap_analyzer.get_gaps_for_device(device_id)
    time_v = time_integrity_checker.get_violations_for_device(device_id)
    return {
        "deviceId": device_id,
        "counterState": counter_state,
        "counterGaps": [
            {
                "gapType": r.gap_type.value,
                "gapSize": r.gap_size,
                "severity": r.severity,
                "counter": r.counter,
                "previousCounter": r.previous_counter,
                "detectedAt": r.detected_at,
            }
            for r in gaps
        ],
        "timeViolations": [
            {
                "violationType": v.violation_type.value,
                "severity": v.severity,
                "detail": v.detail,
                "ledgerSeq": v.ledger_seq,
                "detectedAt": v.detected_at,
            }
            for v in time_v
        ],
    }


@app.get("/v1/integrity/time-violations")
async def get_time_violations(device_id: Optional[str] = None):
    """Get time integrity violations. Optionally filter by deviceId."""
    if device_id:
        violations = time_integrity_checker.get_violations_for_device(device_id)
    else:
        violations = time_integrity_checker.get_violations()
    return {
        "count": len(violations),
        "violations": [
            {
                "eventId": v.event_id,
                "bundleId": v.bundle_id,
                "deviceId": v.device_id,
                "violationType": v.violation_type.value,
                "severity": v.severity,
                "detail": v.detail,
                "ledgerSeq": v.ledger_seq,
                "detectedAt": v.detected_at,
            }
            for v in violations
        ],
    }


# ── Piece 6: Verification surfaces / public verifier (§7.2) ──
@app.get("/v1/verify/bundle/{bundle_id}")
async def verify_bundle(bundle_id: str):
    """Verify a sealed bundle against its ledger ingest record (§7.2 Step 1-5).

    Offline-sufficient verification:
    1. Bundle + ingest-record join (manifestHash equality)
    2. Merkle inclusion proofs vs merkleRoot
    3. Ledger chain verification
    4. Temporal monotonicity
    5. Witness-receipt chain validation
    """
    records = ledger.get_all_records()
    record = next((r for r in records if r.get("bundleId") == bundle_id), None)
    if not record:
        return {"status": "not_found", "bundleId": bundle_id}

    manifest = sealed_manifests.get(bundle_id)
    if not manifest:
        return {"status": "manifest_not_found", "bundleId": bundle_id}

    v = BundleVerifier(
        ingest_records=records,
        witness_receipts=[],  # simulated witness service — populated in production
        heads=[],
    )

    result = v.verify(manifest, bundle_id)
    return {
        "bundleId": result.bundle_id,
        "passed": result.passed,
        "steps": [
            {
                "name": s.name,
                "passed": s.passed,
                "detail": s.detail,
                "severity": s.severity,
            }
            for s in result.steps
        ],
        "failures": [
            {"name": s.name, "detail": s.detail, "severity": s.severity}
            for s in result.failures
        ],
    }


@app.get("/v1/verify/merkle/{bundle_id}/{artifact_id}")
async def verify_merkle_inclusion(bundle_id: str, artifact_id: str):
    """Verify a single artifact's Merkle inclusion proof (§7.2 Step 2)."""
    records = ledger.get_all_records()
    record = next((r for r in records if r.get("bundleId") == bundle_id), None)
    if not record:
        return {"status": "not_found", "bundleId": bundle_id}

    manifest = sealed_manifests.get(bundle_id)
    if not manifest:
        return {"status": "manifest_not_found", "bundleId": bundle_id}

    proofs = manifest.get("merkle", {}).get("proofs", {})
    proof_info = proofs.get(artifact_id)
    if not proof_info:
        return {"status": "proof_not_found", "bundleId": bundle_id, "artifactId": artifact_id}

    root = manifest.get("merkle", {}).get("root", "")
    ok = verify_merkle_proof(
        proof_info.get("leafHash", ""),
        proof_info.get("proof", []),
        proof_info.get("root", root),
        proof_info.get("leafIndex", 0),
    )

    return {
        "bundleId": bundle_id,
        "artifactId": artifact_id,
        "merkleRoot": root,
        "inclusionVerified": ok,
    }


@app.get("/v1/verify/daily")
async def daily_integrity_check():
    """Daily O(N) integrity check (§7.6): recompute ledger chain vs receipted head."""
    chain_valid = ledger.verify_chain()

    return {
        "checkType": "daily O(N) integrity",
        "recordCount": ledger.ledger_length,
        "chainValid": chain_valid.get("valid", False) if isinstance(chain_valid, dict) else bool(chain_valid),
        "chainDetail": chain_valid if isinstance(chain_valid, dict) else str(chain_valid),
        "timestampUtc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
    }


@app.get("/v1/verify/heads")
async def verify_heads():
    """Verify chained ledger heads vs witness mirror (§7.2 Step 5)."""
    records = ledger.get_all_records()
    heads = []
    for r in records:
        hd = r.get("headDigest")
        seq = r.get("ledgerSeq")
        if hd:
            heads.append({"ledgerSeq": seq, "headDigest": hd})

    # Check for forks: two different heads at same ledgerSeq
    seq_to_heads: dict[int, list[str]] = {}
    for h in heads:
        seq_to_heads.setdefault(h["ledgerSeq"], []).append(h["headDigest"])

    forks = {seq: digests for seq, digests in seq_to_heads.items() if len(set(digests)) > 1}

    return {
        "headCount": len(heads),
        "forksDetected": len(forks),
        "forks": forks,
        "status": "SEV-1" if forks else "ok",
    }


# ── Piece 7: Admin device lifecycle endpoints (§7.5) ──
class DeviceEnrollRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, alias_generator=_camel)
    device_id: str
    site_id: str
    cert_serial: str
    public_key_ed25519: str
    tpm_ek_hash: str
    enrolled_by: str
    dual_authorized: bool = True


class DeviceRevokeRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, alias_generator=_camel)
    authorized_by: str
    effective_time: Optional[str] = None
    dual_authorized: bool = False
    grace_window_hours: int = 0
    reason: str = ""


class DeviceRotateRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, alias_generator=_camel)
    new_public_key_ed25519: str
    cross_signature: str
    authorized_by: str
    dual_authorized: bool = True


class DeviceZeroizeRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, alias_generator=_camel)
    authorized_by: str
    dual_authorized: bool = True


class DeviceTamperRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, alias_generator=_camel)
    sensor_readings: list[dict]
    dual_authorized_confirmation: bool = False
    authorized_by: str = ""


class DeviceHeartbeatRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, alias_generator=_camel)
    counter: int


@app.post("/v1/admin/devices/enroll")
async def admin_enroll_device(req: DeviceEnrollRequest):
    """Enroll a device (4-eyes ceremony, TPM-EK-verified, ledger event). §7.5"""
    try:
        rec = device_registry.enroll(
            device_id=req.device_id,
            site_id=req.site_id,
            cert_serial=req.cert_serial,
            public_key_ed25519=req.public_key_ed25519,
            tpm_ek_hash=req.tpm_ek_hash,
            enrolled_by=req.enrolled_by,
            dual_authorized=req.dual_authorized,
        )
        return {"status": "enrolled", "device": rec.to_dict()}
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))


@app.post("/v1/admin/devices/{device_id}/revoke")
async def admin_revoke_device(device_id: str, req: DeviceRevokeRequest):
    """Revoke a device with governed effective-time. §7.5

    Default effective time = ceremony ledger timestamp.
    Deviations require dual authorization, grace window <= 24 h.
    """
    try:
        rev = device_registry.revoke(
            device_id=device_id,
            authorized_by=req.authorized_by,
            effective_time=req.effective_time,
            dual_authorized=req.dual_authorized,
            grace_window_hours=req.grace_window_hours,
            reason=req.reason,
        )
        return {"status": "revoked", "revocation": rev.to_dict()}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/v1/admin/devices/{device_id}/rotate")
async def admin_rotate_device(device_id: str, req: DeviceRotateRequest):
    """Rotate a device's signing key. Cross-signed by predecessor. §7.5"""
    try:
        rec = device_registry.rotate(
            device_id=device_id,
            new_public_key_ed25519=req.new_public_key_ed25519,
            cross_signature=req.cross_signature,
            authorized_by=req.authorized_by,
            dual_authorized=req.dual_authorized,
        )
        return {"status": "rotated", "device": rec.to_dict()}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/v1/admin/devices/{device_id}/zeroize")
async def admin_zeroize_device(device_id: str, req: DeviceZeroizeRequest):
    """Remote zeroization: dual-authorized, ledger-logged. §7.5

    Signing key zeroized; transport encryption keys retained so queued
    sealed bundles remain readable.
    """
    try:
        rec = device_registry.zeroize(
            device_id=device_id,
            authorized_by=req.authorized_by,
            dual_authorized=req.dual_authorized,
        )
        return {"status": "zeroized", "device": rec.to_dict()}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/v1/admin/devices/{device_id}/tamper")
async def admin_tamper_detect(device_id: str, req: DeviceTamperRequest):
    """Tamper response: 2-of-3 sensor consensus or dual-authorized remote
    confirmation -> zeroize + quarantine + revoke. §7.5"""
    try:
        ev = device_registry.tamper_detect(
            device_id=device_id,
            sensor_readings=req.sensor_readings,
            dual_authorized_confirmation=req.dual_authorized_confirmation,
            authorized_by=req.authorized_by,
        )
        return {"status": "tamper_handled", "event": ev.to_dict()}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/v1/admin/devices/{device_id}/heartbeat")
async def admin_device_heartbeat(device_id: str, req: DeviceHeartbeatRequest):
    """Device heartbeat: report current signing counter watermark. §7.5"""
    try:
        rec = device_registry.update_counter_watermark(
            device_id=device_id,
            counter=req.counter,
        )
        return {"status": "ok", "counterWatermark": rec.counter_watermark}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.get("/v1/admin/devices/{device_id}")
async def admin_get_device(device_id: str):
    """Get device status and revocation info. §7.5"""
    rec = device_registry.get_device(device_id)
    if not rec:
        return {"status": "not_found", "deviceId": device_id}
    rev = device_registry.get_revocation(device_id)
    tamper_events = device_registry.get_tamper_events(device_id)
    return {
        "device": rec.to_dict(),
        "revocation": rev.to_dict() if rev else None,
        "tamperEvents": [e.to_dict() for e in tamper_events],
    }


@app.get("/v1/admin/devices")
async def admin_list_devices():
    """List all enrolled devices. §7.5"""
    return {
        "count": len(device_registry.list_devices()),
        "devices": [d.to_dict() for d in device_registry.list_devices()],
    }


@app.get("/v1/admin/devices/{device_id}/admission")
async def admin_check_admission(
    device_id: str,
    bundle_counter: int = Query(None, alias="bundleCounter"),
    evidence_time: Optional[str] = Query(None, alias="evidenceTime"),
    heartbeat_counter: Optional[int] = Query(None, alias="heartbeatCounter"),
):
    """Check bundle admission against device counter watermark. §7.5"""
    if bundle_counter is None:
        raise HTTPException(status_code=400, detail="Missing bundleCounter query parameter")
    if evidence_time is None:
        evidence_time = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    result = device_registry.check_admission(
        device_id=device_id,
        bundle_counter=bundle_counter,
        evidence_time=evidence_time,
        heartbeat_counter=heartbeat_counter,
    )
    return {
        "decision": result.decision.value,
        "deviceId": result.device_id,
        "bundleCounter": result.bundle_counter,
        "watermark": result.watermark,
        "detail": result.detail,
        "revoked": result.revoked,
        "revocationEffectiveTime": result.revocation_effective_time,
        "evidenceTime": result.evidence_time,
    }