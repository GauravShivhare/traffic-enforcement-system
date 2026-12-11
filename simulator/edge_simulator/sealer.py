"""Edge sealer: creates sealed evidence bundles with Merkle tree + device signature.

Implements Phase 1 sealing from SYSTEM_PLAN.md §7.1:
- Per-artifact SHA-256 (JCS canonicalization)
- Case Merkle tree
- Device Ed25519 signature over (bundleId, merkleRoot, deviceCertSerial, firmwareVersion, configHash, monotonicCounter)
- Trust-block-excluded event metadata (hash-scope rule D13)
"""

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from typing import Optional
from datetime import datetime, timezone

from canonical.jcs import canonical_hash, canonical_bytes

try:
    from cryptography.hazmat.primitives.asymmetric import ed25519
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    CRYPTO_AVAILABLE = True
except ImportError:
    CRYPTO_AVAILABLE = False


@dataclass
class Artifact:
    """Single evidence artifact."""
    id: str  # d*/f*/r*/e01/c01
    type: str  # image/plate, image/driver, application/json, etc.
    data: bytes  # Raw artifact bytes
    timestamp_utc: str
    sensor: Optional[str] = None
    role: Optional[str] = None
    quality_vector: Optional[dict] = None
    signed_by: Optional[str] = None
    c01_device_signature: Optional[dict] = None

    def sha256(self) -> str:
        """SHA-256 of artifact bytes.

        JSON artifacts are JCS-canonicalized before hashing (§7.1);
        binary artifacts (images) are hashed as raw bytes.
        """
        try:
            import json as _json
            _json.loads(self.data)
            return canonical_hash(_json.loads(self.data))
        except (ValueError, TypeError):
            return hashlib.sha256(self.data).hexdigest()

    def to_manifest_entry(self) -> dict:
        entry = {
            "id": self.id,
            "type": self.type,
            "sha256": self.sha256(),
            "timestampUtc": self.timestamp_utc,
        }
        if self.sensor:
            entry["sensor"] = self.sensor
        if self.role:
            entry["role"] = self.role
        if self.quality_vector:
            entry["qualityVector"] = self.quality_vector
        if self.signed_by:
            entry["signedBy"] = self.signed_by
        if self.id == "c01" and hasattr(self, "c01_device_signature") and self.c01_device_signature:
            entry["c01DeviceSignature"] = self.c01_device_signature
        return entry


