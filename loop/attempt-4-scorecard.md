# Attempt 4 — Scorecard (independent scorer is authoritative)

| Criterion | Score | Key justification |
|---|---|---|
| Completeness & coverage | 19.5/20 | Funnel fully closed (K2b → K2c → K3 on case.created; visible-loss row); every attempt-3 finding maps to verifiable v4 sections; granularity: witness cost folded into audits, no portal availability SLO |
| Architecture & technical soundness | 23.5/25 | Two-phase binding genuinely circular-free (hash-scope rule, JCS P0-frozen, HSM over both tokens + manifestHash, all outside the immutable manifest); residuals: two micro numeric slips, no declared P0 fallback if the 80 m v2-gate HIL test fails |
| Legal, privacy & ethics | 19.5/20 | Corrected §63 map coherent across §10.1/App. F/glossary; biometrics default-off + mandatory corroboration + failure branch; quorum-safe erasure reconciles with §14.4; 2026 citations self-flagged "re-verify at P1" |
| Security & evidence integrity | 14.5/15 | Verified end-to-end; ≤1 h intra-day residual honestly stated and bounded |
| Operational feasibility | 9.5/10 | All rows independently recomputed and matching; steepest open risk: 0→256 FTE ramp with only a queue-depth trigger |
| Clarity & actionability | 9.5/10 | Named states/events/units/conventions + complete traceability; dense prose |
| **Total** | **96.0/100** | **≥ 95 → EXIT CONDITION MET at Attempt 4 of 5.** Scorer: "This is hand-off-able; remaining items are polish." |

**Independently verified checksums:** §17.2 subtotal 53.3/87.4 → total 58.6/96.1 ✓; revenue 240–480 gross / 144–384 net ✓; App. D chain ✓; §7.1 HSM scope ✓; §8.2 corroboration-failure branch ✓.

## Specialist context (attempt 4)
- rev-arch-4: Arch 24/25, Clarity 9.5/10 — no blockers; 3 majors (default-pack IDENTITY_FURNISHED dead-end; OWNER_RESPONSE_WINDOW → OWNER_PAID missing; TSA-revocation effective-time), 5 minors. `attempt-4-findings-rev-arch.md`
- rev-ops-4: Ops 8/10, completeness 17.5/20 — no blockers; 3 majors (ramp-integral FTE-yr double-count; 26→256 hiring surge infeasibility; buffer-fleet decomposition), 5 minors. `attempt-4-findings-rev-ops.md`
- rev-sec-4: Sec 13/15 — no blockers; 2 majors (offline verifier WORM-access step; TSA re-anchor vs fork-alarm collision), 4 minors. `attempt-4-findings-rev-sec.md`
- rev-legal-4: pending at loop close.

## Loop decision
**Exit condition met (96.0 ≥ 95) → loop closed at Attempt 4 of 5.** Post-exit polish (v4.1) applies the specialist majors + scorer's polish list **without re-opening the loop**; the 96.0 score applies to v4, and App. I records the v4→v4.1 changes transparently.
