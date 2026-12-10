# SpeedGuard — Automated Speed Enforcement & Driver Identification Platform
### Comprehensive System Plan — Attempt 4 (Loop version v4, supersedes v3)
**Document owner:** CTO / System Planning · **Status:** **Quality loop closed — 96.0/100 at Attempt 4 of 5 (exit condition ≥ 95 met)**; this file is v4.1 (post-exit polish; score applies to v4) · **Primary jurisdiction reference:** India (configurable) · **Numeric conventions:** single source of truth = Appendix D; rounding = 3 significant figures · **Change traceability:** §Appendix I

---

## 1. Executive Summary

**SpeedGuard** is an end-to-end automated speed-enforcement platform for traffic police. When a vehicle exceeds the posted limit, roadside edge devices (a) verify the violation with **two independent speed measurements**, (b) capture high-resolution images of the license plate and read it with on-device ANPR, (c) capture photographs of the driver using an infrared flash camera, and (d) seal everything into a cryptographically signed evidence bundle. Core services complete the trust chain at ingest — accredited trusted timestamps, an **HSM countersignature binding its own clock and a ledger sequence number**, and daily **hash-chained ledger heads receipted by an independently operated witness service** — so that any bundle can be verified offline against anchors the operator does not control. A deterministic event pipeline routes evidence through a **multi-agent core platform** that resolves the registered owner, runs the statutory **§136A notice-to-owner → owner-furnishes-driver-identity** flow (with mandatory corroboration where enabled and authenticated owner responses), prepares case files for **mandatory human adjudication** — no fine is issued without human approval, and v1 contains no exception — issues notices, collects payments, manages appeals, and feeds analytics and model retraining.

**Design pillars**

1. **Court-admissible evidence first.** Per-artifact hashing (byte-exact JCS canonicalization) → case Merkle tree → device signature (Ed25519, secure element) → **core-side dual accredited TSA + HSM countersignature at ingest** (ledger ingest record, never inside the sealed manifest) → **chained, TSA'd ledger heads receipted by a separate-legal-entity witness** → WORM compliance-mode storage → erasure exclusively via per-case key destruction under a quorum-safe escrow runbook → offline signed verifier validating against the receipted head chain.
2. **Multi-agent, event-driven core.** Twelve specialist agents over a deterministic core Kafka bus (edge topics are edge-internal). ML inference (A1) behind deterministic audited thresholds; LLMs assist (A2), advisory only. **No ML or LLM decides guilt; deterministic algorithms make factual determinations within engineered error bounds; humans make all legal determinations.**
3. **Privacy by design.** Non-violation frames destroyed in milliseconds, never transmitted; **biometric processing disabled by default**; where enabled, mandatory 1:1 corroboration with a defined failure branch — 1:N solely via five statute gates (§10.5); retention anchored to limitation law with quorum-safe per-case cryptographic erasure; **third parties masked in derived renditions only — sealed originals stay pristine**; DPIA, layered notice, DSAR and grievance workflows; jurisdiction packs.
4. **Field realism, honestly quantified.** One volume model (Appendix D) drives capacity, staffing (with an explicitly applied coverage factor), load testing, and cost. KPIs are per vehicle class with a **closed funnel** (K2b verification-passage, ANPR-passage, K3 adjudication-yield) so procurement, staffing, and legal posture rest on achievable numbers.
5. **Measurable outcomes.** Clock chain: seal ≤ 60 s; review ≤ 4 h p95; adjudication ≤ 24 h p95 on the business-day clock (5-working-day p99 backstop absorbs weekend intake); owner intimation ≤ 72 h p95; driver notice within the pack's statutory window.

---

## 2. Scope, Users & Success Metrics

### 2.1 In scope
Fixed roadside sites (1–4 lanes/site); posted-limit speeding enforcement (fixed, variable, school-zone); plate capture/ANPR; driver photo capture; evidence and case management incl. the §136A owner-response flow; adjudication; notices, payments, appeals; analytics; fleet health; integrations (vehicle/license registries, e-challan/court, payments, notification vendors, evidence-witness service); public portal (evidence viewing, payment, **authenticated** owner response, contest).

### 2.2 Out of scope (v1)
Mobile/in-vehicle units, point-to-point average speed, red-light enforcement (§16 roadmap, shared platform), in-house vehicle registry.

### 2.3 Users & personas
Back-office reviewer · adjudicator/supervising officer · field technician · motorist (owner **and** driver roles) · police leadership/city planner · court/public prosecutor · DPO · **evidence-witness operator (FSL-class partner)**.

### 2.4 Success metrics — SLA clock chain & closed capture funnel (normative)

**Clock chain:** `detected → sealed (≤ 60 s online) → review ≤ 4 h p95 → adjudication ≤ 24 h p95 (business-day clock; p99 5-working-day backstop absorbs weekend intake) → owner intimation ≤ 72 h p95 (K9a) → driver notice within pack statutory window (K9b)`. Outage-declared cohorts measured separately (K9c).

| # | Metric | Target | Measured by |
|---|---|---|---|
| K1 | Plate read accuracy (full string, all classes) | ≥ 98 % | Monthly ground-truth sampling (§13.5) |
| K2 | Capture funnel — verified trigger → sealed bundle | ≥ 95 % | Edge telemetry |
| **K2b** | **Verification-passage — speed-gate trigger → verified trigger** | ≥ 85 % per site; **full discard taxonomy**: dual-verification-fail / ambiguity / wrong.direction / emergency-suppression / visibility-suspension (shares published monthly; daily aggregated histograms via the `site.telemetry` heartbeat upload, no images, ≥ 13 months) | Edge discard telemetry (§5.2) |
| K2c | **ANPR passage — sealed → case.created** | ≥ 96 % (loss = `plate.unreadable`, 2–4 % measured; visible-loss row in App. D) | Case pipeline |
| K3 | **Adjudication-yield — case.created → approved** (denominator = **case.created**, closed funnel) | ≥ 85 % per site (P1 exit metric) | Case pipeline |
| K4 | Driver photo — usable face, cars/LMV | ≥ 90 % | Capture telemetry per class |
| K5 | Driver photo — usable face, two-wheelers | ≥ 45 %; owner-liability primary for 2W | Capture telemetry per class |
| K6 | Driver photo — usable face, buses/trucks | ≥ 80 % where the high-mount camera is fitted (P2+); informational at P1 | Capture telemetry per class |
| K7 | False-positive rate (approved later CANCELLED invalid) | < 0.5 % | Adjudicator rejections + external audit |
| K8 | Evidence integrity failures | 0 — daily O(N) full-corpus chain check vs receipted head + storage-inventory/Object-Lock reconciliation + rotating 5 % media re-verification (denominator = live corpus; detection-latency SLO ≤ 7 days median) | §7.6 |
| K9a | Detected → owner intimation | ≤ 72 h p95 | Pipeline telemetry |
| K9b | Owner notice → driver notice | within pack statutory window (100 %) | Case lifecycle |
| K9c | Outage-declared cohorts: post-replay ingest → notice | ≤ 24 h p95 (separate reporting) | Pipeline telemetry |
| K10 | Site availability — unplanned downtime | ≤ 0.5 % of enforcement hours/month; weather + calibration + planned maintenance jointly ≤ 2 % default months, ≤ 6 % declared fog/monsoon months (corridor pack); suspension-reason telemetry audited monthly | Health agent, §15.4 |
| **K10b** | **Core platform + portal availability (new)** | unplanned downtime ≤ 0.1 %/month (≥ 99.9 %); RTO per §14.4 | APM, §15.4 taxonomy |
| K11 | Portal first-response | < 2 s p95 **at the designed spike load (250 rps, App. E)** | APM |
| K12 | Corridor violation reduction | −30 % in 6 months (drives the P3 steady-state staffing basis: 1.2 % × 0.7 = 0.84 %) | Radar statistics |
| K13 | Adjudication decision latency | ≤ 24 h p95 **business-day clock**; 5-working-day p99 backstop absorbs weekend intake | Case lifecycle |
| K14 | Court reversal + external-audit disagreement on denied appeals | < 5 % combined steady state (P2 rollout gate < 8 %) | §12.5 |

---

## 3. System Architecture Overview

### 3.1 Layered architecture

```mermaid
flowchart TB
  subgraph EDGE["Edge Layer (roadside, per site) — edge topics are edge-internal function queues"]
    R[Radar / LiDAR]
    CP[Plate camera + IR strobe]
    CD[Driver camera 940 nm IR]
    E[Edge AI unit — tracking · ANPR · quality gating · sealing]
    GN[GNSS PPS + PTP + OCXO holdover]
    S[Store-and-forward buffer<br/>encrypted, 7-day capacity]
  end
  subgraph TRANSPORT["Single authoritative edge→core path"]
    ING[Ingest API — mTLS device cert<br/>schema validation · gap-tolerant anti-replay · dedupe · nonce-challenge attestation · paired POSTs]
  end
  subgraph CORE["Core Platform (Kubernetes, multi-AZ + DR §14.4)"]
    K[Kafka core bus — deterministic topics]
    A1[Resolution & fraud agents]
    A2[Evidence & case services]
    A3[Adjudication workflow + Copilot]
    A4[Notification & payments]
    A5[Health & analytics agents]
    PG[(PostgreSQL<br/>sync standby + PITR)]
    OBJ[(Object store WORM compliance mode)]
    LED[(Custody ledger<br/>cross-region replicated body)]
    WIT[(Evidence-witness service<br/>separate legal entity — receipts heads, operates transparency log)]
  end
  subgraph CONSUMERS["Consumers"]
    OFF[Officer back-office & mobile]
    PUB[Public portal incl. authenticated owner response]
    CT[Court export / e-challan]
    AN[Dashboards]
  end
  R --> E
  CP --> E
  CD --> E
  GN --> E
  E -->|"paired POSTs: violations metadata + bundle"| ING
  S --> ING
  ING --> K
  K --> A1 & A2 & A5
  A1 --> PG
  A2 --> OBJ
  A2 --> LED
  LED -.->|"daily chained heads + witness receipts"| WIT
  K --> A3 --> A4
  A3 --> OFF
  A4 --> PUB
  A2 --> CT
  A5 --> AN
```

**Bus placement (normative):** edge topics (`violation.detected` … `bundle.captured`) are edge-internal function queues — they never leave the site. Only sealed bundles transit the Ingest API: **exactly 2 paired calls per violation** (`POST /v1/violations` metadata + `POST /v1/bundles` binary). **Pairing rule:** the metadata POST is buffered server-side keyed by `eventId` until the bundle POST completes the pair; **pair timeout 10 min → discard + edge retry** (counted in K2); a lone metadata POST never emits an event. Core Kafka topics: `evidence.sealed` onward only (§4.2); §14.2 partition sizing applies to core topics (`evidence.sealed` 48, `case.*` 24 — the vestigial `violations` partition row is removed).

**Ingest API = the single enforcement point:** mTLS device cert → Avro schema validation → **gap-tolerant anti-replay** (per-device monotonic counter accepted within W = 1,000 below the high-watermark, `eventId` dedupe as the strict idempotency key; **store-and-forward replay is oldest-first by counter; W is raised to 10,000 during declared catch-up**) → nonce-challenge attestation (§11.2) → produce to core Kafka under per-device service identity (cert → ACL mapping).

### 3.2 End-to-end violation flow (bus-mediated; no agent-to-agent calls)

```mermaid
sequenceDiagram
  participant R as Radar
  participant E as Edge AI (Agents 1-3)
  participant EV as Evidence Integrity Agent (edge)
  participant K as Core bus (via Ingest API)
  participant RES as Resolution Agent
  participant CO as Copilot
  participant HU as Reviewer → Adjudicator
  participant NO as Notification Agent
  R->>E: speed track 92 km/h (limit 60)
  E->>E: dual verification PASS (§5.2)
  E->>E: capture.plate + capture.driver (edge-internal)
  E->>EV: assemble & device-seal bundle
  EV->>K: paired POSTs → TSA ×2 + HSM countersign → evidence.sealed
  K->>RES: evidence.sealed → case.created → case.resolved
  RES->>K: RESOLVED_OWNER
  K->>HU: REVIEW_PENDING → REVIEW_VERIFIED
  K->>CO: PENDING_ADJUDICATION → case.adjudication.required
  HU->>K: case.approved (signed)
  K->>NO: OWNER_NOTICE_ISSUED (§136A notice w/ defence instruction)
  NO->>PUB: owner response window (authenticated: furnish driver identity / pay / contest)
```

### 3.3 Core design decisions

| # | Decision | Rationale |
|---|---|---|
| D1 | Deterministic core Kafka bus; edge-internal queues at the edge; paired ingest calls with server-side buffering | Evidentiary reproducibility; no partial-pair events |
| D2 | Edge AI does tracking/ANPR/quality gating; core does resolution/case logic | Bandwidth economy; verdicts where data is freshest |
| D3 | Dual independent speed measurements with plate-centroid tracking, **Δt ∈ [200, 250] ms pair rule**, and ± 3 cm per-frame error budget (§5.2) | Courts require corroboration; validated error budget |
| D4 | Separate plate camera (global shutter, strobe) and driver camera (940 nm IR) | Different optical problems |
| D5 | 940 nm IR driver capture; 850 nm fallback | Invisible, night-capable, glare-immune |
| D6 | Mandatory human adjudication (two-touch) before any notice; **no v1 exception** | Legal/ethical requirement (§10.3) |
| D7 | **Biometric processing disabled by default; where enabled, mandatory 1:1 corroboration with a defined failure branch; 1:N only via five statute gates (§10.5)** | DPDP/GDPR proportionality; wrong-person-notice protection |
| D8 | PostgreSQL + WORM compliance-mode object store + append-only custody ledger with **chained heads receipted by a separate-legal-entity witness** | Immutability without bypass modes; tamper evidence the operator cannot forge alone |
| D9 | Kafka per-stage topics, Avro schema registry, event-carried state | Versioned evolution; replayability |
| D10 | Open evidence formats + offline signed verifier validating against the **receipted** head chain | Court credibility without operator trust |
| D11 | Ingest API as single edge→core door (validation, anti-replay, dedupe, attestation, pairing) | One enforcement point; fixed 2-call budget |
| D12 | Per-case DEKs wrapped by KEKs; **WORM = compliance mode; erasure = quorum-safe DEK destruction only** | Per-case erasure without any bypassable lock mode (§10.4) |
| D13 | **Two-phase evidence binding with an explicit hash-scope rule** (trust-block-excluded canonical event; JCS) | Offline-safe by construction; sealed manifest never annotated post-hoc; no circular hash scope (§7.1) |

