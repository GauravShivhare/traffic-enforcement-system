# SpeedGuard Plan — Quality Loop Log

## Loop configuration (Loop Engineering, Level 3 — Specialist Agents)

- **Objective:** comprehensive system plan for an automated speed-enforcement platform (ANPR + driver photo capture, storage, enforcement workflow, additional features), architected as a multi-agent system.
- **Generator/Improver:** lead (root agent) authors each attempt and applies reviewer findings.
- **Reviewer panel (parallel per attempt):**
  1. `rev-arch` — Architecture & Scalability (domain: Architecture 25, Clarity 10)
  2. `rev-legal` — Legal, Privacy & Ethics (domain: Legal & Privacy 20)
  3. `rev-sec` — Security & Evidence Integrity (domain: Security 15)
  4. `rev-ops` — Field Operations Realism (domain: Operations 10, Completeness share)
  5. `rev-scorer` — independent rubric Scorer (final per-criterion scores, Total /100)
- **Exit condition:** Total ≥ 95/100 → stop and deliver; otherwise improve and re-review; **hard stop after Attempt 5** → deliver best-scoring version with documented gap list.
- **Deliverable:** `traffic-enforcement-system/SYSTEM_PLAN.md` (+ per-attempt scorecards in `loop/`).

## Attempts

### Attempt 1 — scored 84/100 → below threshold
- Full 18-section plan written; reviewed by 5-agent panel.
- Scorecard: `loop/attempt-1-scorecard.md` (Completeness 17, Arch 20, Legal 17, Sec 13, Ops 8.5, Clarity 8.5 = 84).
- Findings archived: `attempt-1-findings-rev-arch.md`, `-rev-legal.md`, `-rev-sec.md`, `-rev-ops.md`. 38 findings (3 blockers, 20 majors, 15 minors).