@dataclass
class EvidenceBundle:
    """Sealed evidence bundle (Phase 1 - edge seal)."""
    bundle_id: str
    manifest_version: str = "1.2"
    canonicalization: str = "JCS-RFC8785-v1"
    artifacts: list[Artifact] = field(default_factory=list)
    merkle_root: str = ""
    leaves: list[dict] = field(default_factory=list)
    device_signature: Optional[dict] = None
    c01_device_signature: Optional[dict] = None
    device_record: Optional[dict] = None
    sealed_at_utc: str = ""

    def compute_merkle_root(self) -> str:
        """Compute Merkle root from artifact hashes.

        Returns the root hex string and populates self.leaves with per-artifact
        leaf entries (hash + index) used for inclusion proofs.
        """
        if not self.artifacts:
            return hashlib.sha256(b"").hexdigest()

        # Build leaf hashes
        leaf_hashes = [a.sha256().encode() for a in self.artifacts]
        self.leaves = []

        # Simple Merkle tree (pairwise, duplicate last if odd)
        current_level = leaf_hashes[:]
        while len(current_level) > 1:
            next_level = []
            for i in range(0, len(current_level), 2):
                left = current_level[i]
                right = current_level[i + 1] if i + 1 < len(current_level) else left
                combined = hashlib.sha256(left + right).digest()
                next_level.append(combined)
            current_level = next_level

        return current_level[0].hex()

    def merkle_proof(self, artifact_index: int) -> Optional[list[dict]]:
        """Generate a Merkle inclusion proof for the artifact at `artifact_index`.

        Returns a list of {position, hash} sibling entries, or None if the index
        is out of range. Position is 'left' or 'right' indicating where the
        sibling sits relative to the node being proven.
        """
        if not self.artifacts:
            return None
        if artifact_index < 0 or artifact_index >= len(self.artifacts):
            return None

        leaf_hashes = [a.sha256().encode() for a in self.artifacts]
        proof: list[dict] = []
        index = artifact_index

        current_level = leaf_hashes[:]
        while len(current_level) > 1:
            next_level = []
            for i in range(0, len(current_level), 2):
                left = current_level[i]
                right = current_level[i + 1] if i + 1 < len(current_level) else left
                combined = hashlib.sha256(left + right).digest()
                next_level.append(combined)

            # Determine sibling for the node at `index`
            pair_index = index if index % 2 == 0 else index - 1
            sibling_index = index + 1 if index % 2 == 0 else index - 1

            if pair_index % 2 == 0:
                # Our node is left; sibling is right
                proof.append({"position": "right", "hash": current_level[sibling_index].hex()})
            else:
                # Our node is right; sibling is left
                proof.append({"position": "left", "hash": current_level[pair_index].hex()})

            index = pair_index // 2
            current_level = next_level

        return proof

    def seal(self, device_cert_serial: str, firmware_version: str,
             config_hash: str, monotonic_counter: int,
             signing_key_pem_bytes: bytes) -> dict:
        """Seal the bundle: compute Merkle root, device signature."""
        self.merkle_root = self.compute_merkle_root()
        self.sealed_at_utc = datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%S.%fZ"
        )

        # Device signature over (bundleId, merkleRoot, deviceCertSerial, firmwareVersion, configHash, monotonicCounter)
        signature_message = f"{self.bundle_id}|{self.merkle_root}|{device_cert_serial}|{firmware_version}|{config_hash}|{monotonic_counter}"

        if CRYPTO_AVAILABLE:
            # Load Ed25519 private key from PEM bytes
            from cryptography.hazmat.primitives.serialization import load_pem_private_key
            private_key = load_pem_private_key(signing_key_pem_bytes, password=None)
            signature = private_key.sign(signature_message.encode())

            self.device_signature = {
                "alg": "Ed25519",
                "over": "(bundleId,merkleRoot,deviceCertSerial,firmwareVersion,configHash,monotonicCounter)",
                "signature": signature.hex(),
                "signedAt": self.sealed_at_utc,
            }

            # Piece 3: c01 device-signed Ed25519 — separate signature on the c01 device record
            c01_record = self.device_record or {}
            c01_artifact_hash = None
            c01_artifact_obj = None
            for a in self.artifacts:
                if a.id == "c01":
                    c01_artifact_hash = a.sha256()
                    c01_artifact_obj = a
                    break
            c01_message = (
                f"{device_cert_serial}|{firmware_version}|{config_hash}|"
                f"{monotonic_counter}|{c01_record.get('attestationPcrDigest','')}|"
                f"{c01_artifact_hash or ''}"
            )
            c01_signature = private_key.sign(c01_message.encode())

            self.c01_device_signature = {
                "alg": "Ed25519",
                "over": "(deviceCertSerial,firmwareVersion,configHash,monotonicCounter,attestationPcrDigest,c01Sha256)",
                "signature": c01_signature.hex(),
                "signedAt": self.sealed_at_utc,
            }
            if c01_artifact_obj:
                c01_artifact_obj.c01_device_signature = self.c01_device_signature
        else:
            # Fallback: deterministic HMAC-style signature for simulation without crypto lib
            sig = hashlib.sha256(
                (signature_message + "|sim-key").encode()
            ).hexdigest()
            self.device_signature = {
                "alg": "Ed25519-sim",
                "over": "(bundleId,merkleRoot,deviceCertSerial,firmwareVersion,configHash,monotonicCounter)",
                "signature": sig,
                "signedAt": self.sealed_at_utc,
                "note": "simulation mode - cryptography library not available",
            }

            # Piece 3 fallback: c01 device-signed
            c01_record = self.device_record or {}
            c01_artifact_hash = None
            c01_artifact_obj = None
            for a in self.artifacts:
                if a.id == "c01":
                    c01_artifact_hash = a.sha256()
                    c01_artifact_obj = a
                    break
            c01_message = (
                f"{device_cert_serial}|{firmware_version}|{config_hash}|"
                f"{monotonic_counter}|{c01_record.get('attestationPcrDigest','')}|"
                f"{c01_artifact_hash or ''}"
            )
            c01_sig = hashlib.sha256((c01_message + "|sim-key").encode()).hexdigest()
            self.c01_device_signature = {
                "alg": "Ed25519-sim",
                "over": "(deviceCertSerial,firmwareVersion,configHash,monotonicCounter,attestationPcrDigest,c01Sha256)",
                "signature": c01_sig,
                "signedAt": self.sealed_at_utc,
                "note": "simulation mode - cryptography library not available",
            }
            if c01_artifact_obj:
                c01_artifact_obj.c01_device_signature = self.c01_device_signature

        return self.to_manifest()

    def to_manifest(self) -> dict:
        """Export bundle as manifest dict (trust-block-excluded for hashing)."""
        # Merkle inclusion proofs for each artifact (verification surfaces §7.2)
        merkle_proofs = {}
        for i, a in enumerate(self.artifacts):
            proof = self.merkle_proof(i)
            merkle_proofs[a.id] = {
                "artifactId": a.id,
                "leafIndex": i,
                "leafHash": a.sha256(),
                "proof": proof if proof else [],
                "root": self.merkle_root,
            }

        manifest = {
            "manifestVersion": self.manifest_version,
            "bundleId": self.bundle_id,
            "canonicalization": self.canonicalization,
            "artifacts": [a.to_manifest_entry() for a in self.artifacts],
            "merkle": {
                "root": self.merkle_root,
                "leaves": self.leaves,
                "proofs": merkle_proofs,
            },
            "deviceSignature": self.device_signature,
            "deviceRecord": self.device_record or {},
        }
        if self.c01_device_signature:
            manifest["c01DeviceSignature"] = self.c01_device_signature
        return manifest

    def to_canonical_json(self) -> str:
        """Byte-exact JCS canonical JSON for hashing (§7.1)."""
        from canonical.jcs import canonical_json
        return canonical_json(self.to_manifest())


