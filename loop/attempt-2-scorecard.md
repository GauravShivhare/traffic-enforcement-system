# Attempt 2 — Scorecard (independent scorer is authoritative)

| Criterion | Score | Key justification |
|---|---|---|
| Completeness & coverage | 18.5/20 | All edge cases addressed; nits: terminal path for permanently unreadable plates implicit; §13.3/§16 thin |
| Architecture & technical soundness | 22/25 | Fixes verified (envelope, ingest path, frame-pair rule passes its own example); deductions: §14.2 volume basis contradicts Appendix D (10,000/h vs 2,500–10,000/day; 150,000 veh/h × 0.5–2 % = 750–3,000/h); offline profile signs tuple containing tsToken before it exists |
| Legal, privacy & ethics | 17.5/20 | Statute work accurate and sophisticated; deduction: §136A owner-response (furnish driver identity) has no workflow/state/API/SLA; "governance-mode … immutable to all roles" self-contradictory |
| Security & evidence integrity | 13.5/15 | Anchor chain genuinely independent; remaining: governance-mode wording, deferred-tsToken binding, verifier audit deferred to pre-P2 |
| Operational feasibility | 8.5/10 | Cost lines check; slips: ₹49.75 vs ₹50.5 Cr max, "26–96" vs "25–96" FTE, per-FTE cost assumption unstated; if §14.2 load were real, staffing understated ~24× |
| Clarity & actionability | 9/10 | Gates quantified, traceability verified; dense cross-referencing |
| **Total** | **89/100** | Below 95 → Attempt 3 required (3 of 5 attempts used) |

**Spot-check evidence:** clock chain §2.4↔§8.2↔K9/K13 CONSISTENT; §13.2↔Appendix D formulas CONSISTENT; §17.2 line items check (max total −0.75 Cr unexplained); App. E storage math checks BUT "3-year retention" contradicts §10.4; §14.2↔App. D CONTRADICTORY volume basis (largest defect).

## Highest-impact remaining improvements (scorer's top 8 → Attempt 3 change list)
1. Reconcile P3 volume basis (§14.2 "≥10,000 violations/h" vs App. D "2,500–10,000/day"; 150,000 veh/h × 0.5–2 % = 750–3,000/h) — pick one truth; rebase §13.2/§17.2/App. E.
2. Model the §136A owner-response workflow in §8.2 (owner furnishes driver identity → liability transfer/substitution → re-notice; SLA per State rules) + API + notice content.
3. Fix TCO/staffing arithmetic: ₹50.5 Cr max (or show contingency line), align 26–96 vs 25–96 FTE, state per-FTE loaded-cost assumption.
4. Specify offline-sealing cryptography: binding when tsToken doesn't exist yet (placeholder canonicalization or two-phase signature) + verifier acceptance rule.
5. Object Lock: use compliance mode (with DEK-shredding as the erasure mechanism) or define bypass roles + audit so "immutable to all roles" is true.
6. Terminal handling for permanently unreadable/covered plates (discard-with-log vs no-case) in §6.1/§8.2.
7. Align App. E "3-year retention" with §10.4 limitation-anchored "case + 1 year"; resize storage.
8. State shift-coverage assumptions in App. D (24/7 vs business-hours adjudication) so ÷220/÷450 formulas audit against K13.

Awaiting: rev-arch-2, rev-legal-2, rev-sec-2, rev-ops-2 (pinged; responses pending). Attempt 3 revision begins after all attempt-2 findings are collected.
