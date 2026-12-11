"""HSM (Hardware Security Module) — countersignature and counter watermark.

Per SYSTEM_PLAN.md §7.1 Phase 2 and §7.5:
- hsmCountersignature = Sig_HSM(deviceSignature, merkleRoot, tsToken1, tsToken2,
  manifestHash, ingestTime, hsmInternalTime, ledgerSeq)
- HSM binds its own clock + ledger sequence + both TSA tokens + full manifest hash
- Counter watermark: heartbeat reports device's current signing counter
- In simulation: Ed25519-based HSM signing with simulated internal clock
"""

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from canonical.jcs import canonical_hash


@dataclass
class HsmCountersignature:
    """HSM countersignature over the ingest record."""

    alg: str = "Ed25519"
    over: str = (
        "(deviceSignature,merkleRoot,tsToken1,tsToken2,manifestHash,"
        "ingestTime,hsmInternalTime,ledgerSeq)"
    )
    signature: str = ""
    hsm_internal_time: str = ""
    hsm_serial: str = field(default_factory=lambda: f"HSM-SIM-{uuid.uuid4().hex[:8]}")
    counter_position: int = 0

    def to_dict(self) -> dict:
        return {
            "alg": self.alg,
            "over": self.over,
            "signature": self.signature,
            "hsmInternalTime": self.hsm_internal_time,
            "hsmSerial": self.hsm_serial,
            "counterPosition": self.counter_position,
        }


class Hsm:
    """HSM: countersigns ingest records and tracks counter watermark.

    Simulation mode: Ed25519 signing with simulated internal clock.
    Production: connects to physical HSM via PKCS#11 / vendor API.
    """

    def __init__(self, signing_key_pem: bytes = b"", simulated: bool = True):
        self.signing_key_pem = signing_key_pem
        self.simulated = simulated
        self.counter = 0  # HSM internal signing counter

    def countersign(
        self,
        device_signature: str,
        merkle_root: str,
        ts_token_1: Optional[str],
        ts_token_2: Optional[str],
        manifest_hash: str,
        ingest_time: str,
        ledger_seq: int,
    ) -> HsmCountersignature:
        """Produce HSM countersignature over the full ingest record tuple.

        The HSM binds its own clock, ledger sequence, both TSA tokens,
        and the full manifest hash.
        """
        self.counter += 1
        hsm_internal_time = datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%S.%fZ"
        )

        # Canonical signing input over the normative tuple
        signing_tuple = {
            "deviceSignature": device_signature,
            "merkleRoot": merkle_root,
            "tsToken1": ts_token_1,
            "tsToken2": ts_token_2,
            "manifestHash": manifest_hash,
            "ingestTime": ingest_time,
            "hsmInternalTime": hsm_internal_time,
            "ledgerSeq": ledger_seq,
        }
        signing_input = json.dumps(
            signing_tuple, sort_keys=True, separators=(",", ":")
        ).encode()

        cs = HsmCountersignature(
            signature="",
            hsm_internal_time=hsm_internal_time,
            counter_position=self.counter,
        )

        try:
            from cryptography.hazmat.primitives.asymmetric import ed25519
            from cryptography.hazmat.primitives.serialization import (
                load_pem_private_key,
            )

            private_key = load_pem_private_key(self.signing_key_pem, password=None)
            signature = private_key.sign(signing_input)
            cs.signature = signature.hex()
        except Exception:
            cs.signature = hashlib.sha256(
                signing_input + b"|sim-hsm-key"
            ).hexdigest()
            cs.alg = "Ed25519-sim"

        return cs

    def get_counter_watermark(self) -> int:
        """Return current HSM signing counter (for heartbeat telemetry, §7.5)."""
        return self.counter