---

## 4. Multi-Agent Architecture (core of the design)

Twelve specialist agents; independently deployable; typed events; autonomy levels `A0` deterministic · `A1` ML behind deterministic thresholds · `A2` ML+LLM advisory · `A3` autonomous reversible non-legal action · `H` human.

### 4.1 Agent roster

| # | Agent | Layer | Trigger | Inputs → Outputs | Tech | Autonomy | HITL boundary |
|---|---|---|---|---|---|---|---|
| 1 | **Violation Detection** | Edge | Radar track state | Radar + timestamps → `violation.detected` / `track.discarded` (metadata only; **full discard taxonomy → K2b histograms**) | Kalman tracking, dual-gate math | A0 | None |
| 2 | **Plate Recognition (ANPR)** | Edge | `violation.detected` | Burst → plate crops, normalized string, confidence, class/color/make | YOLO + OCR ensemble, multi-frame vote | A1 | Low-confidence → human plate-QC queue |
| 3 | **Driver Capture** | Edge | `violation.detected` | IR burst → best-3 frames, quality vector, reasonCode | RetinaFace + quality nets | A1 | No usable face → owner-liability path |
| 4 | **Evidence Integrity** | Edge + Core | capture events | Artifacts (trust-block-excluded event metadata + signed device/calibration record included) → Merkle → **device signature (no TSA token — D13)**; core: TSA ×2 + HSM countersignature → **ledger ingest record** | SHA-256 Merkle, **JCS (RFC 8785)**, RFC 3161 ×2, Ed25519, S3 Object Lock compliance mode | A0 | Every access → ledger event |
| 5 | **Vehicle & Owner Resolution** | Core | `evidence.sealed` | Plate + site/time → owner, class, fleet/lease flags, stolen-plate check, duplicate suppression → `case.created` → `RESOLVED_OWNER` / `RESOLVED_RETRY` / `MANUAL_QUEUE` | Registry client + cache + rules | A0/A3 | Registry conflict → manual queue |
| 6 | **Driver Identification** (optional) | Core | pack-enabled | Face embedding → **mandatory 1:1 corroboration of every §136A-furnished identity** (vs owner's or furnished driver's license photo, same basis + DPIA); 1:N only via §10.5 gates → advisory | ArcFace + vector store | A1 | **Corroboration failure → `IDENTITY_CORROBORATION_FAILED` branch (§8.2) — never an uncorroborated driver notice** |
| 7 | **Fraud & Anomaly** | Core | every event | Stream + telemetry → cloned plates, impossible speed, drift, time spoof, tamper, per-site rate baselines, anomalous provisioning, geofence signals (advisory) | Rules + streaming stats | A1 | Flagged → elevated review; deviation → auto-suspend + ticket |
| 8 | **Adjudication Copilot** | Core | `case.resolved` | Case file → statute class, fine suggestion, notice draft, summary, worklist order | Statute tables + LLM | A2 | **Human approves/rejects every notice; Copilot cannot send** |
| 9 | **Notification & Payments** | Core | `case.approved` / `IDENTITY_FURNISHED` | §136A owner notices (defence instruction), driver notices, payments, dunning | Templates, gateways | A3 | Undeliverable → `NOTICE_UNDELIVERABLE` |
| 10 | **Appeals & Dispute** | Core | appeal | Evidence package, deadlines, hearing bundle | Workflow + LLM triage | A2 | Human appeals officer decides |
| 11 | **Fleet Health & Calibration** | Edge + Core | continuous | Self-tests (radar fork, mark homography, lens CV, strobe, clock) → health, calibration/**verification** due list | Time-series anomaly | A3 | Auto-suspend on failed calibration, lapsed verification, tamper |
| 12 | **Analytics & Model Lifecycle** | Core | nightly + streaming | Hotspots, trends, KPI scorecards; drift → retraining datasets | OLAP + drift monitors | A3 | MLOps approval + shadow eval |

### 4.2 Event topology (complete)

**Edge-internal (never leave the site):** `violation.detected`, `track.discarded`, `capture.plate.captured`, `capture.driver.captured`, `bundle.captured`; daily aggregated K2b histograms leave the site **only via the named `site.telemetry` heartbeat upload** (small JSON, no images; sized in §14.2).

**Core Kafka topics:** `evidence.sealed` (Ingest API, post-TSA/countersign) → Agents 5/6/7/12 · `case.created`, `case.resolved` → Agent 8, case service · `review.decided` → case service · `case.adjudication.required` → worklist + human UI · `case.approved`/`case.rejected` → Agents 9/10/12 · `owner.notice.issued`, `owner.response` (portal/API → case service), `driver.notice.issued`, `notice.failed` → case service + Agent 12 · `payment.received`/`payment.appealed` → Agents 9/10 · `appeal.opened`/`appeal.decided` → case service + 12 · `device.health`/`device.calibration`/`device.tamper` → Agents 7/12 + ops · `fraud.flagged` → worklist + ops · `analytics.rollup` · `site.telemetry` (hourly/daily heartbeat aggregates) → Agents 7/12.

**Envelope rule (normative):** edge-internal queues carry `deviceId, siteId, laneId, trackId, correlationId, schemaVersion` — no `caseId`. Core events from `evidence.sealed` carry `bundleId` + `eventId`; from `case.created` also `caseId`. Partition key: `bundleId` (evidence), `caseId` (downstream).

### 4.3 Anti-patterns avoided
No agent-to-agent RPC; no ML/LLM in detection or sealing; no autonomous fining (**no v1 exception**); no biometric processing outside §10.5; no silent model swaps; **no post-hoc annotation of sealed manifests**; **no uncorroborated driver notices**.

---

## 5. Capture Subsystem Design

### 5.1 Site hardware bill of materials (per lane; lane-count variants in Appendix C)
| Component | Specification |
|---|---|
| Speed radar | 24.125 GHz K-band, ≤ 5° azimuth beam, TWS ≥ 32 tracks, ± 1 km/h class **after cos(θ) compensation (residual ± 0.5 km/h at 5°; beam-alignment record in calibration certificate)** |
| Plate camera | 5–8 MP global shutter, exposure ≤ 1 ms, motor-varifocal 12–50 mm, white + 850 nm strobe, **burst 20 fps over ≥ 400 ms** (v2 pairs need Δt up to 250 ms) |
| Driver camera | 2–5 MP, 940 nm IR flash (850 nm fallback), polarizer, burst 5–8 frames / ~400 ms |
| Optional heavy-vehicle camera (P2+) | High-mount second driver camera (enables K6) |
| Photogrammetric reference marks | Total-station-surveyed lane marks in plate-camera FOV + homography record |
| Edge AI unit | Jetson Orin NX/AGX, secure element + TPM 2.0 (fused secure boot), IP66, active cooling, UPS (**4 × 24 V 100 Ah — Appendix C math**); buffer transport-encryption keys distinct from signing key (survive tamper zeroization, §7.5) |
| Time | GNSS PPS + PTP boundary clock, OCXO holdover < 1 ms/24 h (ICT systems separately NTP-synced per CERT-In, §7.3) |
| Comms / security / power | Dual-SIM LTE/5G private APN; tamper switches, door sensor, IMU, lens-obstruction detector, **zeroization after 2-of-3 sensor consensus or dual-authorized remote confirmation (hysteresis)**; power per Appendix C (**design 300 W continuous at 2 lanes; per-lane-count table in App. C**) |

### 5.2 Violation trigger physics
1. TWS tracking (Kalman); `trackId`, range/azimuth/radial-speed history.
2. **Speed gate:** `speed > limit + tolerance` (pack tolerance, typ. +2…+5 km/h) on ≥ 3 consecutive measurements ~100 ms apart.
3. **Dual verification (D3):** `v1` = cosine-compensated Doppler; `v2` = image-plane displacement over PTP-timed frame pairs. **v2 normative rule:** tracked feature = **plate centroid** (sub-pixel localization, plate-camera frames); pair = **two burst frames 4–5 frames apart at 20 fps → Δt ∈ [200, 250] ms (3-frame spacing = 150 ms is disallowed; the error budget is validated only on this window)**, vehicle box fully inside the surveyed mark window in both frames; homography maps image→ground displacement. **Per-frame ground-error budget ≤ ±3 cm at ≤ 80 m**; combined `v2` error ≈ 1.5–2 % — inside the agreement gate. Violation stands only if `|v1 − v2| ≤ max(2 km/h, 3 %)` and both exceed the gate. Else `track.discarded` (metadata only). **Gate feasibility at 80 m is a P0 HIL acceptance test.**
4. Camera trigger at configured range (30–80 m); bursts parallel with per-frame timestamps.
5. Emergency-vehicle suppression: beacon classifier + siren match + whitelist → logged discard (**K2b taxonomy: `emergency.suppression`**).
6. Multi-vehicle association: FOV slaved to track azimuth; > 1 vehicle in window → track's bounding-box frame; ambiguity → discard, never guess (**K2b: `ambiguity`**). Occlusion is quantified by **K2b per site (discard-reason shares)**; site-geometry criteria: ≥ 150 m clear approach, camera height 5.5–6.5 m, lane-to-beam angle ≤ 20°.
7. Wrong-direction tracks: flag-and-suppress (**K2b: `wrong.direction`**); excluded from statistics; never notated. Visibility auto-suspension (**K2b: `visibility.suspension`**) and dual-verification failure (**K2b: `dual.verification.fail`**) complete the taxonomy.

### 5.3 Environmental hardening & per-class expectations
Night: IR strobes; 940 nm unaffected by glare. Low sun: polarizer + bracketing (−2/0/+2 EV). Rain/fog: visibility sensor shrinks range gates; below threshold → logged auto-suspension (K2b `visibility.suspension`). Dirty plates: confidence gate → plate-QC queue. Tint: 940 nm + bracketing; failure → owner-liability path (`driver.unavailable`). Vehicle-class geometry: car/SUV-optimized framing; 2W (helmets) and high-seated trucks/buses yield reason codes by design — **owner-liability is the primary path for 2W/heavy** (K5/K6); high-mount camera (P2+) raises K6.

---

## 6. AI Recognition Pipeline

### 6.1 ANPR
Detect (YOLO-class, regional plates incl. `BH`, green commercial, small 2W, legacy) → rectify (corner keypoints) → read (CRNN + transformer ensemble, per-char confidence) → consensus (≥ 3 frames agree, mean char confidence ≥ 0.97, or edit-distance ≤ 1 correction under plate-font rules). Output: `plateRaw/Normalized/Confidence`, class/color/make. **Terminal handling (normative):** cases failing human plate-QC → `plate.unreadable` → **no case created; discard-with-log** (bundle retained **90 days** under a fixed short retention set at write, then DEK-destroyed per §10.4; metadata 90 days; **counted in the K2c visible-loss row of App. D**). Acceptance gate per region: ≥ 98 % full-string at FAR < 0.5 % before go-live.

### 6.2 Driver capture quality
Face detect → quality vector (pose < ±25°, blur, occlusion class, illumination, inter-ocular ≥ 60 px) → best-3 frames stored → failure taxonomy `no-face/helmet/mask/occluded/glare/tint/geometry/too-far` → identifiable → driver-ID eligible (where legal); else owner-liability primary with reason visible to adjudicator. **Third-party masking (normative, reconciled with §7.1):** incidental third parties (passengers/adjacent occupants) are masked in **all derived renditions only** — reviewer UI, portal, notices, screening copies; **sealed originals remain pristine under WORM** (any masked derivative is a new artifact with its own hash; masking provenance recorded per `renditionId`). Mailed/SMS notices carry plate crops and links only; driver imagery exclusively via auth-gated watermarked portal renditions (§12.4). Per-class funnel K4–K6 monthly.

### 6.3 Driver identification (jurisdiction-gated)
**Default: capture-only (biometric processing disabled).** Where a pack enables it: **1:1 corroboration is mandatory on every IDENTITY_FURNISHED** — captured face vs the license photo of the resolved owner or the furnished named driver (same legal basis + DPIA) at FAR ≤ 0.1 %, TAR ≥ 99 %. **Failure → `IDENTITY_CORROBORATION_FAILED` state (§8.2): the case falls back to the owner-liability path or returns to review — an uncorroborated driver notice is never sent.** 1:N corpus search only via §10.5's five gates. Face-ID enabled → monthly demographic-parity bias report to the ethics committee.

### 6.4 Model operations
TensorRT engines; signed artifacts; per-site pinned versions; signed-container OTA with rollback; load-time signature verification inside the edge trust boundary (§11.2); every decision carries `modelId/modelVersion/inputHash/output/confidence` (reproducible per case).

---

## 7. Evidence Integrity & Chain of Custody

### 7.1 Two-phase sealing & binding (D13 — normative)
**Canonicalization (P0 deliverable):** all hashed JSON artifacts use **byte-exact JCS (RFC 8785)**; the canonicalizer version is recorded in the manifest.
**Hash-scope rule (normative):** the **event-metadata artifact is the canonical event JSON with the `evidence` trust block excluded** (`evidence` carries `bundleId/merkleRoot/deviceSignature`, which cannot exist before hashing; the trust block is re-attached post-seal for transport only — the sealed, hashed artifact remains the trust-block-excluded form). The **signed device/calibration record (`c01`)** is a separate artifact **device-signed (Ed25519) over its JCS-canonical body plus `deviceCertSerial`** — the verifier validates that signature and cross-checks the record against the manifest `deviceRecord`; its values (`calibrationCertId`, `verificationDue`, `verificationResult`, attestation digest) are mirrored into `deviceRecord`.
**Phase 1 — edge seal (offline-safe):** per-artifact SHA-256 over **all** artifacts — plate images (`d*`), driver images (`f*`), radar track (`r*`), **trust-block-excluded event metadata (`e01`)**, **signed device/calibration record (`c01`)** → case Merkle tree → `merkleRoot` → **device signature over `(bundleId, merkleRoot, deviceCertSerial, firmwareVersion, configHash, monotonicCounter)`** (no TSA token — none exists yet). The sealed **manifest** = artifact list + Merkle proofs + device signature + deviceRecord + algorithm identifiers. The manifest is immutable after sealing: **no core-side trust products ever appear inside it.**
**Phase 2 — core completion at ingest (online immediately; at drain for store-and-forward):**
1. Core fetches **two accredited-RFC 3161 TSA tokens over `merkleRoot` (TSA-1 and TSA-2 — both mandated; both-or-queue per §7.4)**.
2. Core writes the **ledger ingest record**: `{bundleId, merkleRoot, manifestHash (canonical full-manifest hash), deviceSignature, tsToken1, tsToken2, ingestTime, ledgerSeq, hsmCountersignature}` where **`hsmCountersignature = Sig_HSM(deviceSignature, merkleRoot, tsToken1, tsToken2, manifestHash, ingestTime, hsmInternalTime, ledgerSeq)`** — the HSM binds **its own clock, the ledger sequence number, both TSA tokens, and the full manifest hash**, so a compromised ingest service cannot backdate, swap a token, or alter any sealed byte.
3. The ingest record is the ledger's anchor row, written **before** `case.created` via the **atomic append protocol (§7.6)**.
**Deferred-timestamp admissibility rule:** verifier and adjudication UI flag bundles with `min(tsTime) − eventTime > pack threshold (default 24 h)` as `deferred.timestamp` → **counter-gap analysis (§7.6)** → elevated review dispositions. A store-and-forward bundle fabricated during an outage therefore cannot pass unnoticed **or unresolved**.

### 7.2 Verification surfaces (court-credible)
- **Court export = bundle (sealed manifest) + ledger ingest record + Merkle/inclusion proofs + chained signed ledger heads + latest witness receipt + verification report + calibration/verification records + attestation digests + model/software attestations + §63 Schedule certificate (App. F).**
- **Chained heads:** `head_i = Sig_anchor(H(head_{i−1}) ‖ ledgerLength ‖ dayDigest)` + dual RFC 3161 tokens, produced daily; **hourly chained checkpoints** (§7.6).
- **Evidence-witness service (separate legal entity — default FSL/Legal-Metrology MoU):** the witness **operates the transparency log and issues a receipt per head**: `receipt_j = Sig_witness(headDigest_i, ledgerLength, receiptSeq_j, receiptTime)` with strictly increasing `receiptSeq`. The mirror holds heads + receipts + day digests (MBs/yr).
- **Publication:** the receipted head chain is published via the **trust-anchor channel** (device root CA, TSA certs, revocation records, anchor public key, head chain + receipts) as a CT-style transparency log. **Fork alarm: two witnessed heads for the same `ledgerLength` (or a receipt-chain discontinuity) → SEV-1.**
- **Public verifier:** offline open-source CLI, reproducibly built, cosign-signed with published checksums; **verifier steps (all offline-sufficient):** (1) validate bundle + ingest-record join (**assert manifest bytes == the ingest record's `manifestHash`**; WORM byte-equality is verified server-side daily, §7.6), (2) inclusion proof vs the receipted head chain with consistency proofs across head versions, (3) witness-receipt chain validation, (4) temporal monotonicity incl. min/max token times + `deferred.timestamp` flag, (5) calibration fields vs signed anchored calibration chain, (6) device cert chain + governed revocation effective-time. Third-party audit of verifier + channel **before P1 exit**.
- **Fraud rules (SEV-1):** any alternative root for an existing `bundleId`; any duplicate anchor for the same `bundleId`; any `(merkleRoot, deviceSignature)` anchored under a different `bundleId`; any head-chain discontinuity vs the published receipted chain; ledger-head mismatch vs the witness mirror; **witness-receipt fork (duplicate `(ledgerLength, headType)` excluding declared re-anchor epochs, §7.4)**.
- Daily assurance: §7.6.

### 7.3 Time integrity (dual time architecture)
Enforcement clock: GNSS-disciplined PTP + OCXO holdover; heartbeats record offset/source/holdover **plus the current signing counter (§7.5)**; `time.degraded` → adjudicator review. ICT/security systems: NTP to designated NPL/NIC servers (CERT-In Direction 6) — separate documented stream. Verifier checks `min(tsTime) ≥ eventTime`, `ingestTime ≥ max(tsTime)`, and HSM internal-time consistency.

### 7.4 Offline sealing, TSA policy & long-term validation
- **Offline profile:** Phase-1 seal at edge (device signature + monotonic counter); on reconnect the Ingest API completes Phase 2 (TSA ×2 + HSM countersign) exactly as online. No case leaves `PENDING_ADJUDICATION` without both accredited tokens.
- **Both-or-queue:** if either accredited TSA is unreachable, the case queues with `tsa.deferred` (K9c-style clock from token availability; §136A windows computed from token availability, documented in the pack). **Late token arrival never mutates an appended record — it is appended as a linked, typed `ingest-record.supplement` (chained to its parent record).**
- **TSA-compromise playbook (new):** detection (contradictory/duplicate tokens, verifier alarms) → revoke the TSA trust anchor in the signed trust-anchor channel (**governed effective-time revocation, §7.5 — historical tokens predating the effective time remain valid via the cert archive**) → **re-token pending cases under the pack's fallback accredited TSA** → re-anchor heads (both TSAs + witness receipts) **as a declared re-anchor epoch — a distinct head `type` chained via `ingest-record.supplement`-style links, so the §7.2 fork alarm (keyed on duplicate `(ledgerLength, headType)`) never fires for a legitimate re-anchor and a real fork cannot masquerade as one** → K9c clock runs from re-token availability → incident per §15.3.
- **Overflow > 7 days outage:** sealed bundles never overwritten; unsealed buffers age out oldest-first (logged `degraded-storage`, ops alert). Capacity sized for 7 days (App. E).
- **LTV + crypto-agility:** annual re-timestamping of ledger heads; **archive of all CA/TSA/device/anchor certificates (incl. expired)**; verifier validates expired-cert chains from the archive. **Algorithm registry (normative):** Ed25519 (signatures), SHA-256 (hashes), AES-256-GCM (encryption), RSA/ECDSA (CA chains); **migration:** during any algorithm transition the manifest and head chain carry **dual hashes/dual signatures** (old + new) for one migration window; annual cryptographic review; the canonicalizer version participates in `manifestHash`.

### 7.5 Device key lifecycle, revocation & tamper response
- **Enrollment/revocation ceremonies:** 4-eyes, TPM-EK-verified, ledger events.
- **Revocation effective-time (governed):** default effective time = the ceremony's ledger timestamp; deviations require dual authorization, are bounded by a ≤ 24 h grace window, and **both times appear in verifier output**. Verifier rule: signature valid if evidence (TSA time / counter position) predates effective revocation. **The same governed effective-time semantics extend to TSA, CA, and anchor-key certificates — blanket revocation never invalidates historical tokens (§7.4 playbook).**
- **Counter watermark (normative):** every heartbeat **reports the device's current signing counter**; tamper/revocation ledger events record the **last-attested counter watermark**. **Admission rule for any post-incident bundle: `bundle counter ≤ watermark` → admitted (flagged for review); `> watermark` → SEV-1 (signed after the incident); within heartbeat granularity → `deferred.review`.**
- **Site binding:** the cryptographic control is cert↔siteId binding at enrollment; geofence/kinematics are advisory fraud signals (Agent 7). Relocation/re-enrollment path defined.
- **Tamper response:** hysteresis (2-of-3 sensor consensus **or dual-authorized remote confirmation** — remote zeroization is dual-authorized and ledger-logged so a compromised core cannot silently brick a fleet) → signing-key zeroization + auto-quarantine + revocation. **Buffer transport-encryption keys are distinct from signing keys**, so queued sealed bundles remain readable after zeroization.

### 7.6 Integrity assurance, append protocol & counter-gap analysis
- **Atomic append protocol (normative, two-phase):** (i) reserve the ledger sequence and persist the pending record; (ii) append. A crash between phases leaves a burned sequence — the recovery writer emits a typed **`seq.gap` marker** for it, reconciled by the next head's `dayDigest` and **not** a SEV-1 by itself; an unexplained gap after head commit **is** SEV-1.
- **Hourly witness checkpoints:** chained hourly checkpoint receipts pushed to the witness, shrinking the intra-day externally-unanchored window from ≤ 24 h to ≤ 1 h; **honest residual (App. B):** between checkpoints, a full-core compromise can append chain-consistent records detectable only at the next checkpoint/O(N) check — stated, monitored, and bounded.
- **Daily O(N) check:** recompute the ledger hash chain from the entry store vs the receipted head + **storage-inventory/Object-Lock reconciliation incl. WORM byte-equality of sealed manifests (server-side; the offline verifier's `manifestHash` check is its offline counterpart)**; rotating 5 % media re-verification (denominator = live corpus) + 100 % of contested bundles.
- **Counter-gap analysis (normative, for `deferred.timestamp` and `deferred.review` cohorts):** per-device ingested counter sequence + heartbeat counter telemetry vs the flagged bundle's counter position — (a) counter continuous and inside the declared outage window → **cleared** (documented disposition); (b) counter discontinuity or out-of-window → **elevated review → SEV-1**; (c) `deferred.review` bundles (counter within heartbeat granularity, §7.5) enter this same analysis — counter-continuous → cleared, discontinuous → SEV-1. Dispositions recorded in the case file; the deferred cohort path is staffed (§13.2).
- **Detection-latency SLO:** median ≤ 7 days for cold-bundle tampering at design corpus; K8 measured on the O(N) check + sampled media verification.

---

## 8. Data Schemas & Public APIs

### 8.1 Canonical `ViolationEvent` (v1.3; artifact-id namespaces: `d*` plate, `f*` driver, `r*` radar, `e01` event metadata, `c01` device record)
```json
{
  "schemaVersion": "1.3",
  "eventId": "uuid", "deviceId": "SG-EDGE-014",
  "siteId": "SG-BLR-014", "laneId": 2, "direction": "APPROACHING",
  "timestampUtc": "2026-12-09T12:03:44.512Z",
  "enforcement": {
    "limitKph": 60, "toleranceKph": 3, "measuredKph": 92.4,
    "dopplerKph": 92.4, "distanceTimeKph": 91.6, "agreementOk": true,
    "trackId": "t-2211", "measurements": 3, "rangeM": 47.2,
    "v2FramePair": {"fA": "d07", "fB": "d11", "dtMs": 200, "trackedFeature": "plate-centroid"}
  },
  "vehicle": { "plateRaw": "KA01AB1234", "plateNormalized": "KA01AB1234", "plateConfidence": 0.994,
               "vehicleClass": "LMV", "color": "WHITE", "makeHint": "MARUTI" },
  "driver": { "status": "CAPTURED", "qualityScore": 0.87, "reasonCode": null, "frames": ["f01","f02","f03"] },
  "evidence": {
    "bundleId": "uuid", "merkleRoot": "hex",
    "deviceSignature": "ed25519:…",
    "deviceManifest": { "deviceCertSerial": "…", "firmwareVersion": "fw-2.4.1", "configHash": "hex", "monotonicCounter": 118342 },
    "calibrationCertId": "CAL-2026-0431", "verificationDue": "2027-03-31", "verificationResult": "PASS"
  },
  "geo": { "lat": 12.9716, "lon": 77.5946, "headingDeg": 274 },
  "clock": { "source": "PTP_GNSS", "offsetNs": 4200, "holdover": false },
  "modelVersions": { "anpr": "anpr-in-2.3.1", "face": "fq-1.8.0" }
}
```
**Note (normative):** `tsToken*`/`hsmCountersignature` never appear here or in the sealed manifest — they live in the ledger **ingest record** (§7.1 Phase 2). The **hashed event-metadata artifact (`e01`) is this event JSON with the `evidence` trust block excluded** (hash-scope rule); the trust block is re-attached for transport. `calibrationCertId/verificationDue/verificationResult` are mirrored into the **signed device/calibration record artifact (`c01`)**; adjudication reads them from the signed record and approval requires it.

### 8.1.1 `EvidenceBundle` manifest (normative, P0 deliverable)
```json
{
  "manifestVersion": "1.2",
  "bundleId": "uuid", "canonicalization": "JCS-RFC8785-v1",
  "artifacts": [
    {"id": "d07", "type": "image/plate", "sha256": "…", "timestampUtc": "…", "sensor": "plate-cam"},
    {"id": "d11", "type": "image/plate", "sha256": "…", "timestampUtc": "…", "sensor": "plate-cam", "role": "v2-pair"},
    {"id": "f02", "type": "image/driver", "sha256": "…", "sensor": "driver-cam", "qualityVector": {…}},   // excerpt: the manifest carries all sealed frames f01–f03
    {"id": "r01", "type": "application/json", "sha256": "…", "role": "radar-track"},
    {"id": "e01", "type": "application/json", "sha256": "…", "role": "event-metadata (trust-block-excluded)"},
    {"id": "c01", "type": "application/json", "sha256": "…", "role": "device-record", "signedBy": "device"}
  ],
  "merkle": {"root": "hex", "leaves": [{"artifact": "d07", "proof": ["hex","hex"]}]},
  "deviceSignature": {"alg": "Ed25519", "over": "(bundleId,merkleRoot,deviceCertSerial,firmwareVersion,configHash,monotonicCounter)"},
  "deviceRecord": {"calibrationCertId": "…", "verificationDue": "…", "verificationResult": "PASS",
                   "signatureTupleFields": {"deviceCertSerial": "…", "firmwareVersion": "fw-2.4.1", "configHash": "hex", "monotonicCounter": 118342},
                   "attestationPcrDigest": "hex"}
}
```
**Manifest v1.2 changes:** namespaces declared (`d/f/r/e/c`); v2 pair uses plate ids (`d07/d11`); `deviceRecord` carries the device-signature tuple fields (verifier re-derivation); canonicalization named.

### 8.2 Case lifecycle (complete; explicit state names — no wildcards)
```
DETECTED → EVIDENCE_SEALED → RESOLUTION:
   RESOLVED_OWNER ────────────────┐
   RESOLVED_RETRY ─(72 h)→ MANUAL_QUEUE → RESOLVED_OWNER   [alternatives at EVIDENCE_SEALED]
REVIEW_PENDING (reviewer verify) → REVIEW_VERIFIED | REVIEW_REJECTED → CLOSED_INVALID(reason)
REVIEW_PENDING → REVIEW_ESCALATED → SENIOR_REVIEW → REVIEW_VERIFIED | REVIEW_REJECTED
REVIEW_VERIFIED → PENDING_ADJUDICATION (holds until both accredited TSA tokens exist)
PENDING_ADJUDICATION → APPROVED | REJECTED → CLOSED_INVALID(reason)

[India default — MVA §136A flow]
APPROVED → OWNER_NOTICE_ISSUED (K9a; §136A defence instruction incl. lapse consequence) → OWNER_RESPONSE_WINDOW
   OWNER_RESPONSE_WINDOW → IDENTITY_FURNISHED            [registry-linked auth (OTP/DigiLocker) + signed owner declaration; ledger-logged]
       → [default packs (biometrics disabled): declaration-based] → DRIVER_NOTICE_ISSUED (K9b) → DRIVER_PAID | CONTESTED | DUNNING_DRIVER
       → [pack-enabled packs: 1:1 corroboration MANDATORY]
            IDENTITY_CORROBORATED → DRIVER_NOTICE_ISSUED (K9b) → DRIVER_PAID | CONTESTED | DUNNING_DRIVER
            IDENTITY_CORROBORATION_FAILED → REVIEW_PENDING (MANDATORY; human re-review + owner re-service — an owner who exercised the §136A defence is never auto-deemed liable on a system mismatch)
                 → DRIVER_NOTICE_ISSUED (on human confirmation) | OWNER_LIABLE (only after the re-service window lapses without response)
   OWNER_RESPONSE_WINDOW → OWNER_PAID → CLOSED   (owner pays during the window)
   OWNER_RESPONSE_WINDOW → CONTESTED → APPEALED (owner contests instead of furnishing)
   OWNER_RESPONSE_WINDOW → OWNER_LIABLE (window lapses) → OWNER_FINAL_NOTICE
       → OWNER_PAID | DUNNING_OWNER | CONTESTED
       → [late furnishing where State rules allow: OWNER_LIABLE → IDENTITY_FURNISHED (pack-gated)]

[direct-liability jurisdictions (pack)]
APPROVED → NOTICE_ISSUED → PAID | DUNNING

any notice state → NOTICE_UNDELIVERABLE → re-service → notice state | SERVICE_FAILED → MANUAL_QUEUE
CONTESTED → APPEALED → APPEAL_DECIDED → CLOSED | ESCALATED_COURT → COURT_DECIDED → CLOSED
any post-approval state → CANCELLED(reason) → CLOSED   [notice-recall actions execute before closure]
OWNER_PAID | DRIVER_PAID | PAID → CLOSED
DUNNING_OWNER | DUNNING_DRIVER | DUNNING → corresponding PAID state | ESCALATED_COURT
```
Transitions only via API with actor + role; every transition is a custody-ledger event; SLA clocks tracked per case (K9a/b/c, K13).

### 8.3 Public APIs (REST, OIDC, versioned `/v1`)
| API | Endpoint highlights | Auth |
|---|---|---|
| Ingest API (sole edge→core door) | `POST /v1/violations` + `POST /v1/bundles` (**paired, server-side buffered by eventId**), heartbeat + nonce-challenge attestation + **counter report** | mTLS device cert; cert→Kafka ACL mapping |
| Case API | `GET /v1/cases/{id}`, `POST /v1/cases/{id}/review`, `/adjudicate`, `/flag`, `/cancel` | OIDC + RBAC/ABAC |
| **Owner-response API** | `POST /v1/cases/{id}/owner-response` (furnish driver identity / contest / pay) — **requires registry-linked authentication (OTP to registered mobile or DigiLocker); a signed owner declaration with perjury-style wording is captured; the furnishing event is ledger-logged**; statutory deadline display | Portal token + owner authentication |
| Evidence API | `GET /v1/evidence/{bundleId}/manifest`, `/verify`, **watermarked renditions via short-lived signed URLs (never raw originals)** | OIDC + purpose binding |
| Appeals API | `POST /v1/appeals`, `GET /v1/appeals/{id}` | OIDC / portal token (≤ 30-day TTL) |
| Notification webhooks | `case.status.changed`, `owner.response.received`, `notice.issued`, `payment.received` (HMAC) | Partner credentials |
| Admin API | Device enrollment/revocation (4-eyes), **dual-authorized remote zeroization**, calibration records, retention policy, model versions | Admin + 4-eyes |
| DSAR / privacy API | `POST /v1/privacy/requests` + outcome tracking | OIDC + DPO role |

### 8.3.1 Data-minimization rule (normative)
Non-violation face frames never leave the edge; destroyed < 1 s. `track.discarded` = metadata only (aggregated K2b histograms via `site.telemetry`, ≥ 13 months; raw discard metadata 24 h). Unreadable-plate QC failures → no case; **bundle retained 90 days (short retention set at write), then DEK-destroyed**; visible in the K2c loss row. Registry lookups purpose-bound, logged; **cache TTL ≤ 7 days and ownership re-validated at OWNER_NOTICE_ISSUED** (a stale cache must never route a §136A notice to a former owner). Bulk export dual-authorized (DPO + legal). **Driver imagery only via auth-gated watermarked portal renditions; postal/SMS notices carry plate crops and links only; third parties masked in derived renditions only — sealed originals pristine (§6.2).** DSAR/deletion workflow: §10.4.

---

## 9. External Integrations

| Integration | Direction | Notes |
|---|---|---|
| Vehicle registry (Vahan-class) | Lookup | Owner name/address, class, fuel; async; cache TTL 30 days; PII minimization; **owner-authentication anchor for owner-response (OTP/DigiLocker)** |
| License registry (Sarathi-class) | Lookup (pack-enabled corroboration) + license-status checks | Court-ordered suspension flows |
| State e-challan / Parivahan | Push notices + status sync | Idempotent by challan id; daily reconciliation |
| Payment gateways | Collect | PCI-DSS SAQ-A; tokens/receipts only |
| SMS/email/postal vendors | Notices | Multi-language; delivery receipts archived |
| **Evidence-witness service (FSL/Legal-Metrology MoU)** | **Operates the transparency log; receipts heads** | Separate legal entity (§7.2) |
| Courts / prosecutors | Evidence export | §8.1.1 bundle + ingest record + receipted head chain + §63 Schedule certificate |
| 112 / BOLO feed | Inbound hotlists | Phase-3, strict access |
| City traffic-control (variable limits) | Inbound | Signed limit feed; limit-drop bursts sized in §14.2 |

**Failure policy:** registry down → `RESOLVED_RETRY` (backoff ≤ 72 h) → `MANUAL_QUEUE`; dead-letter topic + daily reconciliation; no silent drops. Witness-mirror outage → head push retries + alert; cases continue (heads catch up; gaps visible in consistency proofs).

---

## 10. Legal, Privacy & Ethical Compliance Framework

### 10.1 India reference configuration (default)
- **Statutory anchors:** **MVA §183** (speeding — driver); **§136A (2019 Amendment)** + State rules (electronic monitoring; notice-to-owner with the owner's defence — furnish driver identity within the prescribed timeframe); **§133** (owner's information duty); **§200** (compounding per State schedule). Default flow per §8.2. Pack fields: State-rule device-approval authority, owner-response window, driver-notice window, compounding basis, **late-furnishing permission**. P1 validates against one State's §136A rules.
- **BSA 2023 §63 (corrected clause map — supersedes the attempt-2 reviewer's inverted map; externally verified by the attempt-3 legal reviewer):**
  - **§63(2)(a)–(d) — the four conditions** on the computer/device: (a) regular use by a person with lawful control over the device; (b) information regularly fed in the ordinary course of activities; (c) device operating properly or, if not, not improperly affecting accuracy; (d) accurate reproducibility.
  - **§63(3) — combination:** (a) devices acting together over a period; (b)–(c) successive/networked computers deemed a single device — the combined multi-device certificate basis.
  - **§63(4) — the certificate:** identifies the electronic record, describes the manner of production, gives device particulars, complies with prescribed rules, **signed by a person occupying a responsible official position in relation to the operation of the relevant device** — **in the prescribed Schedule form (two-part: Part A person in charge + Part B expert)**.
  - **Case law (cited per specialist review; re-verify in the P1 legal opinion):** *Arjun Panditrao Khotkar* (2020) 7 SCC 1 — certificate mandatory (IEA §65B regime); *Pune Bar Association v. Union of India*, 2026 LiveLaw (SC) 551 — §63(4) + Schedule form upheld; *Pooranmal v. State of Rajasthan*, 2026 LiveLaw (SC) 227 — **certificate is a condition precedent; oral evidence cannot cure its absence**. **A SpeedGuard court export therefore always carries the two-part Schedule certificate (App. F) — a single-officer certificate is non-compliant.**
- **Legal Metrology:** voluntary adoption of the strict regime — type-approval at procurement; initial + periodic verification by NABL-accredited lab or RRSL traceable to NPL; interval in pack (default 12 months); calibration fields travel in the **signed device/calibration record artifact**; auto-suspend on lapsed verification (§15.2); adjudication requires the signed record.
- **DPDP Act 2023:** no blanket law-enforcement exemption; consent invalid here (§6); basis = **§7 legitimate uses / §17(2)** mapped per data category. **§17(2) mechanics pinned in the pack (normative):** per data category, whether invocation is **self-executing** (statutory function, §7) or **notification-dependent (§17(2) government notification — gazette reference recorded)**; **data-principal rights §§11–14 are honored notwithstanding any §17(2) invocation** (§17(2) lifts only §§5(1)(b), 6(3), 9(1), 8(2)/(3)/(6)). **Fiduciary = State police/transport authority (per pack); processors = SRE vendor, notification vendors, payment gateway, TSA/CA vendors, evidence-witness service (§8 contracts, audit rights).** **SDF (§10) assessment mandatory at P1** (India-published DPO, independent data auditor, periodic DPIAs).
- **CERT-In 2022:** ≤ 6 h incident reporting; ≥ 180-day in-India logs; Direction-6 NTP for ICT systems (§7.3). **Dual breach tracks:** CERT-In 6 h cyber report **and** DPDP §8(6) — **pinned timelines in pack.breachTimelines: Board intimation particulars ≤ 72 h; affected-principal notice without undue delay (target ≤ 72 h) per DPDP Rules 2025; responseTimelines: acknowledgement 72 h, resolution 30 days (configurable)**. One triage owner (CISO + DPO).
- **Signage & notice:** State-code enforcement boards **+ layered DPDP §5 notice** (QR → portal privacy page: itemized processing info, DPO contact, grievance routing; English + Eighth Schedule languages).

### 10.2 Jurisdiction pack (extended)
```
jurisdictionPack = {
  statute: {speedingProvision, cameraEnforcement: "§136A-class + state rules",
            ownerLiabilityDoctrine: "notice-to-owner+defence | strict owner liability | driver-only",
            compoundingSchedule, limitationBasis: "BNSS §514(1)(a) analogue (fine-only: 6 months)",
            eCertificateTemplate: {scheduleForm: "BSA two-part (Part A person-in-charge, Part B expert)",
                                   clauseMap: "conditions §63(2)(a)-(d); combination §63(3); certificate §63(4)",
                                   signerMatrix},
            deviceApprovalAuthority, ownerResponseWindow, driverNoticeWindow,
            reServiceWindowPolicy: "restart|continue (per State rules)",
            lateFurnishingPermitted: bool},
  enforcement: {tolerancePolicy, verificationRegime: {authority, interval}, signageSpec,
                suspensionEnvelope: {defaultMonthsPct: 2, declaredMonthsPct: 6}},
  dataProtection: {legalBasisMap: {category → "§7 self-executing" | "§17(2) notification + gazetteRef"},
                   rightsHonoredNotwithstanding: "§§11–14 always", fiduciary, processors[], sdfFlag, dpoContact,
                   rightsMatrix: "dpdp §§11–14 | GDPR Arts. 15–23",
                   crossBorder: {dpdpNegativeList | gdprSCC+TIA},
                   breachTimelines: {certIn6h, boardIntimation72h, principalNotice},
                   responseTimelines: {ack72h, resolve30d}, applicableRegime},
  biometricPolicy: {default: "disabled", faceIdEnabled, corroborationMandatory: true,
                    mode: "1:1"|"1:N", statuteRef, dpiaRef, sopRef, candidateSetLogging: true},
  retention: {defaultBasis: "case duration + 1 year post-closure (limitation 6 months + dispute buffer)",
              contestedBasis: "final disposition + 1 year", worstCaseEnvelopeYears: 3,
              noCaseBundleRetentionDays: 90, ledgerPseudonymization: true},
  notices: {templates by language, §136ADefenceParagraph, appealProcess, grievanceRoute},
  version: "…", signature: "…"
}
```
Versioned, signed, hot-loadable; each case records the pack version applied. **Jurisdiction onboarding = phase gate:** legal opinion + DPIA + (EU) SA consultation.

### 10.3 Ethical guardrails (normative)
1. **No fine without human adjudication (two-touch). No exception exists in v1.** A pack-level exception may be considered only in a future major version behind **all** of: documented legal opinion + ethics-committee sign-off + a named phase gate + the pack recording who adjudicates.
2. No covert capture of non-violators; no face frames retained for non-violations; no sale/sharing of personal data; no real-time biometric surveillance beyond case resolution.
3. Equity monitoring by vehicle class, corridor, time-of-day; monthly ethics-committee review.
4. Transparency: annual public report (volumes, accuracy audits, externally audited appeal outcomes, court reversal rates, privacy incidents). **KPIs are safety/quality instruments and are never revenue-linked.**
5. Proportionality: notice → appeal → court ladder; no license action for first minor offense where grace is statutory.

### 10.4 Retention, erasure & data-principal rights (quorum-safe erasure runbook — normative)
- **Retention anchored to limitation law:** for §183 (fine-only), cognizance limitation = **6 months (BNSS §514(1)(a), ex-CrPC §468(2)(a))**; default pack = **case duration + 1 year post-closure** (dispute buffer); contested = **final disposition + 1 year**; the 3-year figure is a **worst-case provisioning envelope** (App. E labels it). **No-case bundles (`plate.unreadable`): 90-day retention set at write, then DEK-destroyed (§6.1).**
- **WORM = compliance mode** (retention set conservatively at write = worst-case pack retention; extension allowed; **no bypass exists in compliance mode**) + **per-case DEK destruction**.
- **Erasure runbook (quorum-safe):** (1) verify no legal hold; (2) destroy the per-case DEK; (3) **destroy enough escrow material that no surviving combination meets the reconstruction quorum — for a 2-of-3 scheme, all live replicas and backups (including offline/DR copies) of at least 2 shares (recommended: all 3 shares, everywhere); a destruction certificate is obtained per share per replica and per backup copy** (§14.4's replicated escrow is fully covered); (4) log a signed destruction certificate to the custody ledger; (5) run the index-disposal job — **ledger entries are keyed pseudonyms (HMAC per retention tier; the tier key is destroyed at tier-wide erasure, because structured registration numbers are enumerable and unsalted hashes are re-identifiable); the residual-hash retention basis is recorded in the pack**. DEK destruction renders **all copies, including cross-region replicas, cryptographically unrecoverable**; locked-but-erased objects remain resident until their lock term lapses (App. E sizes this residency).
- **DSAR workflow:** request → identity verification → DPO decision ≤ 30 days → (a) erasure via runbook; (b) documented refusal where retention is legally required (pending prosecution/limitation) with written basis + grievance routing; (c) access/portability export. Searchable by plate (pseudonymous index). Logged.
- **Grievance redressal (DPDP §13):** separate from traffic appeals; DPO-owned; pack.responseTimelines; escalation to the Board.

### 10.5 Biometric processing policy (normative)
**Biometric processing is disabled by default (capture-only).** Where a pack enables it: **1:1 corroboration is mandatory on every IDENTITY_FURNISHED** (captured face vs resolved owner's or furnished driver's license photo, FAR-controlled), with the §8.2 failure branch. **1:N corpus search exists solely as a pack-gated exception** requiring all five gates: express statutory basis + DPIA + published SOP + candidate-set logging as personal-data access events + monthly bias audit. Absent all five, the capability is compiled out. (§6.3 and D7 harmonized.)

---

## 11. Security Architecture

### 11.1 Zero-trust posture
Per-device X.509 (TPM-bound, short-lived, auto-rotated) with cert↔siteId binding; mTLS 1.3; private APN; no inbound edge ports. Core: default-deny network policies, mesh mTLS, OIDC + RBAC/ABAC (role × jurisdiction × purpose), Vault, HSM (PKCS#11) for TSA/signing/anchor keys. OWASP ASVS L2; SAST/DAST + dependency scanning; cosign-signed images; annual pen-test; portal bug-bounty. AES-256-GCM at rest (**per-case DEK hierarchy, D12**); TLS 1.3; plate→surrogate tokenization. Insider controls: least privilege, JIT elevation, break-glass with immutable DPO+security alerts, 4-eyes policy changes, **server-side watermarked renditions on every human-facing surface (case UI, appeals, portal, screening copies); signed URLs return watermarked renditions, never raw originals; `renditionId ↔ recipient` logged as a custody event; court exports = pristine sealed artifacts with the recipient watermark on the export wrapper only — sealed-manifest bytes remain byte-identical to the WORM object, and the verifier asserts that equality**; portal anti-enumeration rate limiting; scoped ≤ 30-day tokens.

### 11.2 Edge integrity: boot & attestation (fresh, not replayable)
Fused secure boot (RoT → signed bootloader → signed kernel/OS → signed containers); TPM 2.0 measured boot into PCRs. **Every attestation report is a TPM quote over a core-provided nonce + PCR digest + report counter** (nonce at each heartbeat and ingest challenge); core verifies against **expected-PCR baselines per firmware/model version**; **heartbeats also report the current signing counter (§7.5 watermark)**. Failure policy: attestation or model-signature failure → shadow mode, SEV-2, ticket; re-attestation to resume. Queued-bundle admission: §7.5 counter-watermark rule.

### 11.3 Key lifecycle (devices and core anchors)
Devices: 4-eyes TPM-EK enrollment; short-lived certs auto-rotated; revocation per §7.5. **Anchor key (HSM): M-of-N (3-of-5) ceremony with external audit (evidence-witness present); public key published via the trust-anchor channel and deposited externally (regulator/CT log); rotation cross-signed by the predecessor; HSM binds its internal time + ledger sequence into every countersignature (§7.1).** Enrollment, revocation, rotation = ledger events.

### 11.4 Insider & fabrication threats
Counters: §7.1 anchor (HSM time + seq + both tokens + manifestHash), §7.2 duplicate-anchor and fork SEV-1 rules, 4-eyes enrollment, per-site rate baselines + provisioning-anomaly detection (Agent 7), randomized targeted-case audits (§13.5), M-of-N anchor ceremony + external anchoring (§11.3). **Honest residual (stated):** between hourly witness checkpoints, a full-core compromise can append chain-consistent records — detected at the next checkpoint/O(N) check (≤ 1 h) and bounded by the receipted head chain; §7.6 states this in the threat model.

### 11.5 Threat model
Full STRIDE per boundary + adversary-capability matrix = **Appendix B** (updated: no biometric processing by default; statute-gated 1:N under §10.5; governed revocation effective-time; intra-day append residual; counter-watermark admission).

---

## 12. Human Adjudication & Appeals Workflow

### 12.1 Roles, flow & honest throughput model
1. **Reviewer:** validates plate↔vehicle↔driver coherence, evidence completeness, speed values; `verify` / `reject` (reason-coded) / `escalate` — **REVIEW_PENDING / REVIEW_VERIFIED / REVIEW_REJECTED / REVIEW_ESCALATED → SENIOR_REVIEW states (§8.2)**. Throughput: 90 s clean-case average, 8 h shift, 75 % utilization → **220 cases per 8-h shift**; **payroll-FTE conversion ×7/5 for 7-day intake (§13.2 note — the coverage factor is applied, not merely stated)**. `plate.low-confidence` cases go to the staffed plate-QC queue (App. D; ~3 % share, 2–4 % measured).
2. **Adjudicator:** approves notice using Copilot's statute suggestion; sees tolerance, dual-speed agreement, **signed calibration/verification record** (not the editable field), clock status, fraud/quality flags. Signed decisions (OIDC + optional hardware token). **Sizing basis = REVIEW_VERIFIED volume** (review-stage rejection ≈ 2 %, stated in App. D); divisor **280 per 8-h shift** (60–90 s). Business-day K13 clock with the p99 backstop absorbing weekend intake (Monday capacity covered by the ×7/5 conversion). **P1 staffs 2–3 shadow adjudicators** under a **stratified sampling SOP** (≥ 50 % of REVIEW_VERIFIED sampled, stratified by vehicle class × speed band × capture-quality; 100 % of fraud-flagged) — K3/K7/K13 measurable at P1; decisions seed the Copilot-agreement/drift baseline (§15.5).
3. **Supervisor / quality audit:** random 10 % of reviewer decisions + 100 % of rejections ≈ **0.18 reviewer-equivalents** — staffed row (§13.2) + 40–60 s/case-equivalent line (App. D).
4. **Appeals officer:** uphold / cancel (reason-coded → K7) / forward to court. **24 per 8-h shift** (15 min/case).
5. **Court liaison:** export = sealed manifest + ledger ingest record + receipted head chain + witness receipt + verifier report + calibration/attestation records + **§63 two-part Schedule certificate (App. F)**.

### 12.2 Worklist prioritization
Fraud flags → nearing SLA breach → high-value classes → standard. Batch operations only with per-case keyboard confirm.

### 12.3 Reviewer assist controls
Auto-zoom crops, frame-by-frame player, radar-track overlay, side-by-side registry photo (where legal), one-click reason codes. All views are server-side watermarked renditions (§11.1).

### 12.4 Notices (§136A-aware)
- **Owner notice (K9a):** plate crop + violation specifics (speed, limit, tolerance, timestamp, site) + **the §136A defence instruction — furnish the driver's identity within the prescribed window via the authenticated portal (OTP/DigiLocker) or prescribed form, with the signed-declaration requirement — + payment options + appeal rights + statutory citations (§136A/§133/§200) + the lapse consequence (deemed owner liability per the §8.2 OWNER_LIABLE path)**. Postal = plate crops + links only; SMS/email = links only; **driver imagery exclusively via auth-gated watermarked portal renditions**.
- **Driver notice (K9b, after IDENTITY_CORROBORATED):** full evidence via portal; statutory window from pack.
- Languages: pack templates (India v1: English + State language; RTL-ready); QR to the layered privacy notice (§10.1).

### 12.5 Appeals & outcome integrity
Grounds taxonomy (not me / not speeding / emergency / signage-defective / evidence-defective / calibration / other); SLA 30 days; dunning frozen while open; **K14 < 5 % combined (external auditor samples denied appeals quarterly + court reversal rate)**; outcomes published annually; high reversal rate = systemic signal, not driver failure.

---

## 13. Deployment Plan & Rollout Phases

### 13.0 Phase P−1 — Site acquisition & enablement (starts M−3)
Pole/right-of-way permissions (municipal/PWD/NHAI), traffic-police NOC, utility connections, traffic-management permits; **lead times 3–6 months, started before P0**. Per-site survey checklist incl. **speed-limit signage audit (per-corridor go-live gate)**.

### 13.0b Phase P−1b — Continuous acquisition lane (M0–M9; standing ×1.3 gate)
**Gate values per boundary (normative):** ≥ 3 permitted+energized by M3 (2-site pilot × 1.3 → 2.6 → 3); ≥ 10 by M6 (P2 requirement × 1.3); **≥ 33 by M9 (25 × 1.3 = 32.5 → 33)**. Owner: deployment lead; tracked on the K10 dashboard. **The 8-site buffer fleet is costed (§17.2).**

### 13.1 Phases & gates
| Phase | Duration | Scope | Go/No-Go gates |
|---|---|---|---|
| **P0 — Lab & bench** | M0–M3 | HIL rig (motorized plates 10–150 km/h, windshield/tint samples, sun emulation, **80 m v2-gate feasibility**), core platform, verifier CLI, pack v0, §8.1.1 manifest | ANPR ≥ 98 % bench; dual-verification < 0.5 % FP; verifier passes court-format export incl. receipted-head checks; **JCS canonicalizer frozen** |
| **P1 — Pilot shadow** | M3–M6 | 2 sites, **planning incidence 1 %**, full pipeline, no fines; **2–3 shadow adjudicators + stratified sampling SOP**; weekly ground truth; **mock prosecution (corrected two-part Schedule certificate); DPIA + SDF assessment; §136A State-rules validation; verifier third-party audit** | ≥ 30 k violations observed; K1–K5 + K2b/K2c/K3 met (K6 informational); adjudicator FP < 0.5 %; §63 Schedule certificate passes; verifier audit complete; **§63 case-law citations re-verified by the P1 legal opinion (*Pune Bar Association*, *Pooranmal*)** |
| **P2 — Limited go-live** | M6–M9 | Same sites, notices enabled (§136A flow live), 100 % human review, portal | Payment + **authenticated owner-response** flows exercised; K14 < 8 %; zero integrity failures; external-audit process live |
| **P3 — Corridor scale** | M9–M18 | 25 sites (P−1b pipeline ≥ 33); BOLO; variable/school zones; P3-scale load (§14.2) | K10 taxonomy met; K12 −30 %; K14 < 5 %; runbooks proven |
| **P4 — Advanced** | M18+ | Point-to-point, red-light, mobile units, AI-assisted triage | Separate DPIA + statute confirmation per feature |

**Rollback:** per-site `shadow`/`suspended` < 1 min; global notice kill-switch (dual authorization); Kafka consumer rewind with idempotent handlers.

### 13.2 Staffing (phase-wise; payroll FTE; single-source model in App. D)
**Coverage model (normative):** divisors are **cases per 8-h shift**; payroll FTE = (daily volume ÷ divisor) × **7/5 (7-day intake) × 1.15 (annual leave, training days, attrition backfill) = ×1.61**. Column bases printed: P1 = 2 sites × 1 %; P2 = 2 sites × 2 %; P3-early = 25 sites × 2 %; P3-steady = 25 sites × 0.84 % (post-K12). Adjudicator sizing basis = **REVIEW_VERIFIED volume** (review rejection ≈ 2 %). Checksums verified per row.

| Role | P1 shadow (1 %) | P2 go-live (2 %) | P3 early (2 %) | P3 steady (0.84 % post-K12) |
|---|---|---|---|---|
| Reviewers | 5 | 9 | 115 | 48 |
| Adjudicators | **2–3 (shadow, sampled)** | 7 | 88 | 37 |
| Appeals officers | 0 | 4 | 45 | 19 |
| Plate-QC | 1 | 1 | 7 | 3 |
| Supervisor/QA audit | 1 | 1 | 10 | 4 |
| Fraud investigation | 1 | 2 | 4 | 4 |
| QA / ground-truth teams | 2 | 2 | 8 | 8 |
| Court liaison | 0 | 1 | 2 | 2 |
| Training & QA lead | 1 | 1 | 2 | 2 |
| **Total (checksum ✓)** | **13–14** | **28** | **281** | **127** |

Hiring trigger: queue depth > 1.5× daily intake for 3 consecutive days **or** K13 p95 forecast breach.

### 13.2b Hiring & training throughput (P2→P3 surge — normative)
The 28 → 281 step cannot be delivered reactively: **recruitment pipeline opens M6** (3-month lead); **trainer ratio 1:10** (≈ 12 certified trainers by M9, seconded from P1/P2 staff); **training cohorts of 25/week from M8** (2-week curriculum; parallel cohorts from M9); **contractor bridge** — certified contractor reviewers (same certification exam) cover the first 90 days of P3-early; the 281 target **phases over corridor activation** in P−1b energization order (perimeter sites first); attrition backfill ≈ 5 %/quarter via the standing pipeline. **K12 sensitivity:** a missed −30 % holds staffing at the P3-early level (≈ 281 FTE ⇒ staffing line ≈ ₹59–93 Cr/3-yr vs 23.5–37.0 — App. D).

### 13.3 Training & certification
Two-week curriculum (statutes §136A/§133/§200 + **§63 Schedule-certificate duties incl. Part A/Part B roles**, evidence handling, platform, fraud response, tamper response, privacy duties); certification exam per role; annual refresher; shift-handover checklist; field-technician module (calibration, lightning/SPD, optics cleaning).

### 13.4 Operations model & logistics
State-police back office; managed-service SRE; field contractor 4 h urban SLA; **spares 15–20 %** + 30-day RMA model + monsoon surge stock; **seasonal calendar:** pre-monsoon inspection (May), monsoon lens-cleaning SLA 3 days (7 days otherwise), fog-season conservative-mode checks (Nov–Jan north), pre-summer thermal/UPS test (Mar), **signage re-audit post-monsoon + annually**.

### 13.5 Ground-truth & audit program
Instrumented pace-vehicle runs + officer-verified plate sets; ≥ 500 samples/site/month via mobile QA teams (2-person teams per 6–8 sites → **6–8 FTE at 25 sites**, costed in §17.2); randomized targeted-case audits (§11.4); per-site acceptance before go-live + monthly.

---

## 14. Testing & Validation Strategy

### 14.1 Functional & adversarial
Contract tests (Avro), consumer-driven contracts, idempotency + replay tests. HIL: motorized plates, windshield/tint samples, sun emulation, **80 m v2-gate feasibility**. Field ground truth per §13.5. Adversarial: cloned-plate drills, replay/spoof against Ingest API, time-spoof, tamper drills, **lightning-surge survival (IEC 61000-4-5 6 kV) as P1 acceptance test**. Chaos: network blackout (7-day buffer + overflow), AZ failure, broker loss, TSA outage (deferred-token policy) **and TSA compromise (playbook §7.4)**, registry outage, **region loss (§14.4)**. Privacy: non-violation frames never persist; DSAR drills; DEK-shredding verification incl. escrow-quorum destruction. Accessibility/i18n: WCAG 2.1 AA; pack-language proofing.

### 14.2 Scale & backpressure (P3-sized from the single volume model, App. D)
- **Design point (1.2 % incidence):** ≈ 9,690 sealed/day; peak-hour ≈ 775/h (8 % of daily).
- **Load targets (with explicit headroom policy):** **sustained ingest ≥ 1,600/h** (= the 2 %-incidence worst-case peak of 1,290/h × 1.24 headroom — closes v3's 0.8 % headroom gap); **burst ≥ 3,000/h for 30 min** (signed variable-limit drop); stress validation 2× burst sustained 15 min. Units: violations/hour network-wide; daily figures in App. D.
- **Sizing:** core Kafka partitions — `evidence.sealed` 48, `case.*` 24 (the vestigial `violations` row removed; metadata calls are buffered server-side by the pairing rule); consumer groups sized to lag SLOs. **`site.telemetry` uploads: ≤ 4 KB/site/hour (negligible).** **Consumer-lag SLO: evidence/case topics < 60 s p95; alerts at 80 %.**
- **Overload policy (legally safe):** throttle order analytics → fraud → notifications; **evidence/case topics never dropped**; per-site token-bucket admission — excess flows to encrypted store-and-forward (idempotent `eventId`).
- **Yield:** occlusion/ambiguity discard validated at density (2,500 veh/h/lane); **exit metric = K2b discard-reason shares**; K3 measures human-stage yield on `case.created`.

### 14.3 Accessibility & i18n
WCAG 2.1 AA; notice templates proofed in pack languages; layered privacy notice verified.

### 14.4 Disaster recovery
| Data class | RPO | RTO | Mechanism |
|---|---|---|---|
| Evidence objects (WORM compliance mode) | ≈ 0 | 4 h | Cross-region replica (+ per-case DEK ⇒ erasure covers replicas) |
| **Custody ledger — body** | **≤ 1 min** | 1 h | Continuous cross-region append-only replication (within trust boundary) |
| Custody ledger — tamper evidence | 0 | 4 h | Daily chained heads + **hourly checkpoints → witness receipts** (separate legal entity) |
| **Key material: per-case DEK escrow + KEKs** | ≤ 1 min | 1 h | Replicated KMS + escrow-share replication (**destruction certificates per share per replica reconcile with §10.4's quorum rule**) |
| **Trust archive (CA/TSA/device/anchor certs incl. expired)** | ≤ 24 h | 4 h | Replicated archive store (§7.4 LTV) |
| Case DB (PostgreSQL) | ≤ 15 min | 1 h | Sync standby + PITR |
| Kafka | ≤ 1 min (acked) | 30 min | RF ≥ 3 (broker loss) + MirrorMaker2 cross-region (offset-export 30 s) |
| Edge sealed bundles | 0 | n/a | 7-day encrypted local buffer |
**Re-anchoring rule:** after region loss, **the first post-recovery head's `dayDigest` commits to all surviving ledger entries after the last mirrored head** (head-chain continuity preserved; no ≤ 24 h unanchored backlog). Region-loss chaos test at P2.

---

## 15. Monitoring, Maintenance & Model Lifecycle

### 15.1 Observability
OpenTelemetry; per-agent dashboards; SLOs ↔ §2.4; on-call runbooks + triage bot; consumer-lag dashboards; **K2b discard-reason dashboards per site (fed by `site.telemetry`)**.

### 15.2 Fleet health & calibration
Daily self-tests (radar fork, mark homography weekly, lens CV, strobe, clock offset, **signing-counter report**); total-station re-survey after any optic/pole change + 6-monthly pace-vehicle verification; calibration certificates with due dates; **auto-suspend on failed calibration OR lapsed periodic verification OR tamper** (immutable log).

### 15.3 Incident management
SEV matrix; **SEV-1 by default:** custody-ledger anomalies, alternative-Merkle-root, duplicate anchors, **witness-receipt fork**, head-chain discontinuity vs published chain, witness-mirror mismatch, **counter-watermark breach (post-incident signature)**, post-tamper counter activity; dual breach tracks pre-drafted (§10.1); post-incident reviews internal; CERT-In workflow pre-drafted.

### 15.4 Availability reporting (downtime taxonomy + seasonal envelope)
Unplanned / weather-suspended / calibration-or-verification-suspended / planned maintenance — reported separately (K10); joint non-unplanned allowance ≤ 2 % default months, ≤ 6 % declared fog/monsoon months (corridor pack); suspension-reason telemetry audited monthly.

### 15.5 Model lifecycle
Signed versions; shadow-evaluation gate; per-site canary; rollback; drift monitors (adjudicator-agreement rate incl. the P1 shadow baseline, capture-quality trends); retraining only from consented anonymized data; monthly bias report where face-ID enabled.

---

## 16. Additional Feature Backlog (post-v1)

Point-to-point average speed · red-light & speed-on-green · **wrong-way detection (prioritized where corridor wrong-side incidence is high; v1 baseline = §5.2.7 flag-and-suppress)** · stolen-vehicle/AMBER (BOLO) alerts · school-zone & variable-limit enforcement (burst-tested §14.2) · officer mobile app · public transparency dashboard · weather-adaptive policies. *(No pack-level adjudication exception exists in v1 — see §10.3(1).)*

---

## 17. Risks, Cost Estimates & Roadmap

### 17.1 Risk register (12)
| # | Risk | L×I | Mitigation |
|---|---|---|---|
| R1 | Legal challenge to driver-photo capture | M×H | DPIA, layered notice, masking-in-renditions-only, HITL, biometrics disabled by default (§10.5), owner-liability fallback |
| R2 | Owner-liability notices quashed | M×H | §136A/§133/§200 operationalized end-to-end (§8.2 + §12.4 + authenticated owner response); P1 State-rules validation; per-case compounding basis |
| R3 | Cloned plates | M×M | Fraud agent cross-checks + dispute workflow + analytics |
| R4 | Monsoon/visibility degradation | H×M | Weather-compensated modes, logged auto-suspension, K10 seasonal envelope |
| R5 | Registry instability | M×M | Cache, retries, RESOLVED_RETRY/MANUAL_QUEUE, reconciliation |
| R6 | Adjudicator backlog at scale | M×H | **Coverage-factor-applied staffing (App. D/§13.2)**; assistive UI; K12 reduces volume |
| R7 | Vandalism/theft | M×M | Tamper alarms + hysteresis zeroization, caging, GPS tags, spares + insurance lines (§17.2) |
| R8 | Model drift | M×M | Drift monitors, canary, monthly ground truth |
| R9 | Public backlash | M×H | Transparency portal, published tolerance, K14 audit metrics, ethics committee; **KPIs never revenue-linked** |
| R10 | Power outages / lightning | H×M | App. C design (derated UPS math), surge acceptance test |
| R11 | Permissions/site-acquisition delays | H×H | P−1 + P−1b continuous lane with per-boundary gates (≥3/≥10/≥33) + costed buffer fleet |
| R12 | Evidence defective at court | L×H | **Two-part Schedule certificate (App. F) + P1 mock prosecution; corrected clause map; Legal-Metrology signed records; verifier audit pre-P1-exit** |

### 17.2 Cost model (bottom-up, checksummed, 3-s.f. rounding)
| Line | Basis | 3-year (25 sites / 60 lanes) |
|---|---|---|
| Edge site capex | 60 lanes × ₹18–30 L | ₹10.8–18.0 Cr |
| Core platform build (P0–P2) | Engineering, security audits, DPIA, portal, verifier | ₹2.5–4.0 Cr |
| Site ops | 25 × ₹15–25 L × 3 yr | ₹11.3–18.8 Cr |
| **Back-office staffing** | Ramp 14 → 28 → 281 (early, ~3 mo) → 127 (steady); ramp integral 4,017 FTE-months ÷ 36-month window = **≈ 112 FTE** × ₹7–11 L loaded (per-role table, App. D) | ₹23.5–37.0 Cr |
| Spares pool | 15–20 % of edge capex | ₹1.62–3.60 Cr |
| Insurance + external audits | TSA/verifier/pen-test | ₹0.60–1.20 Cr |
| **Evidence-witness service** | FSL/Legal-Metrology MoU ops (§7.2) | ₹0.30–0.60 Cr |
| **P−1b buffer fleet** | 19 lanes capex ₹3.4–5.7 Cr + hold ops (≈ 60 % rate, 8 sites × 2.5 yr) ₹1.8–3.0 Cr | ₹5.20–8.70 Cr |
| **Subtotal (checksum ✓)** | sum of lines above | **₹55.8–91.9 Cr** |
| Contingency | 10 % of subtotal | ₹5.58–9.19 Cr |
| **Total (checksum ✓)** | | **₹61.4–101.1 Cr** |

**Fine-revenue context (corrected; not a funding assumption):** gross sanctioned ≈ 8,000 approved cases/day × ₹1,000–2,000 × 300 days ≈ **₹240–480 Cr/yr**; **net collection realistically 60–80 % of sanctioned** (appeals, waivers, compounding, uncollected challans) ≈ ₹144–384 Cr/yr — stated with an explicit realization-rate assumption; sanctioned ≠ collected. **Program KPIs are safety/quality instruments and are never revenue-linked (§10.3(4)).**

### 17.3 Roadmap
M−3–M0 P−1 (2 pilot sites) ∥ M0–M3 P0 bench ∥ **M0–M9 P−1b acquisition lane (gates ≥ 3 / ≥ 10 / ≥ 33)** → M3–M6 P1 shadow → M6–M9 P2 go-live → M9–M18 P3 scale → M18+ P4 advanced. Quantified gates per §13.1.

---

## 18. Appendices

### Appendix A — Glossary
ANPR/ALPR · PTP (IEEE 1588) · TSA (RFC 3161) · WORM · LTV · **JCS (RFC 8785, canonical JSON)** · DEK/KEK · **evidence witness** (separate-legal-entity service that operates the transparency log and **receipts** heads) · **ingest record** (ledger anchor row, §7.1) · **counter watermark** (last-attested device signing counter, §7.5) · **hash-scope rule** (trust-block-excluded canonical event) · BOLO · DPIA · SDF (DPDP §10) · HIL · FAR/TAR · **BSA 2023 §63 — conditions §63(2)(a)–(d); combination §63(3); certificate §63(4) in the two-part Schedule form (Part A person-in-charge, Part B expert)** · MVA §136A/§133/§200 · BNSS §514(1)(a) (fine-only cognizance limitation, 6 months) · RRSL/NPL · SPD · K2b (verification-passage) · K2c (ANPR passage).

### Appendix B — STRIDE threat model & adversary-capability matrix (updated)

| Boundary | Representative threats | Controls |
|---|---|---|
| Edge physical | Cabinet breach, lens block, panel/battery theft | Tamper sensors + hysteresis-gated zeroization, caging/GPS, attestation, auto-suspend (§5.1, §11.2) |
| Edge → Core | Replay, forgery, time spoof, rogue device, attestation replay, **partial-pair injection** | mTLS + TPM certs, gap-tolerant counter + eventId dedupe + **oldest-first replay/catch-up W (W = 10,000 in declared catch-up trades replay-window exposure for recovery throughput — bounded by eventId dedupe + TSA/monotonicity checks)**, PTP + monotonicity, nonce-challenge TPM quotes, **paired-POST buffering with timeout** (§3.1, §7.3, §11.2) |
| Evidence pipeline | Re-sealing after tamper, ledger rewrite, TSA compromise, device-CA compromise, fraudulent appends, **head forking** | Two-phase binding + HSM countersign over (deviceSig, merkleRoot, **tsToken1+tsToken2, manifestHash**, ingestTime, hsmInternalTime, ledgerSeq) (§7.1); **hash-scope rule kills circular hashing**; chained heads + **separate-entity witness receipts + CT-style publication + fork alarm** (§7.2); dual mandated TSAs + TSA-compromise playbook (§7.4); governed revocation + counter-watermark admission (§7.5); atomic append + seq-gap semantics + hourly checkpoints + O(N) daily check (§7.6) |
| Core internal | Insider export, model swap, violation fabrication | 4-eyes, purpose-bound RBAC/ABAC, watermarked renditions everywhere, signed models + shadow gates, rate baselines + targeted-case audits (§11.4) |
| Operator/admin | Coercion, credential abuse, bulk export, **silent fleet zeroization** | JIT elevation, break-glass alerts, dual authorization (incl. remote zeroization), custody ledger |
| Public portal | Enumeration, scraping, leaks, ATO, **fraudulent owner responses** | Anti-enumeration, scoped tokens, watermarked renditions, **registry-linked owner authentication (OTP/DigiLocker) + signed declaration + ledger log** (§8.3) |
| Court export | Bundle substitution, verifier substitution, §63 defects, **manifest watermarking** | Sealed manifest + ingest record + receipted head chain; **wrapper-only watermarking with verifier byte-equality assertion**; reproducible signed verifier; **two-part Schedule certificate (App. F)** |

**Adversary-capability matrix (honest version):**

| Capability | Script-kiddie | Insider | Organized | State actor |
|---|---|---|---|---|
| Forge a valid-looking violation | ✗ (no device key/HSM) | attempted; appends detectable at the next hourly checkpoint / O(N) check + duplicate-anchor rules + rate baselines | ✗ without insider | attempted; bounded by M-of-N anchor + external anchoring + witness receipts |
| Rewrite custody history | ✗ | detected vs **receipted head chain (separate-entity witness)** | ✗ | detected (consistency proofs + fork alarm) |
| Fork the head chain (split view) | ✗ | ✗ (fork alarm on duplicate `ledgerLength` receipts) | ✗ | attempted; detected at next publication/witness check |
| Deny evidence (retro-revocation) | ✗ | ✗ (effective time = ceremony ledger time; deviations dual-auth + displayed) | ✗ | ✗ |
| Fabricate during outages | ✗ (deferred.timestamp + **counter-gap analysis**) | detected (counter-watermark admission; §7.6 dispositions) | ✗ | detected |
| Mass PII extraction | ✗ | partial (dual-auth + watermarked renditions + trace) | ✗ | limited; dual breach tracks |
| Sustained DoS | mitigated | possible | possible | possible; legal degradation §14.2 |

### Appendix C — Site electrical & environmental design annex
**Power by lane count (normative table):**

| Variant | Observed load | Design continuous | Cooling |
|---|---|---|---|
| 1-lane site | 150–260 W | **180 W** | shared cabinet, heat exchanger |
| 2-lane site (reference) | 210–460 W | **300 W** | sealed heat exchanger (AC where > 40 °C sustained) |
| 4-lane site | 380–640 W | **480 W** | dual heat exchangers / AC |

Components: Orin 40–60 W/lane-set, cameras 6 W/lane, strobes ≈ 8 W avg, PTP/GNSS 10 W, LTE 15 W, misc 10 W, active cooling 120–350 W.
**UPS (derated math, normative):** **4 × 24 V 100 Ah LiFePO4 = 9.6 kWh installed; 4.8 kWh usable at 50 % DoD.** At the 300 W design load: 8 h needs 2.4 kWh delivered → **2.73 kWh from batteries incl. 88 % inverter efficiency ✓**. At the 460 W thermal-worst load: 8 h needs 3.68 kWh delivered → **4.18 kWh from batteries ✓ (and active cooling is duty-cycled, so 460 W is a transient peak)**. **4-lane sites (design 480 W):** 8 h needs 3.83 kWh delivered → 4.35 kWh from batteries = 91 % of the usable band — LiFePO4 mid-life fade (~20 %) would void 8-h autonomy on a single string, so **4-lane sites ship a second battery string (8 × 100 Ah) or a DG-first policy**. Brown-out safe shutdown; DG option for feeders > 2 outages/week; solar assist at monsoon insolation (−50–80 %) — economy measure, never the availability guarantee.
Thermal: sealed IP66, heat exchanger 25 K ΔT; P0 thermal-chamber test at 45 °C + 500 W/m². Lightning: Type 1+2 SPD (mains + signal), earthing ≤ 5 Ω (≤ 1 Ω electronic pit), air terminal; **IEC 61000-4-5 6 kV = P1 acceptance test**. Anti-theft: caged panels/batteries + GPS tags; spares 15–20 %, 30-day RMA model.

### Appendix D — Volume-funnel & staffing model (single source of truth; 3-s.f. rounding)
**Volume chain (named events; closed funnel; units explicit):**

| Stage | Event | Basis | Day (network) | Peak hour (8 % of daily) |
|---|---|---|---|---|
| vehicular volume | radar tracks | 25 sites × 40,000 veh/day (60 lanes) | 1,000,000 | 80,000 veh/h |
| speed-gate triggers | `violation.detected` | **incidence 0.5–2 %** | 5,000–20,000 | 400–1,600 |
| verified triggers | capture + dual verification | **K2b ≥ 85 %** | 4,250–17,000 | 340–1,360 |
| sealed bundles | `evidence.sealed` | **K2 ≥ 95 % of verified** | **4,040–16,150** (design 1.2 % ≈ 9,690) | **323–1,290 (design ≈ 775)** |
| **cases created** | `case.created` | **K2c ≥ 96 %** (loss = `plate.unreadable`, 2–4 %, design 3 % — **visible-loss row**) | **3,880–15,500** (design ≈ 9,400) | — |
| reviewer-verified | `review.decided(verified)` | reviewer rejection ≈ 2 % | 3,800–15,190 (design ≈ 9,210) | — |
| approved cases | `case.approved` | **K3 ≥ 85 % of case.created** | **3,300–13,200** (design ≈ 8,000) | — |
| appeals | 5 % of approved | §12.5 | 165–660 (design ≈ 400) | — |

*Rate basis: incidence = raw speed-gate triggers ÷ vehicular volume. Burst design: variable-limit drop ≥ 3,000/h for 30 min (§14.2). PostgreSQL: sealed-bundle counts as the DB upper bound — 4.4–17.7 M/3 yr (design 10.6 M); true case basis 4.25–17.0 M (design 10.3 M).*

**Staffing formulas (normative):** divisors are **cases per 8-h shift** (8 h × 75 % utilization = 21,600 productive s): reviewers **220** (90 s + QC/flag allowance) · adjudicators **280** (60–90 s; **sizing basis = REVIEW_VERIFIED volume**) · appeals **24** (15 min) · plate-QC **120** (2.5 min avg; ~3 % of sealed, 2–4 % measured) · supervisors = **0.09 × reviewers** (stated scope: 10 % decision sampling + 100 % rejections ≈ 12 % of volume at 40–60 s ≈ 0.06, plus escalation rework and audit documentation ≈ 0.09 total) · fraud 2–4 · QA 6–8 · court 1–2 · lead 1–2. **Payroll conversion (normative): ×7/5 (7-day intake) × 1.15 (annual leave, training days, attrition backfill) = ×1.61**, applied in §13.2; adjudication = business-day K13 clock, weekend intake absorbed by the p99 backstop. Rejection split: plate-unreadable ≈ 3 % at ANPR passage (K2c); reviewer rejection ≈ 2 %. **Ramp profile (normative; 36-month program window, staffed from M3):** P1 ≈ 14 (M3–M6) → P2 28 (M6–M9) → P3-early 281 (M9–M12) → P3-steady 127 (M12–M36, post-K12) → ramp integral 14×3 + 28×3 + 281×3 + 127×24 = 4,017 FTE-months ÷ 36 = **≈ 112 FTE average** (K12 miss ⇒ holds at P3-early: ≈ ₹59–93 Cr/3-yr staffing line — §13.2b sensitivity).

**Per-role loaded cost (₹ L/yr):** reviewer 6–9 · adjudicator 8–12 · appeals 10–14 · fraud 12–18 · supervisor 10–14 · plate-QC 5–8 · QA 6–10 · court liaison 10–15 → weighted average ₹7–11 L.

### Appendix E — Capacity, storage & NFRs (lock-term residency)
- **Resident corpus (normative):** WORM compliance-mode locks are set **at write = worst-case pack retention (~3 yr)**; erasure is cryptographic (DEK destruction), so **erased-but-locked objects remain resident until the lock lapses**. Resident = 3-yr case-linked bundles **4.4–17.7 M × 8–15 MB = 35–266 TB**, plus the rolling no-case pool (`plate.unreadable`, 90-day retention) ≈ 0.3–4 TB → **×2 replication (WORM primary + cross-region replica; the witness mirror is MB-scale, §7.2) + ≤ 10 % renditions overhead = ≈ 78–594 TB resident; design point (1.2 %) ≈ 190–350 TB.** *(Corrects v4's ×2.5 multiplier, which priced an unexplained 0.5× witness overhead against a MB-scale mirror.)* Per-bundle assumption 8–15 MB stated at both envelope ends.
- **PostgreSQL:** 4.4–17.7 M cases/3 yr (design 10.6 M), monthly partitions, PITR.
- **Kafka:** `evidence.sealed` 48 / `case.*` 24 partitions, RF ≥ 3 + MM2, 7-day bus retention.
- **Portal load model (normative):** baseline ≈ 5 rps page-views (notice-day self-serve ≈ 30 % of notices within 48 h, ×8 diurnal); **designed spike = 250 rps (viral-event ×50)**; CDN + HPA; **K11 p95 < 2 s at 250 rps.**
- **NFRs:** ingest p95 < 500 ms; evidence-lag SLO < 60 s; availability per K10 (taxonomy + seasonal envelope); RPO/RTO per §14.4; edge buffer 7 days; integrity-sweep detection-latency SLO ≤ 7 days median; **crypto-agility per §7.4 algorithm registry**.

### Appendix F — BSA §63 certificate (two-part Schedule form — corrected)
**Statutory structure (corrected map):** conditions **§63(2)(a)–(d)** · combination **§63(3)** · certificate **§63(4)** in the **prescribed Schedule two-part form**. *Pune Bar Association* (2026) upholds §63(4)/Schedule; *Pooranmal* (2026): the certificate is a **condition precedent** — a single-officer certificate is non-compliant.
```
{certificateId, bundleId, statutoryBasis: "BSA 2023 §63(4) + Schedule",
 clauseMap: {conditions: "§63(2)(a)-(d)", combination: "§63(3)(a)-(c)", certificate: "§63(4)"},
 deviceList: [{deviceId, class: radar|plate-cam|driver-cam|edge|core|tsa, hashAlgorithm, secureHashValue}],
 partA_personInCharge: {declarant: {name, designation (responsible official per §63(4)), office,
                                      signerRole: site|platform|vendor-device (per signerMatrix)},
                         recordIdentification, mannerOfProduction, deviceParticulars,
                         hashValues: {merkleRoot, manifestHash, artifactHashes[]}},
 partB_expert: {expert: {name, qualifications (examiner-of-electronic-evidence eligibility)},
                conditionsAttested: {(a) regular use by person with lawful control,
                                     (b) ordinary-course feeding, (c) proper operation / non-affecting malfunction,
                                     (d) accurate reproducibility — verbatim},
                combinationStatement: "§63(3) — devices deemed one for this occasion/period"},
 caseContext: {caseId, violationTimestamp}, eSign: {CA-licensed, certId, timestamp} ×2 (Part A + Part B),
 packVersion, signature}
```
Signer matrix: site custodian (radar/cameras/edge), platform custodian (core), vendor-device certifiers (TSA/core SRE) with documented delegation (pack.signerDesignation). Generated per case at export; **P1 mock prosecution uses this template.**

### Appendix G — Standards referenced
IEEE 1588 · RFC 3161 · RFC 8032 · **RFC 8785 (JCS)** · NIST SP 800-131A · ISO/IEC 27001, 27701 · OWASP ASVS L2 / Top 10 · PCI-DSS SAQ-A · WCAG 2.1 AA · IEC 61000-4-5 · S3 Object Lock semantics · BSA 2023 §63 + Schedule · MVA 1988 §133/§136A/§183/§200 · DPDP Act 2023 + Rules 2025 · CERT-In Directions 2022 · BNSS 2023 §514.

### Appendix H — Quality-loop scorecards
| Attempt | Completeness /20 | Architecture /25 | Legal & Privacy /20 | Security & Evidence /15 | Operations /10 | Clarity /10 | Total /100 |
|---|---|---|---|---|---|---|---|
| 1 | 17 | 20 | 17 | 13 | 8.5 | 8.5 | **84** |
| 2 | 18.5 | 22 | 17.5 | 13.5 | 8.5 | 9 | **89** |
| 3 | 19 | 23 | 19 | 14 | 9 | 9 | **93** |
| 4 | 19.5 | 23.5 | 19.5 | 14.5 | 9.5 | 9.5 | **96.0 — exit condition (≥ 95) met at Attempt 4 of 5** |

*Post-exit polish (v4.1, after the score): specialist majors and scorer polish items applied without re-opening the loop — see Appendix I (v4→v4.1).*

### Appendix I — Finding traceability
**v1 → v2 and v2 → v3:** see loop archive (`loop/attempt-1-*.md`, `attempt-2-*.md`) and the prior traceability tables (retained in version history).
**v3 → v4 (attempt-3 findings → v4 sections):**

| v3 finding (source) | Resolution in v4 |
|---|---|
| §63 clause map still inverted; single-officer certificate insufficient (legal B1/B2) | §10.1 corrected map (conditions §63(2)(a)–(d); combination §63(3); certificate §63(4) + two-part Schedule form); **App. F rebuilt as Part A/Part B** with hash-value disclosure; glossary + pack corrected; *Pooranmal* condition-precedent + *Pune Bar Association* cited (re-verify at P1); P1 mock prosecution on the corrected template |
| Staffing = shift-slots not payroll FTE; 4.2/seat unapplied; three methods in one table (ops F1, arch F1) | **§13.2/App. D coverage model normative (×7/5)**; recomputed payroll FTE (P3-early 256, steady 117); §17.2 staffing ₹23.5–37.0 Cr; totals ₹58.6–96.1 Cr; weekend-intake policy for K13 stated |
| P1/P2 checksum failures; P2 "24" anchor (ops F2, arch F11c) | §13.2 recomputed + checksum-verified rows (12–14 / 26); §17.2 ramp re-anchored |
| Revenue offset off 10× (ops F3, arch F2) | §17.2 corrected: gross ₹240–480 Cr/yr; 60–80 % net-collection assumption; sanctioned ≠ collected; KPIs-not-revenue-linked note |
| P−1b target ≥30 fails ×1.3 gate; buffer uncosted (ops F4) | §13.0b gates ≥3/≥10/**≥33**; §17.2 buffer-fleet line ₹3.0–4.8 Cr |
| Ramp average ≠ stated (ops F5) | App. D ramp profile (13/26/256/117 → weighted ≈112 FTE) |
| K3 absorbs plate.unreadable; no ANPR-passage stage (ops F6) | **K2c stage + K3 denominator = case.created; visible-loss row in App. D; 90-day no-case retention (§6.1/§10.4)** |
| K2b taxonomy + histogram transport (ops F7) | Full taxonomy (5 reasons); **`site.telemetry` heartbeat channel named + sized (§4.2/§14.2)** |
| P1 shadow capacity vs funnel (ops F8) | P1 planning incidence 1 % + **stratified sampling SOP (§12.1/§13.1); 2–3 shadow adjudicators** |
| UPS ignores inverter losses (ops F9) | App. C derated math: **4 × 100 Ah; 8 h at design and thermal-worst incl. 88 % efficiency** |
| Rounding slips (ops F10, arch F11) | **3-s.f. convention stated; all tables re-derived** (4,040; 10.6 M; 1.62; ≈8,000) |
| Artifact-id collision; false "unified" (arch F3) | **Namespaces d/f/r/e/c; v2 pair = d07/d11; manifest matches; §8.1 header corrected** |
| `violations` topic sized but absent; partial-pair behavior (arch F4) | **Pairing rule: server-side buffer by eventId, 10-min timeout → discard + edge retry; partition rows renamed (`evidence.sealed` 48 / `case.*` 24)** |
| Δt window unreachable (arch F5) | **Δt ∈ [200, 250] ms normative; 3-frame spacing disallowed** |
| §8.2 machine residues (arch F6, legal M3) | REVIEW_ESCALATED → SENIOR_REVIEW; OWNER_RESPONSE_WINDOW → CONTESTED; **IDENTITY_CORROBORATION_FAILED branch (mandatory corroboration)**; late-furnishing pack-gated; CANCELLED → CLOSED; explicit PAID/DUNNING state names |
| HSM binds tsToken1 only; canonicalization unnamed (arch F7, sec F6) | **Countersignature over (deviceSig, merkleRoot, tsToken1, tsToken2, manifestHash, ingestTime, hsmInternalTime, ledgerSeq); JCS (RFC 8785) named, P0-frozen**; late token → `ingest-record.supplement`; both-or-queue; §7.3 min/max token times |
| Re-anchoring backlog (arch F8) | §14.4: **first post-recovery head commits all surviving entries** |
| Replay order unspecified (arch F9) | §3.1: oldest-first by counter; W → 10,000 in declared catch-up |
| Unreadable-bundle retention basis (arch F10) | §6.1/§10.4: 90-day retention at write + DEK destruction; K2c visible-loss row |
| Numeric residue (0.75 %, 400 TB, P2 24) (arch F11) | Steady state = **0.84 % (K12 on 1.2 %)**; App. E restated per-bundle assumptions; P2 total recomputed |
| §7.1 circular hash scope (sec F1) | **Hash-scope rule: event-metadata artifact = trust-block-excluded canonical event; tuple fields in manifest deviceRecord; JCS byte-exact** |
| Verifier source operator-published; fork risk (sec F2) | **Witness operates the log + receipts heads; court export embeds latest receipt; verifier validates receipt chain; fork alarm** |
| HSM↔ledger write protocol; intra-day window (sec F3) | **Atomic append protocol + `seq.gap` semantics; hourly witness checkpoints; App. B honest intra-day residual** |
| Counter-watermark replay rule; remote zeroization (sec F4) | **Heartbeats report signing counter; tamper/revocation events record watermark; admission rule (≤ watermark / SEV-1 / deferred.review); remote zeroization dual-auth + ledger event** |
| Counter-gap analysis undefined (sec F5) | **§7.6 normative definition (counter sequence + heartbeat telemetry vs flagged bundle; dispositions; staffed cohort path)** |
| tsToken2 unbound; partial-TSA semantics (sec F6) | Countersignature covers both tokens; both-or-queue; supplemental record; §7.3 min/max |
| Lock-at-write residency (sec F7) | **App. E: lock = worst-case pack retention; resident 88–665 TB (design 210–400 TB); live vs erased-but-locked split** |
| Wrapper/manifest watermark ambiguity (sec F8) | §11.1: **wrapper only; sealed-manifest bytes byte-identical; verifier asserts equality** |
| Adjudicator sizing basis (scorer 1) | Sized on REVIEW_VERIFIED; rejection split documented (App. D) |
| §14.2 headroom (scorer 2) | **Sustained ≥ 1,600/h (= worst-case peak × 1.24)** |
| plate-QC share implicit (scorer 3) | ~3 % (2–4 % measured, pack-configurable) documented (App. D) |
| FTE ramp unpublished (scorer 4) | App. D ramp profile + §17.2 weighted average |
| Portal concurrency (scorer 5) | App. E spike model (250 rps; K11 at spike) |
| Crypto-agility (scorer 6) | §7.4 algorithm registry + dual-hash migration window + annual review |
| TSA-compromise playbook (scorer 7) | §7.4 playbook (detect → revoke anchor → re-token via pack fallback → re-anchor; K9c clock) |
| Per-lane-count variants (scorer 8) | App. C lane-count power table (180/300/480 W) |

**v3→v4 legal fixes also traceable (completing the table):** masking = derived renditions only (§6.2/§8.3.1) · escrow quorum semantics (§10.4) · §17(2) mechanics + §§11–14 notwithstanding (§10.1/pack) · adjudication carve-out removed (§10.3(1)) · authenticated owner response (§8.3).

**v4 → v4.1 (post-exit polish — specialist majors + scorer items; loop closed at 96.0, no re-score):**

| v4 finding (source) | Resolution in v4.1 |
|---|---|
| Default-pack IDENTITY_FURNISHED dead-end; K9b unreachable (arch M1) | §8.2 default-pack declaration-based edge → DRIVER_NOTICE_ISSUED; "uncorroborated" scoped to corroboration-enabled packs |
| OWNER_RESPONSE_WINDOW → OWNER_PAID missing (arch M2) | §8.2 OWNER_PAID → CLOSED added; §12.4 wording reconciled |
| TSA-revocation effective-time unstated (arch M3) | §7.5 semantics extended to TSA/CA/anchor certs; §7.4 playbook references it |
| Offline verifier's WORM byte-equality unbuildable (sec M1) | §7.2 verifier asserts manifest == ingest-record manifestHash (offline-sufficient); WORM byte-equality moved to §7.6 daily reconciliation |
| TSA re-anchor vs fork-alarm collision (sec M2) | §7.4 declared re-anchor epochs (distinct head type, supplement-chained); §7.2 fork alarm keyed on (ledgerLength, headType) |
| deferred.review unresolved (sec m3) | §7.6 third disposition (same counter-gap analysis) |
| Atomic append "one transaction" contradiction (sec m4) | §7.6 two-phase semantics (reserve+persist → append; recovery writer emits seq.gap) |
| ×2.5 witness overhead inconsistent (sec m5, arch m4) | App. E restated: ×2 + ≤ 10 % renditions → ≈ 78–594 TB resident (design 190–350 TB) |
| c01 signature undefined (sec m6) | §7.1: c01 device-signed over JCS body + deviceCertSerial; verifier cross-check vs deviceRecord |
| Ledger plate-hashes re-identifiable (legal M1) | §10.4 keyed pseudonyms (per-tier HMAC, tier key destroyed at erasure); residual-hash basis in pack |
| Corroboration-failure due-process defect (legal M2) | §8.2 REVIEW_PENDING mandatory; OWNER_LIABLE only after re-service lapse |
| Escrow destruction omits backups (legal m4) | §10.4 certificates per share per replica **and per backup copy** |
| Re-service window policy (legal m5) | pack.reServiceWindowPolicy (restart/continue) |
| Stale-cache ownership risk (legal m6) | §8.3.1 TTL ≤ 7 days + re-validation at OWNER_NOTICE_ISSUED |
| Notice lapse consequence unstated (legal m7) | §12.4 lapse-consequence sentence in the §136A defence paragraph |
| Ramp→cost double-count; hiring surge infeasible; buffer decomposition (ops M1–M3) | App. D ramp integral ÷ 36-month window (≈ 112 FTE, checksummed); §13.2b hiring/training throughput plan + contractor bridge + K12 sensitivity; §17.2 buffer decomposed (19 lanes + hold ops) |
| Supervisor coefficient; PG basis; 675 TB; 4-lane UPS; leave factor (ops m4–m8) | 0.09 with stated scope; DB relabelled (sealed-bundle upper bound); residency restated; App. C 4-lane UPS rule; ×1.61 conversion |
| Numeric residues; P0 fallback; witness costing; portal SLO; W tradeoff; citation gate; App. I rows (arch m5–m8, scorer 1–8) | Peak sealed 323; adjudicator basis stated; App. D/E re-derived; P0 80 m-gate fallback = range shrinks to the HIL-validated range (site geometry adapts); witness service its own §17.2 line; **K10b platform availability ≥ 99.9 %/month**; App. B W tradeoff; §13.1 P1 citation-re-verification gate; missing legal traceability rows added |

*— End of Attempt 4 (v4.1) — loop closed at 96.0/100 —*
