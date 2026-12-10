# Attempt 3 — Scorecard (independent scorer is authoritative)

| Criterion | Score | Key justification |
|---|---|---|
| Completeness & coverage | 19/20 | All lifecycle domains present; Appendix I fixes in the text; gaps: portal concurrency sizing, payment reconciliation |
| Architecture & technical soundness | 23/25 | D13 binding, edge-internal queues, single ingest door, ±3 cm/Δt-bounded v2 rule coherent + honest; sustained 1,300/h ~0.8 % above worst-case peak 1,290/h (no headroom at 2 %) |
| Legal, privacy & ethics | 19/20 | §136A end-to-end, corrected §63 map, BNSS §514(1)(a), biometrics default-off + 5 gates; State-rules validation proven only at P1 (by design) |
| Security & evidence integrity | 14/15 | HSM time+seq countersign, separate-entity witness, chained heads + consistency proofs, O(N) check + SLO, governed revocation, honest insider statement; crypto-agility + TSA-compromise playbook unstated |
| Operational feasibility | 9/10 | Divisors check per phase incl. 4.2 FTE/seat + hiring triggers; adjudicators sized on approved volume rather than REVIEW_VERIFIED (~15 % understated) |
| Clarity & actionability | 9/10 | Near hand-off-able; residual density + implicit assumptions (plate-QC share, FTE ramp) |
| **Total** | **93/100** | Below 95 → Attempt 4 (4 of 5 attempts used) |

**Spot-checks:** App. D chain ✓ · §14.2 vs App. D ✓ · §17.2 checksum ✓ · §13.2 vs divisors ✓ · §8.2 ↔ K9a/b ✓ · Appendix I claims verified.

## Specialist context (attempt 3)
- rev-arch-3: Arch 21/25, Clarity 8/10 — 0 blockers, 4 majors, 7 minors (coverage factor unapplied; 10× revenue slip; artifact-id collision; `violations` topic absent from topology; Δt window; §8.2 residues; HSM binds tsToken1 only; re-anchoring backlog; replay order; unreadable-bundle retention; numeric residue).
- rev-sec-3: Sec 13.5/15 — 0 blockers, 4 majors, 4 minors (circular hash scope §7.1; witness-receipt/log operator; HSM↔ledger write protocol + intra-day window; counter-watermark replay rule; counter-gap analysis undefined; tsToken2; lock-at-write residency; wrapper-watermark wording). Self-saved: `attempt-3-findings-rev-sec.md`.
- rev-ops-3: Ops 6.0/10, Completeness 16.5/20 — 1 blocker (shift-slots vs payroll FTE; 4.2/seat unapplied; TCO ≈ ₹57–94 Cr), checksum failures, 10× revenue slip, P−1b gate mismatch, ramp average, funnel closure, K2b taxonomy/transport, P1 sampling, UPS losses, rounding. `attempt-3-findings-rev-ops.md`.
- rev-legal-3: pending (retry in flight).

## Attempt 4 change list (consolidated)
Coverage-factor-consistent staffing recompute + TCO; checksum fixes; revenue offset ×10 correction + net-collection assumption; P−1b ≥33 + buffer cost; ramp-weighted FTE; K3 denominator = case.created + visible-loss row + 90-day unreadable-bundle retention; K2b full taxonomy + `site.telemetry` channel; P1 sampling SOP; UPS derating; rounding pass; artifact-id namespaces (d/f/r; pair d07/d11); ingest pairing (buffer metadata by eventId; partial-pair timeout) + partition rows renamed; Δt ∈ [200,250] ms; §8.2 residue states; HSM countersign over both tokens + manifestHash + canonicalization named; first post-recovery head commits surviving entries; replay oldest-first + catch-up W; §7.1 hash-scope rule (trust-block-excluded canonical event; tuple fields in deviceRecord; JCS); witness-operated log + receipts + fork alarm; atomic append + seq-gap + hourly witness commits + App. B attribution; counter-watermark admission rule + dual-auth remote zeroization; §7.6 counter-gap analysis defined; lock-at-write = worst-case residency + App. E live/erased split; wrapper-only watermark + verifier assertion; adjudicator sizing on REVIEW_VERIFIED + rejection split; §14.2 headroom policy; portal concurrency sizing; crypto-agility note; TSA-compromise playbook; per-lane-count BOM/power deltas.
