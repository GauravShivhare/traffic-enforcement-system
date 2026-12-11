"""Ed25519 key lifecycle management (§7.5).

Simulated key generation, signing, and verification for device signing keys.
Production: keys generated inside TPM/HSM, never exported.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from typing import Tuple


@dataclass
class Ed25519KeyPair:
    public_key_hex: str
    private_key_hex: str  # simulated only; production: HSM-bound, never exported


class KeyLifecycleManager:
    """Manages device Ed25519 signing keys: generation, signing, verification."""

    @staticmethod
    def generate_keypair() -> Ed25519KeyPair:
        """Generate a simulated Ed25519 key pair.

        Production: generated inside TPM/HSM; private key never leaves the
        hardware boundary. Public key registered at enrollment (cert binding).
        """
        # Deterministic simulation: seed from random bytes, derive key material
        seed = secrets.token_bytes(32)
        public_key_hex = hashlib.sha256(b"ed25519-pub|" + seed).hexdigest()
        private_key_hex = hashlib.sha256(b"ed25519-prv|" + seed).hexdigest()
        return Ed25519KeyPair(
            public_key_hex=public_key_hex,
            private_key_hex=private_key_hex,
        )

    @staticmethod
    def sign(private_key_hex: str, data: bytes) -> str:
        """Simulated Ed25519 signature. Production: HSM/TPM signs internally."""
        return hashlib.sha256(private_key_hex.encode() + data).hexdigest()

    @staticmethod
    def verify(public_key_hex: str, data: bytes, signature_hex: str) -> bool:
        """Simulated Ed25519 verification. Production: constant-time check."""
        expected = hashlib.sha256(public_key_hex.encode() + data).hexdigest()
        return expected == signature_hex

    @staticmethod
    def cross_sign(
        predecessor_private_key_hex: str,
        new_public_key_hex: str,
    ) -> str:
        """Predecessor key cross-signs a new key during rotation (§7.5 crypto-agility)."""
        return KeyLifecycleManager.sign(
            predecessor_private_key_hex, new_public_key_hex.encode()
        )