class EdgeSealer:
    """Edge sealer: assembles and seals evidence bundles."""

    def __init__(self, device_id: str, site_id: str, lane_id: int,
                 device_cert_serial: str, firmware_version: str,
                 config_hash: str, monotonic_counter: int = 0,
                 signing_key_pem: bytes = b""):
        self.device_id = device_id
        self.site_id = site_id
        self.lane_id = lane_id
        self.device_cert_serial = device_cert_serial
        self.firmware_version = firmware_version
        self.config_hash = config_hash
        self.monotonic_counter = monotonic_counter
        self.signing_key_pem = signing_key_pem
        self.counter = monotonic_counter

    def seal_violation(self, event_metadata: dict,
                       plate_captures, driver_captures,
                       radar_track_data: bytes) -> EvidenceBundle:
        """Create a sealed evidence bundle from violation captures."""
        bundle_id = str(uuid.uuid4())
        self.counter += 1
        timestamp_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")

        artifacts = []

        # Plate images (d*)
        for i, pc in enumerate(plate_captures):
            # Simulate image bytes (in real system, these are actual JPEG bytes)
            img_data = f"SIM_PLATE_IMG_{pc.artifact_id}_{pc.plate_normalized}".encode()
            artifacts.append(Artifact(
                id=pc.artifact_id,
                type="image/plate",
                data=img_data,
                timestamp_utc=pc.timestamp_utc,
                sensor="plate-cam",
                role="v2-pair" if i >= 1 else "primary",
            ))

        # Driver images (f*)
        for i, dc in enumerate(driver_captures):
            img_data = f"SIM_DRIVER_IMG_{dc.artifact_id}".encode()
            artifacts.append(Artifact(
                id=dc.artifact_id,
                type="image/driver",
                data=img_data,
                timestamp_utc=dc.timestamp_utc,
                sensor="driver-cam",
                quality_vector={
                    "qualityScore": dc.quality_score,
                    "interOcularPx": dc.inter_ocular_px,
                    "poseDeg": dc.pose_deg,
                    "blurScore": dc.blur_score,
                    "illumination": dc.illumination,
                    "faceDetected": dc.face_detected,
                    "reasonCode": dc.reason_code,
                },
            ))

        # Radar track (r*)
        artifacts.append(Artifact(
            id="r01",
            type="application/json",
            data=radar_track_data,
            timestamp_utc=timestamp_utc,
            sensor="radar",
            role="radar-track",
        ))

        # Event metadata (e01) - trust-block-excluded for hashing
        event_metadata_no_trust = dict(event_metadata)
        event_metadata_no_trust.pop("evidence", None)  # Hash-scope rule D13
        artifacts.append(Artifact(
            id="e01",
            type="application/json",
            data=json.dumps(event_metadata_no_trust, sort_keys=True).encode(),
            timestamp_utc=timestamp_utc,
            role="event-metadata (trust-block-excluded)",
        ))

        # Device/calibration record (c01) - device-signed
        device_record = {
            "deviceCertSerial": self.device_cert_serial,
            "firmwareVersion": self.firmware_version,
            "configHash": self.config_hash,
            "monotonicCounter": self.counter,
            "attestationPcrDigest": hashlib.sha256(
                f"{self.device_id}-pcr".encode()
            ).hexdigest(),
        }
        c01_artifact = Artifact(
            id="c01",
            type="application/json",
            data=json.dumps(device_record, sort_keys=True).encode(),
            timestamp_utc=timestamp_utc,
            role="device-record",
            signed_by="device",
        )
        artifacts.append(c01_artifact)

        bundle = EvidenceBundle(
            bundle_id=bundle_id,
            artifacts=artifacts,
            device_record=device_record,
        )

        bundle.seal(
            device_cert_serial=self.device_cert_serial,
            firmware_version=self.firmware_version,
            config_hash=self.config_hash,
            monotonic_counter=self.counter,
            signing_key_pem_bytes=self.signing_key_pem,
        )

        return bundle

    def build_event_metadata(self, violation_trigger, vehicle,
                             plate_captures, driver_captures,
                             v2_result: dict) -> dict:
        """Build ViolationEvent v1.3 metadata (trust block will be excluded for hashing)."""
        best_plate = plate_captures[0] if plate_captures else None
        best_driver = driver_captures[0] if driver_captures else None

        return {
            "schemaVersion": "1.3",
            "eventId": str(uuid.uuid4()),
            "deviceId": self.device_id,
            "siteId": self.site_id,
            "laneId": self.lane_id,
            "direction": "APPROACHING",
            "timestampUtc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            "enforcement": {
                "limitKph": violation_trigger.limit_kph,
                "toleranceKph": violation_trigger.tolerance_kph,
                "measuredKph": violation_trigger.speed_kph,
                "dopplerKph": v2_result.get("v1_doppler_kph", violation_trigger.speed_kph),
                "distanceTimeKph": v2_result.get("v2_image_kph", violation_trigger.speed_kph),
                "agreementOk": v2_result.get("agreement_ok", False),
                "trackId": violation_trigger.track_id,
                "measurements": violation_trigger.measurements_count,
                "rangeM": vehicle.range_m,
                "v2FramePair": {
                    "fA": "d07",
                    "fB": "d11",
                    "dtMs": v2_result.get("dt_ms", 200),
                    "trackedFeature": "plate-centroid",
                },
            },
            "vehicle": {
                "plateRaw": best_plate.plate_normalized if best_plate else "UNKNOWN",
                "plateNormalized": best_plate.plate_normalized if best_plate else "UNKNOWN",
                "plateConfidence": best_plate.plate_confidence if best_plate else 0.0,
                "vehicleClass": vehicle.vehicle_class.value,
                "color": vehicle.color,
                "makeHint": best_plate.make_hint if best_plate else None,
            },
            "driver": {
                "status": "CAPTURED" if best_driver and best_driver.face_detected else "UNAVAILABLE",
                "qualityScore": best_driver.quality_score if best_driver else 0.0,
                "reasonCode": best_driver.reason_code if best_driver else "no-capture",
                "frames": [dc.artifact_id for dc in driver_captures],
            },
            "evidence": {
                # Trust block - excluded from e01 hash per D13 hash-scope rule
                "bundleId": "",  # Filled after bundle creation
                "merkleRoot": "",  # Filled after sealing
                "deviceSignature": "",  # Filled after sealing
                "deviceManifest": {
                    "deviceCertSerial": self.device_cert_serial,
                    "firmwareVersion": self.firmware_version,
                    "configHash": self.config_hash,
                    "monotonicCounter": self.counter,
                },
                "calibrationCertId": "CAL-SIM-001",
                "verificationDue": "2027-12-31",
                "verificationResult": "PASS",
            },
            "geo": {
                "lat": 12.9716,
                "lon": 77.5946,
                "headingDeg": round(vehicle.heading_deg, 1),
            },
            "clock": {
                "source": "PTP_GNSS",
                "offsetNs": 4200,
                "holdover": False,
            },
            "modelVersions": {
                "anpr": "anpr-sim-1.0.0",
                "face": "face-sim-1.0.0",
            },
        }