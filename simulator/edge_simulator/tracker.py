"""Speed tracking and dual verification module.

Implements:
1. Kalman-style tracking of vehicle speed from radar
2. Dual verification: Doppler speed + image-plane displacement (v2)
3. Verification-passage gate: |v1 - v2| <= max(2 km/h, 3%)
"""

from dataclasses import dataclass, field
from typing import Optional
import math


@dataclass
class RadarMeasurement:
    """Single radar speed measurement."""
    track_id: str
    timestamp_ms: int  # PTP-synced epoch ms
    speed_kph: float
    range_m: float
    azimuth_deg: float
    measurement_noise_kph: float = 0.8


@dataclass
class SpeedTrack:
    """Tracked vehicle state."""
    track_id: str
    speed_kph: float  # Current smoothed speed
    confidence: float  # Track confidence 0-1
    measurements: list[RadarMeasurement] = field(default_factory=list)
    consecutive_above_gate: int = 0


@dataclass
class ViolationTrigger:
    """Result of violation detection."""
    track_id: str
    speed_kph: float
    limit_kph: float
    tolerance_kph: float
    triggered: bool
    measurements_count: int
    reason: str = ""


class SpeedTracker:
    """Kalman-filter-style tracker for vehicle speed from radar."""

    def __init__(self, update_rate_hz: int = 10, process_noise: float = 0.5,
                 measurement_noise: float = 0.8):
        self.update_rate_hz = update_rate_hz
        self.process_noise = process_noise
        self.measurement_noise = measurement_noise
        self.tracks: dict[str, SpeedTrack] = {}

    def update(self, measurement: RadarMeasurement) -> SpeedTrack:
        """Update track with new radar measurement."""
        track_id = measurement.track_id

        if track_id not in self.tracks:
            self.tracks[track_id] = SpeedTrack(
                track_id=track_id,
                speed_kph=measurement.speed_kph,
                confidence=0.5,
            )

        track = self.tracks[track_id]
        track.measurements.append(measurement)

        # Simple Kalman-like update: weighted average of new measurement
        # Prediction: speed stays roughly constant
        predicted_speed = track.speed_kph
        predicted_var = track.confidence * 0.1 + self.process_noise

        # Kalman gain
        kg = predicted_var / (predicted_var + self.measurement_noise ** 2)

        # Update estimate
        track.speed_kph = predicted_speed + kg * (measurement.speed_kph - predicted_speed)
        track.confidence = min(1.0, track.confidence + 0.1)

        # Keep only last N measurements
        if len(track.measurements) > 20:
            track.measurements = track.measurements[-20:]

        return track

    def get_speed(self, track_id: str) -> Optional[float]:
        """Get current tracked speed."""
        if track_id in self.tracks:
            return self.tracks[track_id].speed_kph
        return None

    def get_confidence(self, track_id: str) -> float:
        """Get track confidence."""
        if track_id in self.tracks:
            return self.tracks[track_id].confidence
        return 0.0

    def count_above_gate(self, track_id: str, limit_kph: float,
                         tolerance_kph: float) -> int:
        """Count consecutive measurements above gate."""
        if track_id not in self.tracks:
            return 0
        track = self.tracks[track_id]
        gate = limit_kph + tolerance_kph
        count = 0
        for m in reversed(track.measurements):
            if m.speed_kph > gate:
                count += 1
            else:
                break
        return count


class ViolationDetector:
    """Detects violations: speed gate on >= 3 consecutive measurements."""

    def __init__(self, limit_kph: int = 60, tolerance_kph: int = 3,
                 min_measurements: int = 3):
        self.limit_kph = limit_kph
        self.tolerance_kph = tolerance_kph
        self.min_measurements = min_measurements

    def check_violation(self, track: SpeedTrack) -> ViolationTrigger:
        """Check if track constitutes a violation trigger."""
        gate = self.limit_kph + self.tolerance_kph
        count = 0
        for m in reversed(track.measurements):
            if m.speed_kph > gate:
                count += 1
            else:
                break

        triggered = count >= self.min_measurements
        reason = ""
        if not triggered:
            if count == 0:
                reason = "below_gate"
            else:
                reason = f"insufficient_consecutive_{count}"
        else:
            reason = "violation_confirmed"

        return ViolationTrigger(
            track_id=track.track_id,
            speed_kph=track.speed_kph,
            limit_kph=self.limit_kph,
            tolerance_kph=self.tolerance_kph,
            triggered=triggered,
            measurements_count=count,
            reason=reason,
        )


