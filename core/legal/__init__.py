"""Legal Compliance package — §9 (SYSTEM_PLAN.md Section 10).

Exports the BSA §63 certificate generator.
"""

from .certificate import BSA63Certificate, BSA63CertificateGenerator

__all__ = ["BSA63Certificate", "BSA63CertificateGenerator"]