### Attempt 2 — scored 89/100 → below threshold
- Scorecard: `attempt-2-scorecard.md` (18.5/22/17.5/13.5/8.5/9 = 89). Findings archived: `-rev-arch.md` (1 blocker, 6 majors, 4 minors), `-rev-legal.md` (18/20; 4 majors, 5 minors), `-rev-sec.md` (11/15; 1 blocker, 6 majors, 3 minors), `-rev-ops.md` (8/10 + 18/20; 6 majors, 4 minors).
- Convergent blockers: §136A owner-response lifecycle missing from §8.2; evidence anchor chain not demonstrably independent (same-org mirror; verifier can't reach mirrored heads).

### Attempt 3 — v3 authored, under review (started 2026-12-10)
- All 40 attempt-2 findings addressed; traceability in `SYSTEM_PLAN.md` Appendix I (v2→v3 table).
- Headline changes: **two-phase evidence binding (D13)** — device signature without TSA token; core TSA ×2 + HSM countersignature binding its own clock + ledger sequence, written as a ledger ingest record (never inside the sealed manifest); **evidence-witness mirror operated by a separate legal entity** (FSL/Legal-Metrology MoU) with **chained heads** + CT-style publication + verifier consistency proofs; **Appendix D single volume chain** (named events; corrected the 24× §14.2 error); **complete §8.2 lifecycle** incl. §136A owner-response flow, reviewer states, CANCELLED, re-rooted RETRY; **WORM compliance mode + erasure exclusively via per-case DEK destruction** with escrow-share destruction runbook; nonce-challenge attestation; M-of-N anchor-key ceremony + external anchoring; O(N) daily chain check + detection-latency SLO; corrected §63 clause map (§63(2)/(3)(b)–(c)/(4)(a)–(d)) + signer matrix; BNSS §514(1)(a) limitation anchor; **K2b verification-passage KPI**; staffing divisors corrected (280/24) with P1 shadow adjudicators and P3 early/steady columns; K10 seasonal envelope; P−1b continuous acquisition lane; K9c outage cohort; honest TCO rebuild (₹47.9–79.2 Cr, checksummed) with spares/insurance/contingency lines; plate-centroid photogrammetry error budget; unified artifact ids.
- Reviewer panel (attempt 3) complete: **Scorer 93/100** (`attempt-3-scorecard.md`) — below threshold → Attempt 4. Specialists: arch 21/25 + 8/10 (0 blockers), sec 13.5/15 (0 blockers; self-saved), ops 6/10 + 16.5/20 (1 blocker: shift-slots vs payroll FTE), **legal 14/20 (2 blockers: the v2 §63 clause map was itself inverted — conditions sit in §63(2)(a)–(d), certificate + two-part Schedule form in §63(4); verified externally by the reviewer)**.

### Attempt 4 — v4 authored, under review (started 2026-12-10)
- All 44 attempt-3 findings addressed; traceability in `SYSTEM_PLAN.md` Appendix I (v2→v3, v3→v4 tables).
- Headline changes: §63 apparatus rebuilt (corrected clause map + two-part Schedule certificate Part A/Part B); coverage-factor-consistent staffing (×7/5 payroll-FTE model; P3-early 265 / steady 120; 3-yr weighted ≈115 FTE) → TCO rebuilt ₹59.8–97.8 Cr with P−1b buffer-fleet line; revenue offset corrected (₹247–494 Cr/yr gross, 60–80 % net-collection assumption, KPIs-not-revenue-linked note); hash-scope rule (trust-block-excluded canonical event, JCS canonicalization) + HSM countersignature extended (both TSAs + manifestHash); witness-operated transparency log with receipts + fork alarm; atomic append protocol + seq-gap semantics + hourly witness checkpoints; counter-watermark admission rule + counter-gap analysis defined; compliance-mode lock-at-write = worst-case residency (App. E resident 90–660 TB, live/erased split); K3 denominator = case.created + visible-loss row + 90-day unreadable-bundle retention; K2b full taxonomy + `site.telemetry` channel; artifact-id namespaces d/f/r with pair d07/d11; ingest pairing (server-side buffer, partial-pair timeout) + partition rows renamed; Δt ∈ [200, 250] ms; §8.2 corroboration-failure branch + escalation + explicit state names; masking = derived renditions only (originals pristine); escrow quorum semantics; §17(2) mechanics pinned; adjudication carve-out removed; owner-response authentication (OTP/DigiLocker + signed declaration); §14.2 headroom ≥1,600/h; portal spike sizing (250 rps); crypto-agility + TSA-compromise playbook; per-lane-count BOM/power deltas; UPS derating; rounding convention (3 s.f.).
- Reviewer panel (attempt 4) complete: **Scorer 96.0/100 — EXIT CONDITION MET (≥ 95) at Attempt 4 of 5.** Scorecard: `attempt-4-scorecard.md`. Specialists: arch 24/25 + 9.5/10 (0 blockers), ops 8/10 + 17.5/20 (0 blockers), sec 13/15 (0 blockers), legal 18/20 (0 blockers).

### Loop closed (2026-12-10) — final state
- **Final deliverable:** `traffic-enforcement-system/SYSTEM_PLAN.md` at **v4.1** (post-exit polish).
- **Score trajectory:** 84 → 89 → 93 → **96.0/100** (exit condition ≥ 95 met at attempt 4 of 5; one attempt unused).
- **Post-exit polish (v4.1):** 25 specialist majors/minors + scorer polish items applied **without re-opening the loop** — §8.2 default-pack/corroboration-due-process/owner-paid edges; TSA effective-time revocation + re-anchor epochs; offline verifier manifestHash assert + WORM reconciliation; two-phase append; counter-gap third disposition; keyed-pseudonym ledger + backup-inclusive escrow certificates; hiring/training throughput plan (§13.2b) with K12 sensitivity; payroll ×1.61 conversion + 0.09 supervisor scope; TCO rebuilt (witness line, decomposed buffer fleet, checksums ₹61.4–101.1 Cr); K10b platform availability; per-lane UPS rule; App. E ×2 residency restatement; full v4→v4.1 traceability in Appendix I.
- **Known residuals (documented, polish-grade):** §63 2026 case citations flagged for P1 legal-opinion re-verification; App. B/E density; K12-miss staffing sensitivity quantified.
