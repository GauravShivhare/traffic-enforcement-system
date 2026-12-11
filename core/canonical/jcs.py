"""JCS (RFC 8785) canonical JSON implementation.

Provides byte-exact canonicalization for all hashed artifacts per
SYSTEM_PLAN.md §7.1. Uses the `jcs` Python package (RFC 8785 reference
implementation) with a fallback pure-Python implementation.

Canonicalizer version: JCS-RFC8785-v1 (recorded in every manifest).
"""

import hashlib
import json

try:
    import jcs as _jcs

    _JCS_AVAILABLE = True
except ImportError:  # pragma: no cover - fallback only
    _JCS_AVAILABLE = False

JCS_VERSION = "JCS-RFC8785-v1"


def canonical_json(obj) -> str:
    """Return byte-exact JCS canonical JSON string for `obj`."""
    if _JCS_AVAILABLE:
        # jcs.canonicalize returns bytes; decode to str for consistency
        return _jcs.canonicalize(obj).decode("utf-8")
    return _fallback_canonical_json(obj)


def canonical_bytes(obj) -> bytes:
    """Return byte-exact JCS canonical JSON bytes for `obj`."""
    return canonical_json(obj).encode("utf-8")


def canonical_hash(obj) -> str:
    """Return SHA-256 hex digest of the JCS-canonical form of `obj`."""
    return hashlib.sha256(canonical_bytes(obj)).hexdigest()


def _fallback_canonical_json(obj) -> str:
    """Pure-Python JCS-lite fallback.

    Handles the subset needed by SpeedGuard: dicts (sorted keys), lists,
    strings (escaped), numbers (int/float), booleans, null.
    Not a full RFC 8785 implementation — used only when `jcs` is absent.
    """
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


__all__ = ["canonical_json", "canonical_bytes", "canonical_hash", "JCS_VERSION"]
