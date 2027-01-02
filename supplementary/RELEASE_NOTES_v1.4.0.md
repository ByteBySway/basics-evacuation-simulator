# BASICs v1.4.0 Release Notes

**Status:** Published release — merged into `main` at `4ff18f8` (engine fixes merged via PR #30 at `262c0cd`; dataset/CI PR #31 at `4ff18f8`), tagged [`v1.4.0`](https://github.com/Suryansh7174/basics-evacuation-simulator/releases/tag/v1.4.0) with `BASICs_Research_Paper_v1.4.0_IEEE.pdf` and `SUPPLEMENT_ENGINEERING_AUDIT.md` attached, and archived on Zenodo under version DOI [`10.5281/zenodo.25890542`](https://doi.org/10.5281/zenodo.25890542).

**Prior archived release:** `v1.3.0` (`10.5281/zenodo.25781840`, concept DOI `10.5281/zenodo.25763470`).

## Summary of Changes

### 1. Simulation Engine Corrections (Merged in PR #30, `262c0cd`)
- **Active `0.22` backtracking hysteresis (`app/src/engine/pefCrowd.ts`):** Moved `a.prevX = a.x; a.prevY = a.y;` inside actual-movement blocks (both normal movement and emergency escape branches) so pausing/blocked ticks no longer silently disable the backtracking penalty.
- **Opt-in doorway-capacity cap (`exitSpecificFlowPsPerM`, default `0`/off):** Remainder-preserving token-bucket limiter scaled by `cellSizeMeters * tickSeconds` (`simulation.ts` passes `scenario.tickSeconds`).
  - **Initial credit semantics:** Each open sink cell initializes with `1.0` credit (`exitCredit.fill(1)`), granting a one-entry initial burst allowance per open sink cell before throttling accrues at `exitSpecificFlowPsPerM * s * dt` credits/tick.
  - **Nominal grid-width approximation:** Applies specific flow (`1.3 p/s/m`) to nominal grid clear width (`n_cells * 0.5 m`) without subtracting SFPE boundary layers.
  - **Remainder preservation:** Storing up to `1 + min(perTick, 0.9999)` avoids the 23% truncation loss of a naive `min(1, ...)` clamp while guaranteeing at most one admission per cell per tick.
- **Regression tests (`app/tests/repair_regressions.test.ts`):** Added 3 tests (`33/33` Vitest total: `16` engine + `17` regression) verifying active backtracking hysteresis across waiting ticks, `1.0 m` doorway throttling (`1.282 p/s <= 1.33 p/s`), and initial 1-credit burst + steady-state short-window admission rate.

### 2. Reproducible 6,000-Run Benchmark & Portable Workflows
- **6,000 simulation runs using matched seed sets** (`6 layouts x 5 policies x 100 seeds x 2 cap regimes = 6,000` individual runs; paired by seed for inference) archived under `data/v14/`:
  - `v14_fair_baselines_cap0.csv` & `v14_fair_baselines_cap13.csv` (`1,500` rows each)
  - `v14_unseen_layouts_cap0.csv` & `v14_unseen_layouts_cap13.csv` (`1,500` rows each)
  - `v14_standards_and_flow.json` (NIST Verif.5.2 / IMO Test 4, IMO Test 9 over 10 seeds, Weidmann corridor curve, Seyfried bottleneck sweep, zero-hazard Crowd Hall vs. JuPedSim `1.4.3`)
- **Portable runners:** `app/scripts/run_v14_experiments.ts --out-dir <path>` and `analysis/analyze_v14.py` (producing `analysis/v14_summary_stats.json` and `fig_v14_*.png`).
- **Strict checksum manifest:** `data/v14/CHECKSUMS.sha256` (`9/9` artifacts verified via `python analysis/verify_checksums.py --v14 --verify`).
- **Clean-clone CI workflow:** `.github/workflows/full-reproduction-v14.yml` (`workflow_dispatch`) independently regenerates all 6,000 runs, standards JSON, summary stats, and PNGs and compares deterministic fields against committed outputs.

### 3. Headline Findings (Fair Baseline: `dynamic` - `periodic_zero_weight`)
- **Unthrottled (`cap = 0`):** `Delta Safe = +0.10` to `+3.36 pp`. Four layouts show clear `RMST95` reductions (`7.2-17.6 s`, 95% CIs exclude zero), `hostel_corridor_fire_test` shows a small uncertain difference (`-0.47 s [-3.86, +2.93]`), and `crowd_hall` shows a clear `+1.84 s` detour penalty.
- **SFPE-capped (`cap = 1.3 p/s/m`):** Passes NIST/IMO Test 4 (`1.282 p/s <= 1.33 p/s`). IMO Test 9 averages `1.55x` (`1.47-1.62x`, slightly below the `1.6x` lower bound). Queueing eliminates the `lambda/mu` safety margin on narrow fire layouts (`kv_school_campus: +0.06 pp [-0.50, +0.61]`; `hostel_corridor_fire_test: -0.04 pp [-0.33, +0.26]`) while preserving gains on flood and multi-path layouts (`+1.95` to `+3.38 pp`).

### 4. Licensing & Disclosures
- **Dual license:** Source code is MIT (`LICENSE`); datasets, tables, figures, and documentation are CC-BY-4.0 (`DATA_LICENSE`).
- **Validation limits:** All evacuation, flood, and floorplan evaluations remain synthetic/computational; no human-drill trajectories, FDS fire simulations, Saint-Venant hydrodynamic benchmarks, or photographed floorplans are included.
