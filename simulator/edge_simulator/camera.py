"""Camera simulation: plate capture (ANPR input) and driver capture (IR)."""

from dataclasses import dataclass, field
from typing import Optional
import random
import uuid
from datetime import datetime, timezone


@dataclass
class PlateCapture:
    """Plate camera capture result."""
    artifact_id: str  # d*
    frame_index: int
    timestamp_utc: str
    plate_raw: str
    plate_normalized: str
    plate_confidence: float
    vehicle_class: str
    color: str
    make_hint: Optional[str]
    sensor: str = "plate-cam"
    quality_pass: bool = True


@dataclass
class DriverCapture:
    """Driver camera capture result."""
    artifact_id: str  # f*
    frame_index: int
    timestamp_utc: str
    face_detected: bool
    quality_score: float
    reason_code: Optional[str]  # no-face/helmet/mask/occluded/glare/tint/geometry/too-far
    inter_ocular_px: float
    pose_deg: float
    blur_score: float
    illumination: float
    sensor: str = "driver-cam"


@dataclass
class CaptureResult:
    """Combined capture result for a violation."""
    plate_captures: list[PlateCapture] = field(default_factory=list)
    driver_captures: list[DriverCapture] = field(default_factory=list)
    best_plate: Optional[PlateCapture] = None
    best_driver: Optional[DriverCapture] = None


class PlateCamera:
    """Simulates plate camera: global shutter, burst capture, ANPR-ready crops."""

    def __init__(self, config: dict, seed: int | None = None):
        self.config = config
        self.rng = random.Random(seed)
        self.cam_config = config.get("camera_plate", {})
        self.burst_fps = self.cam_config.get("burst_fps", 20)
        self.burst_duration_ms = self.cam_config.get("burst_duration_ms", 400)
        self.num_frames = int(self.burst_fps * self.burst_duration_ms / 1000)
        self.resolution_mp = self.cam_config.get("resolution_mp", 8)

    def capture_burst(self, vehicle, frame_start: int = 0) -> list[PlateCapture]:
        """Simulate burst capture of plate frames."""
        captures = []
        for i in range(self.num_frames):
            frame_idx = frame_start + i
            timestamp = self._utc_now()
            artifact_id = f"d{frame_idx:02d}"

            # Simulate plate read confidence (higher for closer range, better conditions)
            base_confidence = 0.95
            range_penalty = min(0.15, vehicle.range_m / 800.0)
            confidence = max(0.5, base_confidence - range_penalty +
                           self.rng.uniform(-0.05, 0.05))
            confidence = round(min(1.0, confidence), 3)

            # Simulate plate normalization (may fail partially)
            plate_raw = vehicle.license_plate
            plate_normalized = plate_raw
            if confidence < 0.7:
                # Partial read - mask some chars
                plate_normalized = plate_raw[:4] + "XXXX"

            quality_pass = confidence >= 0.7

            capture = PlateCapture(
                artifact_id=artifact_id,
                frame_index=frame_idx,
                timestamp_utc=timestamp,
                plate_raw=plate_raw,
                plate_normalized=plate_normalized,
                plate_confidence=confidence,
                vehicle_class=vehicle.vehicle_class.value,
                color=vehicle.color,
                make_hint="MARUTI" if vehicle.vehicle_class.value == "LMV" else None,
                sensor="plate-cam",
                quality_pass=quality_pass,
            )
            captures.append(capture)

        return captures

    def select_best(self, captures: list[PlateCapture]) -> Optional[PlateCapture]:
        """Select best plate capture by confidence."""
        if not captures:
            return None
        return max(captures, key=lambda c: c.plate_confidence)

    @staticmethod
    def _utc_now() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class DriverCamera:
    """Simulates driver camera: 940nm IR flash, face quality assessment."""

    def __init__(self, config: dict, seed: int | None = None):
        self.config = config
        self.rng = random.Random(seed)
        self.cam_config = config.get("camera_driver", {})
        self.ir_wavelength = self.cam_config.get("ir_wavelength_nm", 940)
        self.burst_fps = self.cam_config.get("burst_fps", 8)
        self.burst_duration_ms = self.cam_config.get("burst_duration_ms", 400)
        self.num_frames = int(self.burst_fps * self.burst_duration_ms / 1000)

    def capture_burst(self, vehicle, frame_start: int = 0) -> list[DriverCapture]:
        """Simulate burst capture of driver frames."""
        captures = []
        # 2W and heavy vehicles have lower face usability
        class_factor = {
            "LMV": 1.0, "SUV": 0.95, "2W": 0.4, "HGV": 0.3, "BUS": 0.5
        }.get(vehicle.vehicle_class.value, 0.5)

        for i in range(self.num_frames):
            frame_idx = frame_start + i
            timestamp = self._utc_now()
            artifact_id = f"f{frame_idx:02d}"

            # Face detection probability based on vehicle class
            face_detected = self.rng.random() < (0.85 * class_factor)

            if face_detected:
                quality_score = round(self.rng.uniform(0.6, 0.95), 2)
                inter_ocular = round(self.rng.uniform(60, 120), 1)
                pose_deg = round(self.rng.uniform(0, 20), 1)
                blur_score = round(self.rng.uniform(0.5, 0.9), 2)
                illumination = round(self.rng.uniform(0.7, 1.0), 2)
                reason_code = None
            else:
                quality_score = round(self.rng.uniform(0.1, 0.4), 2)
                inter_ocular = round(self.rng.uniform(10, 59), 1)
                pose_deg = round(self.rng.uniform(25, 45), 1)
                blur_score = round(self.rng.uniform(0.1, 0.4), 2)
                illumination = round(self.rng.uniform(0.2, 0.6), 2)
                # Assign reason code
                reasons = ["helmet", "occluded", "glare", "tint", "too-far", "no-face"]
                reason_code = self.rng.choice(reasons)

            capture = DriverCapture(
                artifact_id=artifact_id,
                frame_index=frame_idx,
                timestamp_utc=timestamp,
                face_detected=face_detected,
                quality_score=quality_score,
                reason_code=reason_code,
                inter_ocular_px=inter_ocular,
                pose_deg=pose_deg,
                blur_score=blur_score,
                illumination=illumination,
                sensor="driver-cam",
            )
            captures.append(capture)

        return captures

    def select_best(self, captures: list[DriverCapture]) -> Optional[DriverCapture]:
        """Select best driver capture by quality score."""
        usable = [c for c in captures if c.face_detected and c.quality_score >= 0.5]
        if not usable:
            return None
        return max(usable, key=lambda c: c.quality_score)

    @staticmethod
    def _utc_now() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")