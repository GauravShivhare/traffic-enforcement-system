# SpeedGuard — Automated Speed Enforcement & Driver Identification Platform

A comprehensive, court-admissible automated speed enforcement system for traffic police. Built with evidence integrity, privacy by design, and legal compliance as first-class concerns.

## Overview

**SpeedGuard** is an end-to-end platform that detects speeding violations, captures evidentiary-grade evidence (license plate + driver photo), seals it into cryptographically signed bundles, and routes cases through a deterministic multi-agent pipeline ending in **mandatory human adjudication** before any notice is issued.

### Key Capabilities

- **Dual independent speed verification** — Doppler radar + image-plane displacement (plate centroid tracking) with ±3 cm/frame error budget
- **Court-admissible evidence chain** — Per-artifact SHA-256 (JCS canonicalization) → Merkle tree → device Ed25519 signature → dual accredited RFC 3161 timestamps + HSM countersignature binding HSM clock + ledger sequence → hash-chained ledger heads receipted by separate-legal-entity witness service
- **Multi-agent core platform** — 12 specialist agents over deterministic Kafka bus (A0 deterministic, A1 ML behind thresholds, A2 LLM advisory, H human)
- **§136A owner-response flow** — Notice to registered owner → authenticated portal (OTP/DigiLocker) → owner furnishes driver identity with signed declaration → mandatory 1:1 face corroboration (where enabled) → driver notice
- **Privacy by design** — Non-violation frames destroyed in <1s; biometric processing disabled by default; third parties masked in derived renditions only; sealed originals stay pristine; retention anchored to limitation law with quorum-safe cryptographic erasure
- **Measurable SLAs** — Seal ≤60s; review ≤4h p95; adjudication ≤24h p95 (business-day clock); owner intimation ≤72h p95

## Architecture

```
Edge Layer (per site)          Core Platform (K8s, multi-AZ)
┌─────────────────────┐         ┌─────────────────────────────┐
│ Radar / LiDAR       │         │ Kafka core bus (48/24 parts)  │
│ Plate camera + IR   │────────▶│ Ingest API (mTLS, paired POST)│
│ Driver camera 940nm │  paired │ 12 Specialist Agents          │
│ Edge AI (Orin NX)   │  POSTs  │ PostgreSQL + WORM Object Store│
│ GNSS PPS + PTP      │         │ Custody Ledger (chained heads)│
│ Encrypted buffer    │         │ Evidence-Witness Service      │
└─────────────────────┘         └─────────────────────────────┘
                                        │
                    ┌───────────────────┼───────────────────┐
                    ▼                   ▼                   ▼
              Officer UI          Public Portal          Court Export
              (watermarked)       (auth-gated)           (sealed bundle +
                                                                   receipted heads +
                                                                   §63 Schedule cert)
```

### Agent Roster (12 agents)

| # | Agent | Layer | Autonomy | HITL Boundary |
|---|-------|-------|----------|---------------|
| 1 | Violation Detection | Edge | A0 | None |
| 2 | Plate Recognition (ANPR) | Edge | A1 | Low-conf → human QC |
| 3 | Driver Capture | Edge | A1 | No face → owner liability |
| 4 | Evidence Integrity | Edge+Core | A0 | Every access → ledger |
| 5 | Vehicle & Owner Resolution | Core | A0/A3 | Registry conflict → manual |
| 6 | Driver Identification | Core | A1 | **Corroboration failure → mandatory re-review** |
| 7 | Fraud & Anomaly | Core | A1 | Flagged → elevated review |
| 8 | Adjudication Copilot | Core | A2 | **Human approves every notice** |
| 9 | Notification & Payments | Core | A3 | Undeliverable → queue |
| 10 | Appeals & Dispute | Core | A2 | Human appeals officer |
| 11 | Fleet Health & Calibration | Edge+Core | A3 | Auto-suspend on failure |
| 12 | Analytics & Model Lifecycle | Core | A3 | MLOps approval + shadow eval |

## Evidence Integrity (The Trust Chain)

1. **Phase 1 — Edge Seal (offline-safe)**
   - All artifacts hashed with SHA-256 over byte-exact JCS (RFC 8785)
   - Case Merkle tree → `merkleRoot`
   - Device signature over `(bundleId, merkleRoot, deviceCertSerial, firmwareVersion, configHash, monotonicCounter)` — **no TSA token at edge**

2. **Phase 2 — Core Completion at Ingest (online)**
   - Core fetches **two accredited RFC 3161 TSA tokens** over `merkleRoot` (both mandated)
   - Core writes **ledger ingest record** with HSM countersignature binding: `deviceSignature + merkleRoot + tsToken1 + tsToken2 + manifestHash + ingestTime + hsmInternalTime + ledgerSeq`
   - HSM binds its own clock + ledger sequence — compromised ingest service cannot backdate or swap tokens

