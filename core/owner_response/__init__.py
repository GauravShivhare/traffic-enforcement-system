"""Owner-response API package — SpeedGuard §8.3.

Exports:
- router: FastAPI router with /v1/owner-response/* endpoints
- set_instances: inject vehicle_registry, ledger, case_lifecycle
"""

from .api import router, set_instances

__all__ = ["router", "set_instances"]
