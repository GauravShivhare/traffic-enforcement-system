"""Case lifecycle package — SpeedGuard §8.2 human-in-the-loop case management.

Per SYSTEM_PLAN.md §8.2: mandatory human adjudication before any notice is issued.
A case moves through REVIEW_PENDING → (REVIEW_VERIFIED | REVIEW_REJECTED |
REVIEW_ESCALATED → SENIOR_REVIEW) → OWNER_NOTICE_ISSUED → (DRIVER_NOTICE_ISSUED
| OWNER_LIABLE) → (PAID | APPEALED | CANCELLED) → CLOSED.

SLA clock: 36 business hours from case.created to notice issue (K13).
"""

from .case_states import (
    CaseLifecycle,
    CaseRecord,
    CaseStatus,
    CaseEvent,
    SLA_BUSINESS_HOURS,
    _utc_now,
)
from .api import router, set_case_lifecycle, case_lifecycle

__all__ = [
    "CaseLifecycle",
    "CaseRecord",
    "CaseStatus",
    "CaseEvent",
    "SLA_BUSINESS_HOURS",
    "_utc_now",
    "router",
    "set_case_lifecycle",
    "case_lifecycle",
]
