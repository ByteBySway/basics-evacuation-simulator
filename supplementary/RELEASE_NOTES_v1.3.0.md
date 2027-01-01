# Release Notes: BASICs v1.3.0 — Fair Closure-Aware Baselines, Cardinal-Step Fix, Unseen Layouts & Standards Validation

> **Status:** Published release — merged into `main` at `2467964` (`24679646c1a2b2b398b7d290121017a9fac87548`), tagged `v1.3.0`, published on GitHub Releases (`2026-12-30T06:53:32Z`), and archived on Zenodo under version DOI [`10.5281/zenodo.25781840`](https://doi.org/10.5281/zenodo.25781840). Prior release `v1.2.0` (`addcffd`) and version DOI `10.5281/zenodo.25763471` remain preserved untouched; use concept DOI `10.5281/zenodo.25763470` for all versions. Note: the `v1.3.0` GitHub release currently carries no uploaded assets, and the separate 12-page manuscript PDF corresponds to the `v1.2.0` baseline (see `supplementary/AUDIT_REPORT.md`).

## Summary of Methodological Improvements Over v1.2.0

### 1. Cardinal Step-Efficiency Fix (`pefCrowd.ts`)
- Fixed neighbor potential scoring to rank candidates by potential descent per unit step distance `(curPhi - nPhi) / stepDist` so equal-`nPhi` diagonal zig-zags (`sqrt(2)` budget cost for `1` cell axial advance) do not slow straight-corridor travel from `1.000 m/s` to `0.877 m/s`. Verified with a TDD regression test (`30/30` Vitest tests).

### 2. Fair Routing Baselines & Deterministic Scheduled Closures
- Preserved `legacy_static` (`static`) and added `static_closure_aware`, `replan_on_closure`, and `periodic_zero_weight` (`lambda=0, mu=0`) evaluated on identical paired seeds.
- Across the 3 original scenarios, `static_closure_aware` and `replan_on_closure` match bit-for-bit on Odisha Ward, Crowd Hall, and all evacuation/time endpoints (differing by `0.035` max in `congested_agent_ticks_per_agent` on `8/100` KV School seeds, `23.53` vs `23.52`); on **Crowd Hall**, `dynamic` (`RMST95 = 77.88t / 38.94s`, `KM med 78.0`) is slower than `periodic_zero_weight` (`73.95t / 36.98s`, `KM med 74.0`), trading `+3.93t` congestion-avoidance detour (`12.38` vs `14.42`) for `99.98%` vs `99.89%` survival.

### 3. Post-Fix Unseen Layout Generalisation (`supplementary/PRE_REGISTRATION_v1.3.0.md`)
- Note on parameter provenance: Table III defaults were hand-calibrated in `v1.0` with no saved tuning log; the universal vector (`lambda=18.0, mu=1.2, k=5`) was selected heuristically in `v1.2.0`. Because `pefCrowd.ts` was updated after initial runs, `v13_unseen_layouts.csv` (`S2`, `M=100`) is labeled **`post_fix_rerun_unseen_3_after_cardinal_step_fix`**.
- `phc_clinic_fire_test`: `dynamic` (`98.32%` safe, `85.0%` R95, `125.09t`) beats `static_closure_aware` (`66.94%`, `+31.38 pp`), `replan_on_closure` (`93.75%`, `+4.58 pp [3.40, 5.83]`), and `periodic_zero_weight` (`96.56%`, `+1.76 pp [1.35, 2.21]`).
- `hostel_corridor_fire_test`: `dynamic` (`95.17%` safe, `78.0%` R95, `113.52t`) beats `static_closure_aware` / `replan_on_closure` (`91.97%`, `rank_biserial_t95 = +0.534 [0.287, 0.729]`), and gains `+1.01 pp [0.79, 1.25]` over `periodic_zero_weight` (`94.16%`) with `+4.79 [-1.17, +12.80]` ticks mean `RMST95` difference (identical `KM med = 75.0` t, opposite-sign `rank_biserial_t95 = -0.365 [-0.624, -0.110]`, Wilcoxon `p = 0.0074`).
- `coastal_bazaar_flood_test`: `dynamic` (`100.00%` safe, `100.0%` R95, `83.04t`) beats `static_closure_aware` / `replan_on_closure` (`96.25%`) and `periodic_zero_weight` (`96.62%`) at higher mild congestion (`11.62` vs `10.67`/`10.76`).

### 4. Walkable-Only Density, Standards (`5/7` Distinct Pass) & JuPedSim `1.4.3`
- Switched default 3x3 density normalization to `walkable_only`; `compare_reproduction.py` and `full-reproduction.yml` now verify all `v1.3.0` simulation, standards, flow-density, and JuPedSim outputs.
- **NIST TN 1822 / IMO MSC.1/Circ.1533 (`Annex 3, Appendix 2`):** `5/7` distinct tests pass (including `Verif.2.1 Cardinal` at `25.0s / 1.000 m/s`), `2/7` fail (`Verif.5.2/Test 4 Max Flow` `6.667 p/s > 1.33 p/s`, `IMO Test 9 Exit Halving` `1.07x`).
- Corridor/bottleneck flows exceed Weidmann (`1.59-1.97` vs `1.03-1.22 p/s/m`) and Seyfried (`1.56-5.97` vs `0.95-4.75 p/s`); zero-hazard Crowd Hall clears `3.40x` faster than JuPedSim `1.4.3` (`mean T95 = 37.15 s` vs `126.22 s`).
