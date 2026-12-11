"""Main edge simulator orchestrator.

Ties together vehicle generation, radar tracking, dual verification,
camera capture, and edge sealing to produce sealed evidence bundles.
Sends each sealed bundle to the SpeedGuard Ingest API (metadata → bundle pair).
"""

import json
import time
import uuid
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

import yaml

from .vehicle import VehicleGenerator, Vehicle
from .tracker import SpeedTracker, RadarMeasurement, ViolationDetector, DualVerifier, simulate_v2_speed
from .camera import PlateCamera, DriverCamera, CaptureResult
from .sealer import EdgeSealer, EvidenceBundle


@dataclass
class SimulationConfig:
    """Loaded simulator configuration."""
    raw: dict
    device: dict
    site: dict
    radar: dict
    camera_plate: dict
    camera_driver: dict
    time: dict
    processing: dict
    simulation: dict
    ingest_api: dict

    @classmethod
    def from_file(cls, path: str) -> "SimulationConfig":
        with open(path, "r") as f:
            raw = yaml.safe_load(f)
        return cls(
            raw=raw,
            device=raw.get("device", {}),
            site=raw.get("site", {}),
            radar=raw.get("radar", {}),
            camera_plate=raw.get("camera_plate", {}),
            camera_driver=raw.get("camera_driver", {}),
            time=raw.get("time", {}),
            processing=raw.get("processing", {}),
            simulation=raw.get("simulation", {}),
            ingest_api=raw.get("ingest_api", {}),
        )


