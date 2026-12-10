# Attempt 1 — Findings: rev-ops (Field Operations Realism)

**Domain score: Operations 6/10 · Completeness −5.0 (→ 15/20 potential).** Weather logic and honest discard paths strong; fails on capture-KPI realism, two-touch staffing, and site engineering.

## Completeness deductions
- −1.5 site acquisition workstream missing (permissions, utilities, survey checklist; P1 "2 sites by M3" unrealistic — permissions alone often > 3 months)
- −1.0 workforce plan beyond one ratio (adjudicators, appeals, fraud, plate-read QC, court liaison; training/shift handover)
- −1.0 electrical/thermal/lightning spec absent (load budget, 45 °C cabinet thermal, earthing/surge)
- −0.75 no evidence-yield funnel / per-site volume model (KPIs, staffing ratio, TCO can't be cross-validated)
- −0.75 no seasonal operations calendar; theft mitigation one-line only

## Findings

1. **[BLOCKER] §2.4 vs §1/§6.2 — Driver-capture ≥ 95 % unachievable:** 2W = 60–75 % of Indian corridor traffic; helmets yield no face (§6.2's own `helmet` code); truck/bus drivers outside windshield-camera geometry. **Fix:** per-class targets (cars ≥ 90 %; 2W usable-face ≤ 40–50 % with reason codes), owner-liability primary for 2W/heavy, capture-funnel KPI per class.
2. **[MAJOR] §12.1/§17.2/§2.4 — Two human touches per case but only reviewer costed; ratio internally inconsistent (400 × 90 s = 10 h > shift before plate-QC/fraud/breaks). **Fix:** phase-wise staffing table from volume model; separate adjudicator/appeals/fraud/plate-QC budgets; restate ratio with assumptions.
3. **[MAJOR] §17.2 — TCO arithmetic wrong:** bottom-up = ₹24.6–40.8 Cr before staffing vs stated ₹22–35 Cr. **Fix:** rebuild bottom-up with funnel + staffing line.
4. **[MAJOR] §5.1/§5.3/R10 — Power/thermal asserted not designed:** 150–300 W continuous load; monsoon solar −50–80 % vs 8 h UPS; battery/panel theft; Orin derates in sealed cabinet at 45 °C + solar gain without active cooling (which doubles draw); no earthing/SPD spec. **Fix:** electrical design annex (load budget, UPS autonomy math, DG option, active cooling, Class B/C SPD + earthing targets, anti-theft caging); lightning-surge survival as P1 acceptance test.
5. **[MAJOR] §13 — No site survey/permissions/pole-rights process (PWD/municipal/NHAI/NOCs = #1 schedule killer); no flood-line siting or traffic-management/maintenance-access planning. **Fix:** "P-1 site acquisition" track with named authorities/lead times; per-site survey checklist.
6. **[MAJOR] §5.2.6/§14 — Occlusion at 2,500 veh/h quantified nowhere; discard rates can gut yield and invalidate KPIs. **Fix:** trigger→sealed→approved conversion per site as first-class P1 exit metric; site-placement/geometry criteria before P3.
7. **[MINOR] §2.4 — Availability KPI ambiguous (weather/calibration suspension ≠ maintenance ≠ outage); 100 % adjudication SLA fragile. **Fix:** downtime taxonomy reported separately; p95 targets.
8. **[MINOR] §13/§15 — Spares 10 % thin (long-lead imports, RMA unmodelled); no seasonal maintenance calendar; CV detects dirt but nothing cleans it. **Fix:** 15–20 % spares + RMA model + seasonal calendar with cleaning SLAs.
9. **[MINOR] Missing — Training/shift-handover plan; signage-compliance audit prerequisite (`signage-defective` is an appeal ground). **Fix:** training annex; signage audit as go-live gate.
10. **[MINOR] §16 vs §5.2 — Wrong-side driving endemic but deferred to backlog; v1 needs deterministic wrong-direction handling. **Fix:** flag-and-suppress with reason code in §5.2; prioritize wrong-way detection where incidence is high.
