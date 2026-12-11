"""Appeals API package — SpeedGuard §8.3 (appeals branch).

Exports:
- router: FastAPI router with /v1/appeals/* endpoints
- set_instances: inject ledger, case_lifecycle
"""

from .api import router, set_instances

__all__ = ["router", "set_instances"]
