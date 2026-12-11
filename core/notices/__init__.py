"""Notice generation package — court-admissible notice packets from approved adjudication items.

Per SYSTEM_PLAN.md §12.4:
- Owner notice (K9a): plate crop + violation specifics + §136A defence instruction
  (furnish driver identity via authenticated portal) + payment options + appeal rights
  + statutory citations (§136A/§133/§200) + lapse consequence (deemed owner liability)
- Driver notice (K9b, after IDENTITY_CORROBORATED): full evidence via portal
- Court-admissible: SHA-256 hashes, Ed25519 device signature, RFC 3161 timestamps
"""

from .notice_store import NoticeStore, Notice, NoticeStatus

__all__ = ["NoticeStore", "Notice", "NoticeStatus"]