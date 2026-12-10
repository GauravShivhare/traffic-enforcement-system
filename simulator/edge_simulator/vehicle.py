"""Vehicle model for edge simulator."""

from dataclasses import dataclass
from enum import Enum
import random
import uuid


class VehicleClass(Enum):
    LMV = "LMV"       # Light Motor Vehicle (car)
    SUV = "SUV"       # Sport Utility Vehicle
    TWO_WHEELER = "2W"
    HGV = "HGV"       # Heavy Goods Vehicle (truck)
    BUS = "BUS"


@dataclass
class Vehicle:
    vehicle_id: str
    vehicle_class: VehicleClass
    license_plate: str
    color: str
    speed_kph: float
    is_violation: bool
    track_id: str
    timestamp_utc: str
    range_m: float
    heading_deg: float

    def to_dict(self) -> dict:
        return {
            "vehicle_id": self.vehicle_id,
            "vehicle_class": self.vehicle_class.value,
            "license_plate": self.license_plate,
            "color": self.color,
            "speed_kph": round(self.speed_kph, 1),
            "is_violation": self.is_violation,
            "track_id": self.track_id,
            "timestamp_utc": self.timestamp_utc,
            "range_m": round(self.range_m, 1),
            "heading_deg": round(self.heading_deg, 1),
        }


class VehicleGenerator:
    """Generates simulated vehicles passing through the enforcement zone."""

    def __init__(self, config: dict, seed: int | None = None):
        self.config = config
        self.rng = random.Random(seed)
        self.sim_config = config.get("simulation", {})
        self.site_config = config.get("site", {})
        self.speed_limit = self.site_config.get("speed_limit_kph", 60)
        self.tolerance = self.site_config.get("tolerance_kph", 3)
        self.incidence = self.sim_config.get("violation_incidence", 0.012)
        self.vehicle_classes = self.sim_config.get("vehicle_classes", {
            "LMV": 0.65, "SUV": 0.15, "2W": 0.15, "HGV": 0.03, "BUS": 0.02
        })
        self.plate_formats = self.sim_config.get("plate_formats", [
            "KA{2d}{2u}{4d}", "MH{2d}{2u}{4d}", "DL{2d}{2u}{4d}",
            "TN{2d}{2u}{4d}", "AP{2d}{2u}{4d}"
        ])
        self.counter = 0

    def generate(self, timestamp_utc: str) -> Vehicle:
        """Generate a single vehicle with realistic speed distribution."""
        self.counter += 1
        track_id = f"t-{self.counter:06d}"
        vehicle_id = str(uuid.uuid4())

        # Pick vehicle class by weighted distribution
        classes = list(self.vehicle_classes.keys())
        weights = list(self.vehicle_classes.values())
        vehicle_class_str = self.rng.choices(classes, weights=weights)[0]
        vehicle_class = VehicleClass(vehicle_class_str)

        # Pick color
        colors = ["WHITE", "BLACK", "SILVER", "RED", "BLUE", "GREY"]
        color = self.rng.choice(colors)

        # Generate license plate
        plate = self._generate_plate()

        # Determine if violation
        is_violation = self.rng.random() < self.incidence

        if is_violation:
            # Speed above limit + tolerance
            speed = self.speed_limit + self.tolerance + self.rng.uniform(1, 25)
        else:
            # Speed at or below limit + tolerance
            speed = self.rng.uniform(40, self.speed_limit + self.tolerance)

        # Range from radar (30-80m enforcement zone)
        range_m = self.rng.uniform(
            self.site_config.get("trigger_range_min_m", 30),
            self.site_config.get("trigger_range_max_m", 80)
        )

        heading_deg = self.site_config.get("heading_deg", 274) + self.rng.uniform(-10, 10)

        return Vehicle(
            vehicle_id=vehicle_id,
            vehicle_class=vehicle_class,
            license_plate=plate,
            color=color,
            speed_kph=speed,
            is_violation=is_violation,
            track_id=track_id,
            timestamp_utc=timestamp_utc,
            range_m=range_m,
            heading_deg=heading_deg,
        )

    def _generate_plate(self) -> str:
        """Generate Indian-style license plate."""
        fmt = self.rng.choice(self.plate_formats)
        plate = fmt
        import re
        plate = re.sub(r"\{2d\}", lambda _: f"{self.rng.randint(10, 99):02d}", plate)
        plate = re.sub(r"\{4d\}", lambda _: f"{self.rng.randint(1000, 9999):04d}", plate)
        plate = re.sub(r"\{2u\}", lambda _: "".join(
            self.rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(2)
        ), plate)
        return plate

    def generate_batch(self, count: int, start_timestamp_utc: str) -> list[Vehicle]:
        """Generate a batch of vehicles."""
        from datetime import datetime, timedelta
        base = datetime.fromisoformat(start_timestamp_utc.replace("Z", "+00:00"))
        vehicles = []
        for i in range(count):
            ts = (base + timedelta(seconds=i * 3.6)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
            vehicles.append(self.generate(ts))
        return vehicles