3. **Verification Surfaces**
   - Chained daily heads + hourly checkpoints → witness service (separate legal entity) receipts heads
   - CT-style transparency log publication; fork alarm on duplicate `(ledgerLength, headType)`
   - Offline open-source verifier (cosign-signed) validates against receipted head chain

## Legal & Privacy Compliance (India Default)

- **MVA §183** (speeding — driver) + **§136A** (notice-to-owner with defence) + **§133** (owner info duty) + **§200** (compounding)
- **BSA 2023 §63** — two-part Schedule certificate (Part A: person in charge; Part B: expert) — **condition precedent per *Pooranmal* (2026)**
- **DPDP Act 2023** — §7 legitimate uses / §17(2) notification-dependent; rights §§11–14 honored notwithstanding; SDF assessment mandatory
- **Legal Metrology** — type-approval at procurement; periodic verification; auto-suspend on lapsed verification
- **CERT-In** — 6h incident reporting; 180-day in-India logs; NTP for ICT systems

### Biometric Policy
- **Disabled by default** (capture-only)
- Where enabled: **1:1 corroboration mandatory** on every `IDENTITY_FURNISHED` (FAR ≤0.1%, TAR ≥99%)
- **Failure → `IDENTITY_CORROBORATION_FAILED` branch** — case falls back to owner-liability path; uncorroborated driver notice **never sent**
- 1:N search only via 5 statute gates (express basis + DPIA + SOP + candidate-set logging + monthly bias audit)

## Deployment Phases

| Phase | Duration | Scope | Go/No-Go Gates |
|-------|----------|-------|----------------|
| P−1 | M−3→M0 | Site acquisition & enablement | Permissions, signage audit |
| P−1b | M0→M9 | Continuous acquisition lane | ≥3 sites by M3, ≥10 by M6, **≥33 by M9** (×1.3 gate) |
| P0 | M0→M3 | Lab & bench | ANPR ≥98%, dual-verification <0.5% FP, verifier passes court export, JCS frozen |
| P1 | M3→M6 | Pilot shadow (2 sites, 1% incidence, no fines) | ≥30k violations observed; K1–K5 + K2b/K2c/K3 met; §63 cert passes; verifier audit |
| P2 | M6→M9 | Limited go-live (notices live) | Payment + authenticated owner-response; K14 <8%; zero integrity failures |
| P3 | M9→M18 | Corridor scale (25 sites) | K10 taxonomy; K12 −30%; K14 <5% |
| P4 | M18+ | Advanced (point-to-point, red-light, mobile) | Separate DPIA + statute confirmation |

## Key Metrics (Normative)

| Metric | Target |
|--------|--------|
| K1 Plate read accuracy | ≥98% |
| K2 Verified → sealed | ≥95% |
| **K2b Verification-passage** | **≥85% per site** (full discard taxonomy) |
| K2c ANPR passage | ≥96% (visible loss row: 2–4% `plate.unreadable`) |
| **K3 Adjudication-yield** | **≥85% per site** (P1 exit metric, closed funnel) |
| K4 Driver photo usable (cars/LMV) | ≥90% |
| K5 Driver photo usable (2W) | ≥45% (owner-liability primary) |
| K7 False-positive rate | <0.5% |
| K8 Evidence integrity failures | **0** (daily O(N) check + 5% media rotation) |
| K9a Detected → owner intimation | ≤72h p95 |
| K10 Site unplanned downtime | ≤0.5%/month |
| K10b Core platform availability | ≤0.1%/month (≥99.9%) |
| K12 Corridor violation reduction | −30% in 6 months |

## Repository Structure

```
traffic-enforcement-system/
├── SYSTEM_PLAN.md          # Complete system specification (v4.1, score 96.0/100)
├── README.md               # This file
└── loop/                   # Quality loop artifacts (attempts 1–4)
    ├── attempt-*-findings-rev-arch.md
    ├── attempt-*-findings-rev-legal.md
    ├── attempt-*-findings-rev-ops.md
    ├── attempt-*-findings-rev-sec.md
    ├── attempt-*-scorecard.md
    └── loop-log.md
```

## Quality Assurance

This specification underwent a **4-attempt quality loop** with specialist reviews (Architecture, Legal & Privacy, Operations, Security & Evidence) against a 100-point rubric:

| Attempt | Score | Status |
|---------|-------|--------|
| 1 | 84 | — |
| 2 | 89 | — |
| 3 | 93 | — |
| **4** | **96.0** | **Exit condition (≥95) met** |

All findings traced in `loop/` and Appendix I.

## License

Proprietary — SpeedGuard platform specification. Not for production use without full legal, security, and operational review.

---

**Document version:** v4.1 (post-exit polish)  
**Primary jurisdiction:** India (configurable via jurisdiction packs)  
**Status:** Quality loop closed — ready for P0 bench validation