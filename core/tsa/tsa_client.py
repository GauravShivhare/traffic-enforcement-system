"""RFC 3161 Time-Stamp Authority (TSA) client — simulation-first.

Per SYSTEM_PLAN.md §7.1 Phase 2 and §7.4:
- Core fetches two accredited-RFC 3161 TSA tokens over merkleRoot (TSA-1 and TSA-2 — both mandated; both-or-queue)
- Offline profile: Phase-1 seal at edge; on reconnect Ingest API completes Phase 2 (TSA ×2 + HSM countersign)
- Both-or-queue: if either accredited TSA is unreachable, the case queues with `tsa.deferred`
- Late token arrival never mutates an appended record — appended as linked typed `ingest-record.supplement`

In simulation mode (no accredited TSA available yet), tokens are simulated with
SHA-256 + Ed25519 signing, structurally matching RFC 3161 TimeStampToken fields.
"""

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from canonical.jcs import canonical_hash

TSA_POLICY_OID = "1.3.6.1.4.1.speedguard.tsa.v1"
TSA_VERSION = 1


@dataclass
class TsaToken:
    """Simulated RFC 3161 TimeStampToken."""

    version: int = TSA_VERSION
    policy: str = TSA_POLICY_OID
    serial_number: str = field(default_factory=lambda: str(uuid.uuid4()))
    signing_time: str = ""
    message_imprint_hash_alg: str = "SHA-256"
    message_imprint_hashed_message: str = ""
    tsa_name: str = ""
    tsa_signature: str = ""
    tsa_signature_alg: str = "Ed25519"

    def to_dict(self) -> dict:
        return {
            "version": self.version,
            "policy": self.policy,
            "serialNumber": self.serial_number,
            "signingTime": self.signing_time,
            "messageImprint": {
                "hashAlgorithm": self.message_imprint_hash_alg,
                "hashedMessage": self.message_imprint_hashed_message,
            },
            "tsaName": self.tsa_name,
            "tsaSignature": self.tsa_signature,
            "tsaSignatureAlg": self.tsa_signature_alg,
        }

    def to_canonical_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))


class TsaClient:
    """TSA client: fetches time-stamp tokens over a message imprint.

    Supports simulated mode (default, no network) and a pluggable real-TSA
    backend for production. Both-or-queue semantics handled by the caller.
    """

    def __init__(
        self,
        tsa_1_url: Optional[str] = None,
        tsa_2_url: Optional[str] = None,
        simulated: bool = True,
        signing_key_pem: bytes = b"",
    ):
        self.tsa_1_url = tsa_1_url
        self.tsa_2_url = tsa_2_url
        self.simulated = simulated
        self.signing_key_pem = signing_key_pem

    def fetch_token(
        self, tsa_name: str, imprint_hash: str, imprint_hex: str
    ) -> Optional[TsaToken]:
        """Fetch a single TSA token over the message imprint.

        Returns None if the TSA is unreachable (caller applies both-or-queue).
        """
        if self.simulated:
            return self._simulate_token(tsa_name, imprint_hash, imprint_hex)
        # Production path: HTTP POST to accredited TSA (RFC 3161 over CMS)
        # Not implemented yet — hardware/TSA accreditation pending (§7.4)
        return None

    def fetch_both(
        self, imprint_hash: str, imprint_hex: str
    ) -> tuple[Optional[TsaToken], Optional[TsaToken]]:
        """Fetch tokens from both accredited TSAs.

        Returns (token1, token2). Either may be None if unreachable.
        Caller decides both-or-queue.
        """
        t1 = self.fetch_token("TSA-1", imprint_hash, imprint_hex)
        t2 = self.fetch_token("TSA-2", imprint_hash, imprint_hex)
        return t1, t2

    def _simulate_token(
        self, tsa_name: str, imprint_hash: str, imprint_hex: str
    ) -> TsaToken:
        """Simulate an RFC 3161 token: sign the imprint with Ed25519."""
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        token = TsaToken(
            signing_time=now,
            message_imprint_hash_alg=imprint_hash,
            message_imprint_hashed_message=imprint_hex,
            tsa_name=tsa_name,
        )

        # Sign the canonical token (minus signature) with Ed25519
        token_for_signing = TsaToken(
            version=token.version,
            policy=token.policy,
            serial_number=token.serial_number,
            signing_time=token.signing_time,
            message_imprint_hash_alg=token.message_imprint_hash_alg,
            message_imprint_hashed_message=token.message_imprint_hashed_message,
            tsa_name=token.tsa_name,
        )
        signing_input = token_for_signing.to_canonical_json().encode()

        try:
            from cryptography.hazmat.primitives.asymmetric import ed25519
            from cryptography.hazmat.primitives.serialization import (
                load_pem_private_key,
            )

            private_key = load_pem_private_key(self.signing_key_pem, password=None)
            signature = private_key.sign(signing_input)
            token.tsa_signature = signature.hex()
        except Exception:
            # Fallback: deterministic HMAC-style simulation signature
            token.tsa_signature = hashlib.sha256(
                signing_input + b"|sim-tsa-key"
            ).hexdigest()
            token.tsa_signature_alg = "Ed25519-sim"

        return token


def make_imprint(merkle_root: str) -> tuple[str, str]:
    """Create the message imprint over merkleRoot for TSA stamping.

    Returns (hash_algorithm, imprint_hex) where imprint = SHA-256(merkleRoot).
    """
    imprint_hex = hashlib.sha256(merkle_root.encode("utf-8")).hexdigest()
    return "SHA-256", imprint_hex