class DualVerifier:
    """Dual independent speed verification (D3 from SYSTEM_PLAN.md).

    v1 = cosine-compensated Doppler radar speed
    v2 = image-plane displacement over PTP-timed frame pairs (plate centroid)

    Normative rule: v2 pair = two burst frames 4-5 frames apart at 20 fps
    -> dt in [200, 250] ms. 3-frame spacing (150 ms) disallowed.
    Agreement gate: |v1 - v2| <= max(2 km/h, 3%)
    """

    def __init__(self, burst_fps: int = 20, frame_spacing_min: int = 4,
                 frame_spacing_max: int = 5, max_ground_error_cm: float = 3.0,
                 agreement_gate_kph: float = 2.0, agreement_gate_pct: float = 3.0):
        self.burst_fps = burst_fps
        self.frame_spacing_min = frame_spacing_min
        self.frame_spacing_max = frame_spacing_max
        self.max_ground_error_cm = max_ground_error_cm
        self.agreement_gate_kph = agreement_gate_kph
        self.agreement_gate_pct = agreement_gate_pct

    def verify(self, v1_doppler_kph: float, v2_image_kph: float,
               dt_ms: int, track_in_window: bool = True) -> dict:
        """Run dual verification. Returns result dict."""
        result = {
            "v1_doppler_kph": round(v1_doppler_kph, 2),
            "v2_image_kph": round(v2_image_kph, 2),
            "dt_ms": dt_ms,
            "dt_valid": self.frame_spacing_min * 1000 / self.burst_fps
                        <= dt_ms <= self.frame_spacing_max * 1000 / self.burst_fps,
            "track_in_window": track_in_window,
            "agreement_ok": False,
            "verified": False,
            "agreement_diff_kph": 0.0,
            "agreement_gate_kph": 0.0,
            "reason": "",
        }

        # Check dt window
        dt_min_ms = self.frame_spacing_min * 1000 / self.burst_fps
        dt_max_ms = self.frame_spacing_max * 1000 / self.burst_fps
        if not (dt_min_ms <= dt_ms <= dt_max_ms):
            result["reason"] = f"dt_out_of_window_{dt_ms}ms"
            return result

        # Check track in surveyed window
        if not track_in_window:
            result["reason"] = "track_outside_window"
            return result

        # Agreement gate
        diff_kph = abs(v1_doppler_kph - v2_image_kph)
        gate_kph = max(self.agreement_gate_kph,
                       self.agreement_gate_pct / 100.0 * v1_doppler_kph)
        result["agreement_diff_kph"] = round(diff_kph, 2)
        result["agreement_gate_kph"] = round(gate_kph, 2)

        if diff_kph <= gate_kph:
            result["agreement_ok"] = True
            # Both must exceed gate for violation
            result["verified"] = True
            result["reason"] = "verified"
        else:
            result["reason"] = "agreement_fail"

        return result

    def compute_dt_ms(self, frame_a_index: int, frame_b_index: int) -> int:
        """Compute dt in ms between two burst frames."""
        spacing = abs(frame_b_index - frame_a_index)
        return int(spacing * 1000 / self.burst_fps)


def simulate_v2_speed(v1_kph: float, accuracy_pct: float = 1.5) -> float:
    """Simulate v2 image-plane speed measurement with realistic error."""
    import random
    error_factor = 1.0 + random.uniform(-accuracy_pct / 100.0, accuracy_pct / 100.0)
    return round(v1_kph * error_factor, 2)