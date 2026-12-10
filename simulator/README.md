# Edge Simulator — SpeedGuard Traffic Enforcement

Simulates a roadside edge device producing violation events and sealed evidence bundles for local development and testing without physical hardware.

## What it simulates

| Component | Simulation |
|-----------|-----------|
| Radar (24 GHz K-band) | Kalman-tracked speed with measurement noise, TWS tracks |
| Plate camera (global shutter) | 20 fps burst, plate read confidence, normalization |
| Driver camera (940 nm IR) | Face detection, quality scoring, reason codes (helmet/tint/occluded/etc.) |
| Dual verification | Doppler (v1) + image-plane displacement (v2) with dt ∈ [200, 250] ms gate |
| Edge sealing | SHA-256 + Merkle tree + Ed25519 device signature (Phase 1 seal) |
| Event metadata | ViolationEvent v1.3 per SYSTEM_PLAN.md §8.1 |

## Quick start

```bash
# Install dependencies
pip install -r simulator/requirements.txt

# Run a 60-second simulation (~1000 vehicles/hour)
cd "C:/Users/Administrator/Desktop/side project dump/traffic-enforcement-system"
python -m simulator.edge_simulator.simulator --duration 60 --max-violations 5

# Run with output to JSONL
python -m simulator.edge_simulator.simulator --duration 120 --output results.jsonl
```

## Output

Each sealed run produces:
- `bundle` — sealed evidence manifest (merkle root, device signature, artifact hashes)
- `event_metadata` — ViolationEvent v1.3 with trust block (for transport only)
- `trigger` — violation trigger details (speed, limit, measurements)
- `v2_result` — dual verification result (agreement gate pass/fail)

## Configuration

Edit `simulator/edge_simulator/config.yaml` to adjust:
- Speed limit, tolerance, violation incidence
- Vehicle class distribution and plate formats
- Camera burst settings (fps, duration)
- Dual verification gates (dt window, agreement threshold)
- Ingest API endpoint (for sending bundles to core platform)

## Pipeline flow

```
Vehicle generated
    │
    ▼
Radar tracking (3 measurements, 100ms apart)
    │
    ├─▶ Below speed gate → discarded
    │
    ▼
Speed gate triggered (≥3 consecutive above limit+tolerance)
    │
    ▼
Camera bursts: plate (20fps) + driver (8fps IR)
    │
    ▼
Dual verification: |v1 - v2| ≤ max(2 km/h, 3%), dt ∈ [200, 250] ms
    │
    ├─▶ Agreement fail → discarded
    │
    ▼
Edge seal: Merkle tree + Ed25519 device signature
    │
    ▼
Sealed bundle → ready for Ingest API (POST /v1/bundles)
```

## Discard taxonomy (K2b)

Matches SYSTEM_PLAN.md §5.2:
- `below_gate` — speed below limit + tolerance
- `insufficient_consecutive_N` — fewer than 3 consecutive measurements above gate
- `dual_verification_fail` — v1/v2 agreement outside gate
- `dt_out_of_window` — frame pair spacing outside [200, 250] ms
- `track_outside_window` — vehicle outside surveyed mark window

## Requirements

- Python 3.10+
- PyYAML
- cryptography (for Ed25519 signing; falls back to simulation mode if missing)

## Next steps

- Connect to core Ingest API: send sealed bundles via `POST /v1/bundles`
- Add store-and-forward buffer for offline simulation
- Add TSA token simulation (RFC 3161) for Phase 2 core completion
- Add vehicle registry lookup simulation for owner resolution