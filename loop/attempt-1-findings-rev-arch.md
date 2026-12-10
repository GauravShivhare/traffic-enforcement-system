# Attempt 1 — Findings: rev-arch (Architecture & Scalability)

**Domain scores: Architecture 19/25 · Clarity 8/10.** Conceptual architecture strong (coherent layering, justified D1–D10, defensible dual-measurement physics, mature evidence chain, explicit autonomy/HITL). Blocked from top band by internal inconsistencies and spec-level gaps.

## Findings

1. **[MAJOR] §4.1, §4.2 — Event topology incomplete:** `bundle.captured` has no producer; Agents 2/3 artifact outputs not modeled as events; `track.discarded` absent from topic list; "all events carry caseId" false for pre-case edge events. **Fix:** add edge topics (`capture.plate.captured`, `capture.driver.captured`, `bundle.captured` from an edge assembly step), add `track.discarded` + tuning consumer; envelope rule = edge events carry `deviceId+trackId+correlationId`, `caseId` from `case.created`.
2. **[MAJOR] §2.4 vs §8.2 — SLA contradiction:** violation→notice < 48 h p95 vs adjudication ≤ 5 working days (~120 h); clock defined from approval. Also 2 % (§12.5) vs 3 % (§13 P2) appeal gate unstated. **Fix:** re-derive clock chain (adjudication operational target ≤ 24 h, 5-day hard backstop; or restate KPI as approval→notice); annotate phase-gate vs steady-state.
3. **[MAJOR] §9 vs §8.2 — `RESOLVED_RETRY` used but not in state machine; dead-end states (`PAID`, `DUNNING`, `ESCALATED_COURT`), no undeliverable-notice state. **Fix:** extend §8.2 (`RESOLVED_RETRY` → timeout → `MANUAL_QUEUE`, `NOTICE_UNDELIVERABLE`, `PAID → CLOSED`, `DUNNING → PAID|ESCALATED_COURT`, `ESCALATED_COURT → COURT_DECIDED → CLOSED`).
4. **[MAJOR] §10.4 vs §11.1 — Per-case crypto-shredding impossible with per-site data keys.** **Fix:** KMS hierarchy with per-case DEKs wrapped by site/domain KEKs.
5. **[MAJOR] §14 vs §13/§17.2 — Load targets pilot-sized; no backpressure policy; variable-limit drop = violation burst. **Fix:** P3-scale targets (60 lanes, ≥ 10 k violations/h burst incl. limit-drop test), partition sizing, consumer-lag SLOs, overload policy (never drop evidence topics), state pilot-only figures.
6. **[MAJOR] §11, §14 — No DR objectives for system of record.** **Fix:** RPO/RTO per data class (evidence ≈ 0 via cross-region replication; case DB RPO ≤ 15 min sync standby + PITR; Kafka RF ≥ 3), region-loss chaos test.
7. **[MAJOR] §5.2.3/§5.1/§15 — Photogrammetric v2 leg under-specified:** driver burst (5–8 frames/400 ms) at 92 km/h spans ~10 m > ~7 m FOV footprint at 47 m; reference marks not in BOM nor calibration schedule; cosine error unaddressed. **Fix:** v2 frame-pair rule (≥ 12 fps burst, Δt ≤ 120 ms, both frames in surveyed mark window), surveyed marks in BOM + re-survey interval, cosine-error compensation documented.
8. **[MINOR] §11.2 vs §18 — "full STRIDE in appendix" broken cross-reference.**
9. **[MINOR] §3.2 vs §4/§4.3 — Sequence diagram shows direct agent calls (violates no-RPC rule), skips Copilot and Evidence steps.** **Fix:** redraw via bus topics.
10. **[MINOR] §3.1 vs §8.3 — Two ingest paths unreconciled (Kafka direct vs Ingest API).** **Fix:** one authoritative path (Ingest API front door: schema validation + anti-replay + dedupe → Kafka; per-device ACL mapping).
11. **[MINOR] §7/§8 vs §13 — `EvidenceBundle` manifest format undefined though P0 gate depends on it.** **Fix:** normative manifest JSON schema in §8.
