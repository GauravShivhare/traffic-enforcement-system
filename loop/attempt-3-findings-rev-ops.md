# Attempt 3 — Findings: rev-ops-3 (Field Operations Realism)

**Domain score: Operations 6.0/10 · Completeness 16.5/20 (−3.5).** App. D volume chain, §14.2 targets, divisors, §13.2 P3 columns, K10 envelope, K9c, shadow adjudicators, App. C, App. E — all independently recomputed and verified consistent. Capped because the headline claim ("one volume model drives capacity, staffing, load testing") fails at the three consumption points: headcount semantics, checksum rows, revenue offset. All mechanical.

## Completeness deductions (−3.5)
- −1.0 funnel not closed: no ANPR-passage stage between verified trigger and case creation; K3's denominator absorbs sealed-but-never-cased `plate.unreadable` bundles (§6.1 vs K3)
- −0.75 K2b taxonomy incomplete vs §5.2 discard types; no named edge→core transport carries daily histograms (2-call ingest cap conflict)
- −0.75 ×1.3 buffer sites uncosted in §17.2; no TCO sensitivity if K12 slips
- −0.5 P1 planning incidence + shadow-adjudication sampling SOP absent (K3/K13 measurability)
- −0.5 §13.2 P1/P2 columns not reproducible from App. D formulas

## Findings

1. **[BLOCKER] (v2 fix incomplete) §13.2/App. D/§17.2 — staffing reports shift-slots as payroll FTE; the stated 4.2 FTE/seat factor never applied.** 73 "reviewers" = 73.4 shifts/day → ×7/5 ≈ **103 FTE** (or 24.5 seats × 4.2). Same for adjudicators 49→~69, appeals 29→~40, supervisors 13→~18. **P3 early 185→~253; steady 80→~105.** Cascade: §17.2 time-weighted ≈120 FTE ⇒ staffing ₹25–40 Cr; subtotal ₹52–85 Cr; **total ≈ ₹57–94 Cr** (not ₹47.9–79.2). **Fix:** define divisor semantics (cases/8-h shift), convert to payroll FTE (×7/5 for 7-day intake or 4.2/seat for 24/7; state work-week assumption), recompute §13.2 + §17.2, reconcile §12.1 wording.
2. **[MAJOR] (v2 fix incomplete) §13.2 — P1/P2 total rows fail checksum.** P1 rows sum 11–14 (stated 10–13; plate-QC row omitted from total); P2 rows sum 23–33 (stated 24–32). P3 columns sum exactly (185, 80 ✓). §17.2 ramp anchored at "P2 (24)" — a value under no convention. **Fix:** recompute totals; state endpoint-sum convention; re-anchor ramp.
3. **[MAJOR] (new) §17.2 — revenue-offset line off ~10×.** 8,200/day × ₹1,000–2,000 × 300 days = **₹246–492 Cr/yr**, stated ₹25–49 Cr (lakh/crore slip). **Fix:** recompute; add realization-rate assumption (sanctioned ≠ collected); governance note that KPIs are not revenue-linked (annual report).
4. **[MAJOR] (new) §13.0b/§17.3/R11 — P−1b M9 target ≥30 fails its own ×1.3 gate** (25 × 1.3 = 32.5 → ≥33). Buffer sites uncosted. **Fix:** raise target to ≥33; state per-boundary gate values (≥3 by M3); add buffer-site cost line or justify energized-but-undeployed cost.
5. **[MAJOR] (v2 fix incomplete) §17.2 — "3-yr average ≈ 80 FTE" doesn't follow the stated ramp** (≈11×3 + 24×3 + 185×9 + 80×18) ÷ 36 ≈ **89–90 FTE**; understates by ₹1.7–3.2 Cr (before F1). **Fix:** weighted average from ramp; restate checksums.
6. **[MINOR] (v2 fix incomplete) K3/§6.1/App. D — K3 denominator absorbs machine plate-read failures.** `plate.unreadable` creates no case; K3 says "sealed → approved". **Fix:** K3 denominator = `case.created`; add visible-loss row (sealed → case-created, reason `plate.unreadable`) to App. D; align §6.1 wording.
7. **[MINOR] (v2 fix incomplete + new) K2b auditability.** (a) Taxonomy lists 3 reasons; §5.2 also logs emergency suppression (§5.2.5) + visibility auto-suspension (§5.3) — denominators/comparability undefined. (b) Histograms produced by edge-internal events; no named transport to core (2-call cap). **Fix:** extend taxonomy to all §5.2 reasons (or define denominator precisely); name the channel (daily `site.telemetry` via heartbeat path, sized in §14.2).
8. **[MINOR] (new) §12.1/§13.1 — P1 shadow-adjudicator capacity unchecked vs funnel.** 1–2 × 280 = 280–560/day vs sealed 323–2,125/day at 2 pilot sites (0.5–2 %). **Fix:** state P1 planning incidence + stratified sampling protocol (or staff 3–5 for the upper half).
9. **[MINOR] (new) App. C — UPS runtime ignores inverter losses + thermal-worst-case load.** 8.0 h only at 100 % efficiency; at 85–90 % ≈ 6.8–7.2 h; at 460 W ≈ 4.7 h. **Fix:** size on thermal-worst-case incl. losses (3× 100 Ah or stated 6–7 h derated runtime).
10. **[MINOR] (new) App. D/App. E/§17.2 — rounding slips undercut the "checksummed" claim.** 4,050 vs 4,037.5; 10.7 M vs 10.62 M; 1.60 vs 1.62; ≈8,200 vs ≈8,240. **Fix:** one rounding pass with stated convention (e.g., 3 significant figures), applied consistently.

**Summary:** qualitative field-realism layer genuinely fixed and mutually consistent; what remains is numeric hygiene at consumption points — F1 alone moves §13.2, §17.2, and the headline total.