class IngestClient:
    """HTTP client for the SpeedGuard Ingest API.

    Implements the pair protocol:
    1. POST /v1/violations — metadata buffered server-side by eventId
    2. POST /v1/bundles — sealed bundle completes the pair
    """

    def __init__(self, base_url: str, device_id: str, max_retries: int = 3,
                 retry_backoff_sec: float = 5.0, enabled: bool = True):
        self.base_url = base_url.rstrip("/")
        self.device_id = device_id
        self.max_retries = max_retries
        self.retry_backoff_sec = retry_backoff_sec
        self.enabled = enabled

    def _post(self, path: str, body: dict, extra_headers: dict) -> dict:
        """POST JSON with retry logic. Returns parsed response dict."""
        if not self.enabled:
            return {"status": "skipped", "reason": "ingest disabled"}

        # base_url already includes /v1 prefix (from config), so paths are relative
        url = f"{self.base_url}{path}"
        data = json.dumps(body).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "X-Device-Id": self.device_id,
            **extra_headers,
        }

        last_error = None
        for attempt in range(1, self.max_retries + 1):
            req = urllib.request.Request(url, data=data, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    body_text = resp.read().decode("utf-8")
                    return json.loads(body_text) if body_text else {"status": resp.status}
            except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as exc:
                last_error = exc
                if attempt < self.max_retries:
                    time.sleep(self.retry_backoff_sec * attempt)
        raise RuntimeError(f"Ingest API request failed after {self.max_retries} retries: {last_error}")

    def post_violation(self, event_id: str, metadata: dict, monotonic_counter: int) -> dict:
        return self._post(
            "/violations",
            metadata,
            extra_headers={"X-Event-Id": event_id, "X-Monotonic-Counter": str(monotonic_counter)},
        )

    def post_bundle(self, event_id: str, bundle: dict) -> dict:
        return self._post(
            "/bundles",
            bundle,
            extra_headers={"X-Event-Id": event_id},
        )


class EdgeSimulator:
    """Main edge simulator: runs end-to-end violation detection and sealing."""

    def __init__(self, config_path: str):
        self.config = SimulationConfig.from_file(config_path)
        self.device_id = self.config.device.get("device_id", "SG-EDGE-SIM-001")
        self.site_id = self.config.device.get("site_id", "SG-BLR-SIM-001")
        self.lane_id = self.config.device.get("lane_id", 1)
        self.device_cert_serial = f"CERT-{self.device_id}"
        self.firmware_version = self.config.device.get("firmware_version", "fw-sim-1.0.0")
        self.config_hash = self.config.device.get("config_hash", "sha256:sim_v1")

        # Monotonic counter (persisted in production)
        self.monotonic_counter = 100000

        # Components
        self.vehicle_gen = VehicleGenerator(self.config.raw, seed=42)
        self.tracker = SpeedTracker(
            update_rate_hz=self.config.radar.get("update_rate_hz", 10),
        )
        self.detector = ViolationDetector(
            limit_kph=self.config.site.get("speed_limit_kph", 60),
            tolerance_kph=self.config.site.get("tolerance_kph", 3),
        )
        self.verifier = DualVerifier(
            burst_fps=self.config.processing.get("v2_frame_pair_spacing", 4) and 20,
            frame_spacing_min=self.config.processing.get("v2_frame_pair_spacing", 4),
            frame_spacing_max=self.config.processing.get("v2_max_pair_spacing", 5),
            max_ground_error_cm=self.config.processing.get("v2_max_ground_error_cm", 3.0),
            agreement_gate_kph=self.config.processing.get("v2_agreement_gate_kph", 2.0),
            agreement_gate_pct=self.config.processing.get("v2_agreement_gate_pct", 3.0),
        )
        self.plate_camera = PlateCamera(self.config.raw, seed=43)
        self.driver_camera = DriverCamera(self.config.raw, seed=44)

        # Sealer needs signing key - generate or load
        self.signing_key_pem = self._load_or_generate_signing_key()
        self.sealer = EdgeSealer(
            device_id=self.device_id,
            site_id=self.site_id,
            lane_id=self.lane_id,
            device_cert_serial=self.device_cert_serial,
            firmware_version=self.firmware_version,
            config_hash=self.config_hash,
            monotonic_counter=self.monotonic_counter,
            signing_key_pem=self.signing_key_pem,
        )

        # Ingest API client
        ingest_cfg = self.config.ingest_api or {}
        ingest_url = ingest_cfg.get("base_url", "http://localhost:8080/v1")
        self.ingest_client = IngestClient(
            base_url=ingest_url,
            device_id=self.device_id,
            max_retries=ingest_cfg.get("max_retries", 3),
            retry_backoff_sec=ingest_cfg.get("retry_backoff_sec", 5.0),
            enabled=True,
        )

        # Stats
        self.stats = {
            "vehicles_seen": 0,
            "violations_detected": 0,
            "violations_verified": 0,
            "bundles_sealed": 0,
            "discards": {},
        }

    def _load_or_generate_signing_key(self) -> bytes:
        """Load or generate Ed25519 signing key for simulation."""
        try:
            from cryptography.hazmat.primitives.asymmetric import ed25519
            from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
            key = ed25519.Ed25519PrivateKey.generate()
            pem = key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
            return pem
        except ImportError:
            return b"sim-key-placeholder"

    def process_vehicle(self, vehicle: Vehicle) -> Optional[dict]:
        """Process a single vehicle through the edge pipeline.

        Returns a result dict with violation info and/or sealed bundle.
        """
        self.stats["vehicles_seen"] += 1

        # 1. Radar tracking: generate 3 consecutive measurements
        measurements = []
        base_speed = vehicle.speed_kph
        for i in range(3):
            noise = self._gaussian(0, self.config.radar.get("measurement_noise_kph", 0.8))
            meas_speed = base_speed + noise
            meas = RadarMeasurement(
                track_id=vehicle.track_id,
                timestamp_ms=int(time.time() * 1000),
                speed_kph=round(meas_speed, 2),
                range_m=vehicle.range_m,
                azimuth_deg=vehicle.heading_deg,
            )
            measurements.append(meas)
            self.tracker.update(meas)
            time.sleep(0.01)  # Simulate 100ms between measurements

        track = self.tracker.tracks[vehicle.track_id]

        # 2. Violation detection (speed gate on >= 3 consecutive measurements)
        trigger = self.detector.check_violation(track)
        if not trigger.triggered:
            self.stats["discards"][trigger.reason] = self.stats["discards"].get(trigger.reason, 0) + 1
            return {
                "vehicle": vehicle.to_dict(),
                "trigger": trigger,
                "status": "discarded",
                "reason": trigger.reason,
            }

        self.stats["violations_detected"] += 1

        # 3. Camera capture (parallel bursts)
        plate_captures = self.plate_camera.capture_burst(vehicle)
        driver_captures = self.driver_camera.capture_burst(vehicle)

        # 4. Dual verification
        v1_kph = trigger.speed_kph
        v2_kph = simulate_v2_speed(v1_kph, accuracy_pct=1.5)
        dt_ms = self.verifier.compute_dt_ms(6, 10)  # 4 frames apart at 20fps = 200ms
        v2_result = self.verifier.verify(
            v1_doppler_kph=v1_kph,
            v2_image_kph=v2_kph,
            dt_ms=dt_ms,
            track_in_window=True,
        )

        if not v2_result["verified"]:
            self.stats["discards"]["dual_verification_fail"] = (
                self.stats["discards"].get("dual_verification_fail", 0) + 1
            )
            return {
                "vehicle": vehicle.to_dict(),
                "trigger": trigger,
                "v2_result": v2_result,
                "status": "discarded",
                "reason": v2_result["reason"],
            }

        self.stats["violations_verified"] += 1

        # 5. Build event metadata
        event_metadata = self.sealer.build_event_metadata(
            violation_trigger=trigger,
            vehicle=vehicle,
            plate_captures=plate_captures,
            driver_captures=driver_captures,
            v2_result=v2_result,
        )

        # 6. Seal bundle (Phase 1 - edge seal)
        radar_track_data = json.dumps({
            "trackId": vehicle.track_id,
            "measurements": [m.__dict__ for m in measurements],
            "finalSpeedKph": track.speed_kph,
            "confidence": track.confidence,
        }).encode()

        bundle = self.sealer.seal_violation(
            event_metadata=event_metadata,
            plate_captures=plate_captures,
            driver_captures=driver_captures,
            radar_track_data=radar_track_data,
        )

        # Fill in evidence trust block in metadata (post-seal, transport only)
        event_metadata["evidence"]["bundleId"] = bundle.bundle_id
        event_metadata["evidence"]["merkleRoot"] = bundle.merkle_root
        event_metadata["evidence"]["deviceSignature"] = bundle.device_signature["signature"] if bundle.device_signature else ""

        self.stats["bundles_sealed"] += 1

        # ── Send to Ingest API: metadata first, then bundle (pair protocol) ──
        event_id = event_metadata["eventId"]
        monotonic_counter = self.sealer.counter
        result = {
            "vehicle": vehicle.to_dict(),
            "trigger": trigger,
            "v2_result": v2_result,
            "status": "sealed",
            "bundle": bundle.to_manifest(),
            "event_metadata": event_metadata,
        }

        try:
            meta_resp = self.ingest_client.post_violation(
                event_id=event_id,
                metadata=event_metadata,
                monotonic_counter=monotonic_counter,
            )
            bundle_resp = self.ingest_client.post_bundle(
                event_id=event_id,
                bundle=bundle.to_manifest(),
            )
            result["ingest"] = {
                "metadata": meta_resp,
                "bundle": bundle_resp,
            }
        except Exception as exc:  # Ingest failure should not crash simulation
            result["ingest"] = {
                "error": str(exc),
                "status": "ingest_failed",
            }
            print(f"  [INGEST ERROR] event={event_id[:8]}: {exc}")

        return result

    def run_simulation(self, duration_seconds: int = 60,
                       vehicles_per_hour: Optional[int] = None,
                       max_violations: int = 0,
                       output_file: Optional[str] = None) -> list[dict]:
        """Run the simulation for a duration, emitting results.

        Args:
            duration_seconds: How long to simulate (wall clock)
            vehicles_per_hour: Override vehicle rate from config
            max_violations: Stop after this many sealed bundles (0 = unlimited)
            output_file: Write results JSONL to this file
        """
        vph = vehicles_per_hour or self.config.simulation.get("vehicular_volume_per_hour", 1000)
        interval_seconds = 3600.0 / vph  # Seconds between vehicles
        max_viol = max_violations or self.config.simulation.get("max_violations", 0)

        results = []
        start_time = time.time()
        vehicle_count = 0

        print(f"Starting edge simulation: {vph} veh/h, interval={interval_seconds:.2f}s")
        print(f"Device: {self.device_id} @ {self.site_id} lane {self.lane_id}")

        while True:
            elapsed = time.time() - start_time
            if elapsed >= duration_seconds:
                break

            vehicle_count += 1
            timestamp_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
            vehicle = self.vehicle_gen.generate(timestamp_utc)

            result = self.process_vehicle(vehicle)
            results.append(result)

            if result["status"] == "sealed":
                print(f"  [SEALED] bundle={result['bundle']['bundleId'][:8]} "
                      f"plate={result['vehicle']['license_plate']} "
                      f"speed={result['vehicle']['speed_kph']}kph")
                if max_viol > 0 and self.stats["bundles_sealed"] >= max_viol:
                    print(f"  Reached max violations ({max_viol}), stopping.")
                    break

            # Wait until next vehicle slot
            next_slot = (vehicle_count) * interval_seconds
            sleep_time = next_slot - (time.time() - start_time)
            if sleep_time > 0:
                time.sleep(sleep_time)

        # Print stats
        print("\n=== Simulation Complete ===")
        print(f"Vehicles seen: {self.stats['vehicles_seen']}")
        print(f"Violations detected: {self.stats['violations_detected']}")
        print(f"Violations verified: {self.stats['violations_verified']}")
        print(f"Bundles sealed: {self.stats['bundles_sealed']}")
        print(f"Discards: {self.stats['discards']}")

        if output_file:
            with open(output_file, "w") as f:
                for r in results:
                    f.write(json.dumps(r) + "\n")
            print(f"Results written to {output_file}")

        return results

    @staticmethod
    def _gaussian(mean: float, std: float) -> float:
        import random
        return random.gauss(mean, std)


def main():
    import argparse
    import os

    parser = argparse.ArgumentParser(description="SpeedGuard Edge Simulator")
    parser.add_argument("--config", default="simulator/edge_simulator/config.yaml",
                        help="Path to config.yaml")
    parser.add_argument("--duration", type=int, default=60,
                        help="Simulation duration in seconds")
    parser.add_argument("--vph", type=int, default=None,
                        help="Vehicles per hour override")
    parser.add_argument("--max-violations", type=int, default=0,
                        help="Stop after N sealed bundles (0 = unlimited)")
    parser.add_argument("--output", default=None,
                        help="Output JSONL file")
    parser.add_argument("--ingest-url", default=None,
                        help="Ingest API base URL (overrides config)")
    parser.add_argument("--no-ingest", action="store_true",
                        help="Do not send bundles to Ingest API (local-only)")
    args = parser.parse_args()

    # Resolve config path relative to cwd
    config_path = args.config
    if not os.path.exists(config_path):
        # Try relative to this file's location
        alt = os.path.join(os.path.dirname(__file__), "config.yaml")
        if os.path.exists(alt):
            config_path = alt

    sim = EdgeSimulator(config_path)

    # Override ingest URL from CLI if provided
    if args.ingest_url:
        sim.ingest_client.base_url = args.ingest_url.rstrip("/")
    if args.no_ingest:
        sim.ingest_client.enabled = False

    sim.run_simulation(
        duration_seconds=args.duration,
        vehicles_per_hour=args.vph,
        max_violations=args.max_violations,
        output_file=args.output,
    )


if __name__ == "__main__":
    main()