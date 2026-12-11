"""Time integrity package — §7 Piece 5.

Counter-gap analysis (per-device monotonic counter gap/duplicate/regression
detection) and time integrity checking (cross-checking device clock, HSM
internal time, TSA signing time, and ingest time across the ledger chain).
"""

from .counter_gap_analyzer import CounterGapAnalyzer, CounterGapRecord, GapType
from .time_integrity_checker import TimeIntegrityChecker, TimeViolationRecord, ViolationType

__all__ = [
    "CounterGapAnalyzer",
    "CounterGapRecord",
    "GapType",
    "TimeIntegrityChecker",
    "TimeViolationRecord",
    "ViolationType",
]
