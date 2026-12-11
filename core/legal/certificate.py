"""BSA 2023 §63 two-part Schedule certificate generator — court-admissible.

Generates the corrected two-part Schedule-form certificate (§63(4)) per
SYSTEM_PLAN.md Appendix F:

  Part A — person in charge (site/platform/vendor-device custodian): record
  identification, manner of production, device particulars, hash values.
  Part B — expert (examiner of electronic evidence): attests the four
  §63(2)(a)–(d) conditions verbatim + §63(3) combination statement.

Statutory map:
  conditions   → §63(2)(a)–(d)
  combination  → §63(3)
  certificate  → §63(4) in prescribed Schedule two-part form

A single-officer certificate is non-compliant (Pooranmal 2026); Part A +
Part B must be distinct signers with eSign ×2. The certificate is generated
per case at export; it is NOT post-hoc-annotated onto a sealed manifest
(hash-scope rule, §7.1) — it lives in the court export wrapper.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _sha256_hex(payload: Any) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


class BSA63Certificate:
    """Immutable BSA §63 two-part Schedule certificate."""

    def __init__(
        self,
        certificate_id: str,
        bundle_id: str,
        case_id: str,
        violation_timestamp: str,
        device_list: list[dict[str, str]],
        part_a: dict[str, Any],
        part_b: dict[str, Any],
        esign_a: dict[str, str],
        esign_b: dict[str, str],
        pack_version: str,
    ) -> None:
        self.certificate_id = certificate_id
        self.bundle_id = bundle_id
        self.case_id = case_id
        self.violation_timestamp = violation_timestamp
        self.device_list = device_list
        self.part_a = part_a
        self.part_b = part_b
        self.esign_a = esign_a
        self.esign_b = esign_b
        self.pack_version = pack_version
        self.generated_at = _utc_now()
        self.signature = self._compute_signature()

    def _compute_signature(self) -> str:
        """Content signature over the canonical certificate body (excludes self)."""
        body = {
            "certificateId": self.certificate_id,
            "bundleId": self.bundle_id,
            "caseId": self.case_id,
            "violationTimestamp": self.violation_timestamp,
            "deviceList": self.device_list,
            "partA": self.part_a,
            "partB": self.part_b,
            "eSignA": self.esign_a,
            "eSignB": self.esign_b,
            "packVersion": self.pack_version,
            "generatedAt": self.generated_at,
        }
        return "sha256:" + _sha256_hex(body)

    def to_dict(self) -> dict[str, Any]:
        return {
            "certificateId": self.certificate_id,
            "bundleId": self.bundle_id,
            "caseId": self.case_id,
            "violationTimestamp": self.violation_timestamp,
            "statutoryBasis": "BSA 2023 §63(4) + Schedule",
            "clauseMap": {
                "conditions": "§63(2)(a)–(d)",
                "combination": "§63(3)",
                "certificate": "§63(4) Schedule two-part form",
            },
            "deviceList": self.device_list,
            "partA_personInCharge": self.part_a,
            "partB_expert": self.part_b,
            "caseContext": {
                "caseId": self.case_id,
                "violationTimestamp": self.violation_timestamp,
            },
            "eSign": [self.esign_a, self.esign_b],
            "packVersion": self.pack_version,
            "signature": self.signature,
            "generatedAt": self.generated_at,
        }


class BSA63CertificateGenerator:
    """Builds BSA §63 certificates from a sealed bundle + case context."""

    # Verbatim §63(2)(a)–(d) condition attestations (Part B).
    CONDITIONS_ATTESTED: dict[str, str] = {
        "a": "The computer or electronic device was regularly used by a person having lawful control over the device.",
        "b": "Information of the kind contained in the electronic record was regularly fed into the device in the ordinary course of the activities of the person having lawful control over the device.",
        "c": "The device was operating properly or, if in any respect not operating properly, the respect in which it was not operating properly was not such as to affect the accuracy of the electronic record or the integrity of its content.",
        "d": "The information contained in the electronic record reproduces or is derived from information fed into the device in the ordinary course of those activities.",
    }

    COMBINATION_STATEMENT = (
        "§63(3): The devices listed in this certificate acted together over the relevant "
        "period; the successive/networked computers and devices are deemed to be a single "
        "device for this occasion and period, and this certificate is issued on that combined basis."
    )

    # Default pack version — the deployed jurisdiction pack applied to this case.
    DEFAULT_PACK_VERSION = "india-v1.0"

    def __init__(self, pack_version: str | None = None) -> None:
        self.pack_version = pack_version or self.DEFAULT_PACK_VERSION

    def generate(
        self,
        *,
        bundle_id: str,
        case_id: str,
        violation_timestamp: str,
        device_list: list[dict[str, str]],
        part_a: dict[str, Any],
        part_b: dict[str, Any],
        esign_a: dict[str, str],
        esign_b: dict[str, str],
    ) -> BSA63Certificate:
        """Validate inputs and assemble the certificate.

        Validation rules (normative):
        - Part A signer (person in charge) and Part B signer (expert) must be
          distinct persons — a single-officer certificate is non-compliant.
        - Part B must attest all four §63(2)(a)–(d) conditions verbatim.
        - Part B must include the §63(3) combination statement.
        - eSign ×2 (CA-licensed, certId, timestamp) — one per part.
        """
        # Distinct signers
        signer_a = (part_a.get("declarant") or {}).get("name", "")
        signer_b = (part_b.get("expert") or {}).get("name", "")
        if not signer_a or not signer_b:
            raise ValueError("Part A declarant and Part B expert names are required")
        if signer_a.strip().lower() == signer_b.strip().lower():
            raise ValueError("Part A and Part B signers must be distinct persons (single-officer certificate is non-compliant)")

        # Part B conditions attested — must cover all four conditions verbatim.
        conditions_attested = part_b.get("conditionsAttested", {})
        for key, verbatim in self.CONDITIONS_ATTESTED.items():
            if conditions_attested.get(key) != verbatim:
                raise ValueError(
                    f"Part B condition §63(2)({key}) must be attested verbatim "
                    f"(got {conditions_attested.get(key)!r})"
                )

        # Part B combination statement.
        if part_b.get("combinationStatement") != self.COMBINATION_STATEMENT:
            raise ValueError("Part B combinationStatement must match §63(3) verbatim")

        # eSign ×2 with CA-licensed + certId + timestamp.
        for label, esign in (("Part A", esign_a), ("Part B", esign_b)):
            if not esign.get("caLicensed") or not esign.get("certId") or not esign.get("timestamp"):
                raise ValueError(f"{label} eSign must include caLicensed, certId, and timestamp")

        certificate_id = "bsa63-" + uuid.uuid4().hex[:16]

        return BSA63Certificate(
            certificate_id=certificate_id,
            bundle_id=bundle_id,
            case_id=case_id,
            violation_timestamp=violation_timestamp,
            device_list=device_list,
            part_a=part_a,
            part_b=part_b,
            esign_a=esign_a,
            esign_b=esign_b,
            pack_version=self.pack_version,
        )

    def default_device_list(
        self,
        devices: list[dict[str, str]] | None = None,
    ) -> list[dict[str, str]]:
        """Return a default (simulation) device list when none supplied."""
        if devices:
            return devices
        return [
            {
                "deviceId": "radar-01",
                "class": "radar",
                "hashAlgorithm": "SHA-256",
                "secureHashValue": _sha256_hex({"deviceId": "radar-01", "class": "radar"}),
            },
            {
                "deviceId": "plate-cam-01",
                "class": "plate-cam",
                "hashAlgorithm": "SHA-256",
                "secureHashValue": _sha256_hex({"deviceId": "plate-cam-01", "class": "plate-cam"}),
            },
            {
                "deviceId": "driver-cam-01",
                "class": "driver-cam",
                "hashAlgorithm": "SHA-256",
                "secureHashValue": _sha256_hex({"deviceId": "driver-cam-01", "class": "driver-cam"}),
            },
            {
                "deviceId": "edge-01",
                "class": "edge",
                "hashAlgorithm": "SHA-256",
                "secureHashValue": _sha256_hex({"deviceId": "edge-01", "class": "edge"}),
            },
            {
                "deviceId": "core-01",
                "class": "core",
                "hashAlgorithm": "SHA-256",
                "secureHashValue": _sha256_hex({"deviceId": "core-01", "class": "core"}),
            },
        ]

    def default_part_a(
        self,
        *,
        declarant_name: str,
        designation: str,
        office: str,
        signer_role: str,
        record_identification: str,
        manner_of_production: str,
        device_particulars: str,
        merkle_root: str,
        manifest_hash: str,
        artifact_hashes: list[str] | None = None,
    ) -> dict[str, Any]:
        """Build Part A (person in charge) payload for a court export."""
        return {
            "declarant": {
                "name": declarant_name,
                "designation": designation,
                "office": office,
                "signerRole": signer_role,  # site | platform | vendor-device
            },
            "recordIdentification": record_identification,
            "mannerOfProduction": manner_of_production,
            "deviceParticulars": device_particulars,
            "hashValues": {
                "merkleRoot": merkle_root,
                "manifestHash": manifest_hash,
                "artifactHashes": artifact_hashes or [],
            },
        }

    def default_part_b(
        self,
        *,
        expert_name: str,
        qualifications: str,
    ) -> dict[str, Any]:
        """Build Part B (expert) payload — conditions attested verbatim + combination statement."""
        return {
            "expert": {
                "name": expert_name,
                "qualifications": qualifications,
            },
            "conditionsAttested": dict(self.CONDITIONS_ATTESTED),
            "combinationStatement": self.COMBINATION_STATEMENT,
        }

    def default_esign(
        self,
        *,
        signer_name: str,
        ca_licensed: str,
        cert_id: str,
        timestamp: str | None = None,
    ) -> dict[str, str]:
        """Build a CA-licensed eSign block."""
        return {
            "signerName": signer_name,
            "caLicensed": ca_licensed,
            "certId": cert_id,
            "timestamp": timestamp or _utc_now(),
        }
