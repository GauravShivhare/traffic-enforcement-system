"""Public verifier package — §7.2 Verification Surfaces.

Offline, open-source verifier for court-credible evidence verification:

1. Validate bundle + ingest-record join (manifestHash equality)
2. Merkle inclusion proofs vs merkleRoot
3. Ledger chain verification vs receipted head
4. Temporal monotonicity (min/max token times, deferred.timestamp flag)
5. Witness-receipt chain validation

All verification steps are offline-sufficient.
"""

from verifier.merkle import verify_merkle_proof, compute_leaf_hash
from verifier.bundle_verifier import (
    BundleVerifier,
    VerificationResult,
    VerificationStep,
)

__all__ = [
    "verify_merkle_proof",
    "compute_leaf_hash",
    "BundleVerifier",
    "VerificationResult",
    "VerificationStep",
]
