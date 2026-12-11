"""JCS (RFC 8785) canonicalization — byte-exact canonical JSON.

Per SYSTEM_PLAN.md §7.1 (P0 deliverable, P0-frozen):
All hashed JSON artifacts use byte-exact JCS canonicalization; the
canonicalizer version is recorded in the manifest.
"""

from .jcs import canonical_json, canonical_bytes, canonical_hash, JCS_VERSION

__all__ = ["canonical_json", "canonical_bytes", "canonical_hash", "JCS_VERSION"]
