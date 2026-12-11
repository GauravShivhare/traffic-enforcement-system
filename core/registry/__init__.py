"""Vehicle registry (Vahan-class) package — SpeedGuard §8.3 / §8.3.1.

Exports:
- VehicleRegistry: cached, purpose-bound vehicle owner lookup
- VehicleRecord: vehicle registration record
- RegistryLookupLog: audit log for every lookup
- RegistryStatus: lookup result status
"""

from .vehicle_registry import (
    VehicleRegistry,
    VehicleRecord,
    RegistryLookupLog,
    RegistryStatus,
)

__all__ = [
    "VehicleRegistry",
    "VehicleRecord",
    "RegistryLookupLog",
    "RegistryStatus",
]
