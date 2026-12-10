# Attempt 4 — Findings: rev-ops-4 (Field Operations Realism)

**Domain score: Operations 8/10 · Completeness 17.5/20 (−2.5). No blockers.** Staffing chain arithmetically sound end-to-end (every §13.2 row verified vs App. D with ×7/5; checksums ✓; revenue ✓; UPS ✓; funnel chain ✓). Residues: ramp→cost conversion, hiring surge feasibility, buffer-fleet decomposition.

## Completeness deductions (−2.5)
- −1.0 no hiring/training throughput or phased-staffing plan for the P3 step; per-column volume bases implicit
- −0.5 cost-window convention unstated; no K12-failure sensitivity for steady staffing
- −0.5 coverage model omits leave/attrition; no 4-lane UPS sizing; buffer-fleet line not decomposable
- −0.5 SoT label slips ("cases" vs sealed-bundle basis; 665 vs 675 TB; supervisor coefficient)

## Findings

1. **[MAJOR] (v3 fix incomplete) §17.2 + App. D — FTE-yr double-count.** Ramp integral = 13×3 + 26×3 + 256×3 + 117×24 = 3,693 FTE-months = **307.75 FTE-yr** → staffing **₹21.5–33.9 Cr**; "≈112 FTE" is the 33-staffed-month average (3,693/33), and multiplying it by 3 years double-counts ~28 FTE-yr; subtotal/total shift ~₹2–3 Cr. **Fix:** declare the cost window (M0–M36 → avg ≈103 FTE, ₹21.5–33.9 Cr) or extend steady to M39 explicitly; re-derive checksums. *(Converges with arch-4 F5.)*
2. **[MAJOR] (new) §13.1/§13.2/§13.3 — P2→P3-early jump 26→256 payroll FTE in ≤ 3 months is infeasible:** ~230 hires through a 2-week curriculum ≈ 18 certified staff/week with no trainer/seat capacity, hiring lead time, or attrition backfill; the reactive hiring trigger cannot deliver a 10× step. **Fix:** hiring/training throughput plan (trainer ratio, cohort cadence, pipeline start M6) or phase the 256-target over P3 corridor activation.
3. **[MAJOR] (v3 fix incomplete) §17.2 — buffer-fleet line ₹3.00–4.80 Cr ≈ 16-lane capex only** (16 × ₹18–30 L); 2.5-yr hold ops (~₹3–5 Cr) invisible. **Fix:** decompose (lanes, capex, hold-ops rate); re-checksum.
4. **[MINOR] (new) App. D/§12.1 — supervisor 0.18× doesn't reconcile with stated activity:** (10 % decisions + 100 %×2 % rejections) = 12 % × 220 × 40–60 s ≈ 0.05–0.07 reviewer-equivalents. **Fix:** widen stated scope (escalation rework, calibration) or recompute to ~0.08–0.10. *(Converges with arch-4 F8.)*
5. **[MINOR] (new) App. D + App. E — PostgreSQL rows are sealed-bundle counts (4,040/16,150/day × 1,095 = 4.4–17.7 M), not cases** (true case basis 4.25–17.0 M; design 10.3 M). **Fix:** relabel "sealed bundles (DB upper bound)" or re-derive on case.created.
6. **[MINOR] (new) App. E — resident upper bound (266 + 4) × 2.5 = 675 TB, stated 665.** **Fix:** 675. *(Converges with arch-4 F4.)*
7. **[MINOR] (new) App. C/§5.1 — UPS math covers 300/460 W but the 4-lane design load is 480 W** (4.36 kWh = 91 % of 4.8 usable; ~20 % mid-life fade voids 8-h autonomy); no 4-lane UPS variant. **Fix:** state 4-lane UPS sizing (extra string or DG-first policy).
8. **[MINOR] (new) §13.2/App. D — ×7/5 omits annual leave (~15–20 %), training days, attrition backfill** (steady payroll understated ~15–20 FTE); per-column site-count × incidence not printed. **Fix:** add leave/attrition factor; print per-column volume bases.
