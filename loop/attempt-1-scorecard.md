# Attempt 1 — Scorecard (independent scorer is authoritative)

| Criterion | Scorer | Specialist domain scores |
|---|---|---|
| Completeness & coverage | 17/20 | rev-ops: −5.0 deductions (site acquisition, workforce, electrical, funnel, seasonal) |
| Architecture & technical soundness | 20/25 | rev-arch: 19/25 |
| Legal, privacy & ethics | 17/20 | rev-legal: 13/20 |
| Security & evidence integrity | 13/15 | rev-sec: 10/15 |
| Operational feasibility | 8.5/10 | rev-ops: 6/10 |
| Clarity & actionability | 8.5/10 | rev-arch: 8/10 |
| **Total** | **84/100** | — |

**Verdict:** below 95 threshold → Attempt 2 required.

## Blockers (must fix)
1. Evidence chain has no independent trust anchor — HSM countersignature at ingest, signed ledger heads → independent WORM, inclusion-proof verifier (rev-sec #1).
2. Owner-liability path ungrounded — MVA §136A + State rules, §133, §200; jurisdiction pack (rev-legal #1).
3. Driver-capture KPI ≥ 95 % unrealistic — per-class targets, owner-liability primary for 2W/heavy, capture-funnel KPI (rev-ops #1).

## Highest-impact improvements (scorer)
1. End-to-end DSAR/deletion workflow resolving WORM-vs-erasure conflict.
2. Statutory grounding for owner-liability notices.
3. Full STRIDE appendix + device-key-compromise handling + enrollment key ceremony + ledger-head external anchoring.
4. Photogrammetric calibration regime for the distance/time leg + cosine error.
5. Fix internal inconsistencies (event naming, > 72 h outage, overclaims).
6. Re-baseline driver-capture KPI per class + staffing for owner-liability share.
7. Capacity/storage sizing + NFRs + RPO/RTO.
8. Resource operations plan (training, ground-truth program at scale).

## Attempt 2 change list
Address all blocker/major findings from all four specialists + scorer list; see loop-log and finding files for the consolidated list (38 findings total: 3 blockers, 20 majors, 15 minors across specialists).
