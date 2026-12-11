"""Legal Compliance API — SpeedGuard §9 (SYSTEM_PLAN.md Section 10).

Endpoints:
- POST /v1/legal/certificate/bsa63 — generate BSA 2023 §63 two-part Schedule certificate
- GET  /v1/legal/certificate/{certificate_id} — retrieve a generated certificate
- GET  /v1/legal/retention/policy/{case_id} — retention policy for a case

Simulation-first: certificates are stored locally in memory; production:
signed by CA-licensed eSign, archived in the trust archive (§7.4 LTV).
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, ConfigDict
from typing import Optional, List, Dict, Any
from datetime import datetime, timezone
import uuid

from .certificate import (
    BSA63CertificateGenerator,
    BSA63Certificate,
)

router = APIRouter(prefix="/v1/legal", tags=["legal"])

# ── Shared instances ──
generator: Optional[BSA63CertificateGenerator] = None


def set_generator(gen: BSA63CertificateGenerator) -> None:
    global generator
    generator = gen


# ── In-memory certificate store (production: trust archive) ──
_certificates: Dict[str, dict] = {}


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


# ── Request / response models (camelCase per project convention) ──


class DeviceEntry(BaseModel):
    deviceId: str
    class_: str = Field(alias="class")
    hashAlgorithm: str = "SHA-256"
    secureHashValue: Optional[str] = None

    model_config = ConfigDict(populate_by_name=True, alias_generator=None)


class Declarant(BaseModel):
    name: str
    designation: str
    office: str
    signerRole: str  # site | platform | vendor-device


class PartARequest(BaseModel):
    declarant: Declarant
    recordIdentification: str
    mannerOfProduction: str
    deviceParticulars: str
    merkleRoot: str
    manifestHash: str
    artifactHashes: List[str] = []


class Expert(BaseModel):
    name: str
    qualifications: str


class PartBRequest(BaseModel):
    expert: Expert
    # conditionsAttested and combinationStatement are enforced verbatim by
    # the generator; the request may omit them to use defaults.


class EsignRequest(BaseModel):
    signerName: str
    caLicensed: str
    certId: str
    timestamp: Optional[str] = None


class GenerateCertificateRequest(BaseModel):
    bundleId: str
    caseId: str
    violationTimestamp: str
    deviceList: Optional[List[DeviceEntry]] = None
    partA: PartARequest
    partB: Optional[PartBRequest] = None
    esignA: EsignRequest
    esignB: EsignRequest
    packVersion: Optional[str] = None

    model_config = ConfigDict(populate_by_name=True)


class CertificateResponse(BaseModel):
    certificateId: str
    bundleId: str
    caseId: str
    violationTimestamp: str
    statutoryBasis: str
    clauseMap: Dict[str, str]
    deviceList: List[Dict[str, Any]]
    partA_personInCharge: Dict[str, Any]
    partB_expert: Dict[str, Any]
    caseContext: Dict[str, str]
    eSign: List[Dict[str, str]]
    packVersion: str
    signature: str
    generatedAt: str

    model_config = ConfigDict(populate_by_name=True)


# ── Endpoints ──


@router.post("/certificate/bsa63", response_model=CertificateResponse)
def generate_bsa63_certificate(req: GenerateCertificateRequest):
    """Generate a BSA 2023 §63 two-part Schedule certificate for a court export.

    Part A (person in charge) and Part B (expert) must be distinct signers;
    Part B attests the four §63(2)(a)–(d) conditions verbatim plus the
    §63(3) combination statement. eSign ×2 (CA-licensed).
    """
    if generator is None:
        raise HTTPException(status_code=500, detail="BSA63 generator not initialized")

    device_list = None
    if req.deviceList is not None:
        device_list = [
            {
                "deviceId": d.deviceId,
                "class": d.class_,
                "hashAlgorithm": d.hashAlgorithm,
                "secureHashValue": d.secureHashValue
                or BSA63CertificateGenerator().default_device_list()[0]["secureHashValue"],
            }
            for d in req.deviceList
        ]

    part_a = generator.default_part_a(
        declarant_name=req.partA.declarant.name,
        designation=req.partA.declarant.designation,
        office=req.partA.declarant.office,
        signer_role=req.partA.declarant.signerRole,
        record_identification=req.partA.recordIdentification,
        manner_of_production=req.partA.mannerOfProduction,
        device_particulars=req.partA.deviceParticulars,
        merkle_root=req.partA.merkleRoot,
        manifest_hash=req.partA.manifestHash,
        artifact_hashes=req.partA.artifactHashes or [],
    )

    part_b = None
    if req.partB is not None:
        part_b = generator.default_part_b(
            expert_name=req.partB.expert.name,
            qualifications=req.partB.expert.qualifications,
        )

    esign_a = generator.default_esign(
        signer_name=req.esignA.signerName,
        ca_licensed=req.esignA.caLicensed,
        cert_id=req.esignA.certId,
        timestamp=req.esignA.timestamp,
    )
    esign_b = generator.default_esign(
        signer_name=req.esignB.signerName,
        ca_licensed=req.esignB.caLicensed,
        cert_id=req.esignB.certId,
        timestamp=req.esignB.timestamp,
    )

    try:
        cert = generator.generate(
            bundle_id=req.bundleId,
            case_id=req.caseId,
            violation_timestamp=req.violationTimestamp,
            device_list=device_list or generator.default_device_list(),
            part_a=part_a,
            part_b=part_b or generator.default_part_b(
                expert_name="Expert Default",
                qualifications="Examiner of Electronic Evidence (default)",
            ),
            esign_a=esign_a,
            esign_b=esign_b,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    _certificates[cert.certificate_id] = cert.to_dict()
    return cert.to_dict()


@router.get("/certificate/{certificate_id}", response_model=CertificateResponse)
def get_certificate(certificate_id: str):
    cert = _certificates.get(certificate_id)
    if cert is None:
        raise HTTPException(status_code=404, detail="Certificate not found")
    return cert


@router.get("/retention/policy/{case_id}")
def retention_policy(case_id: str):
    """Return the retention policy for a case (§10.4).

    Default pack: case duration + 1 year post-closure (6-month limitation
    buffer per BNSS §514(1)(a) analogue); contested: final disposition +
    1 year; worst-case envelope 3 years; no-case bundles: 90 days then
    DEK-destruction.
    """
    return {
        "caseId": case_id,
        "defaultBasis": "case duration + 1 year post-closure",
        "limitationBasis": "BNSS §514(1)(a) analogue (fine-only: 6 months)",
        "contestedBasis": "final disposition + 1 year",
        "worstCaseEnvelopeYears": 3,
        "noCaseBundleRetentionDays": 90,
        "erasureMethod": "quorum-safe per-case DEK destruction (§10.4)",
        "ledgerPseudonymization": True,
    }
