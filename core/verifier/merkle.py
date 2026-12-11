"""Merkle tree proof generation and verification (§7.2)."""

import hashlib
from typing import Optional


def compute_leaf_hash(artifact_hash_hex: str) -> bytes:
    """Compute the leaf bytes for a Merkle tree from an artifact's SHA-256 hex.

    Matches sealer.py convention: the leaf is the raw UTF-8 bytes of the
    hex digest (the artifact's SHA-256 is already applied by the sealer).
    """
    return artifact_hash_hex.encode("utf-8")


def verify_merkle_proof(
    leaf_hash_hex: str,
    proof: list[dict],
    root: str,
    leaf_index: int,
) -> bool:
    """Verify a Merkle inclusion proof.

    Args:
        leaf_hash_hex: SHA-256 hex of the artifact being proven.
        proof: List of {position: 'left'|'right', hash: hex} sibling entries
               from leaf to root.
        root: Expected Merkle root hex.
        leaf_index: Index of the leaf in the tree.

    Returns:
        True if the proof validates against the root.
    """
    if not proof:
        # Single-leaf tree: leaf hash IS the root
        return compute_leaf_hash(leaf_hash_hex).hex() == root

    current = compute_leaf_hash(leaf_hash_hex)
    index = leaf_index

    for step in proof:
        position = step.get("position", "")
        sibling_hex = step.get("hash", "")
        try:
            sibling = bytes.fromhex(sibling_hex)
        except ValueError:
            return False

        if index % 2 == 0:
            # Current node is left child; sibling is right
            combined = hashlib.sha256(current + sibling).digest()
        else:
            # Current node is right child; sibling is left
            combined = hashlib.sha256(sibling + current).digest()

        current = combined
        index = index // 2

    return current.hex() == root


def compute_merkle_root_from_leaves(leaf_hashes: list[str]) -> str:
    """Compute Merkle root from a list of leaf SHA-256 hex strings."""
    if not leaf_hashes:
        return hashlib.sha256(b"").hexdigest()

    current_level = [h.encode() for h in leaf_hashes]
    while len(current_level) > 1:
        next_level = []
        for i in range(0, len(current_level), 2):
            left = current_level[i]
            right = current_level[i + 1] if i + 1 < len(current_level) else left
            next_level.append(hashlib.sha256(left + right).digest())
        current_level = next_level

    return current_level[0].hex()
