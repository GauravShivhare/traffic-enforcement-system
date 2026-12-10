"""Edge simulator package for SpeedGuard traffic enforcement system.

Simulates roadside edge device producing violation events and sealed bundles
that can be fed into the core platform Ingest API for end-to-end testing
without physical hardware.
"""

from .vehicle import Vehicle, VehicleClass
from .tracker import SpeedTracker, ViolationTrigger
from .camera import PlateCamera, DriverCamera, CaptureResult
from .sealer import EdgeSealer, EvidenceBundle, Artifact
from .simulator import EdgeSimulator, SimulationConfig

__all__ = [
    "Vehicle",
    "VehicleClass",
    "SpeedTracker",
    "ViolationTrigger",
    "PlateCamera",
    "DriverCamera",
    "CaptureResult",
    "EdgeSealer",
    "EvidenceBundle",
    "Artifact",
    "EdgeSimulator",
    "SimulationConfig",
]