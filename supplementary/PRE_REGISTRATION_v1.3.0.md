# Pre-Registration Protocol: BASICs `v1.3.0` Generalisation & Fair Baseline Evaluation

**Status:** Originally frozen in commit `87d5783` before executing the first batch of unseen test runs; **subsequently invalidated as untouched confirmatory evidence** when `pefCrowd.ts` was updated to fix spurious diagonal zig-zags in straight corridors (discovered via `NIST_Verif_2_1_Cardinal`). All `v13_unseen_layouts.csv` numbers in `v1.3.0` are therefore labeled **`post_fix_rerun_unseen_3_after_cardinal_step_fix`**.

## 0. Parameter Provenance (`lambda`, `mu`, `k`)
- **Table III per-scenario defaults** (`kv_school_campus`: `lambda=22, mu=1.5, k=5`; `odisha_flood_ward`: `lambda=11, mu=1.4, k=5`; `crowd_hall`: `lambda=20, mu=0.8, k=4`): hand-chosen during initial `v1.0` scenario authoring; **no tuning script or optimization log exists in the repository**.
- **Universal shared vector** (`alpha=7.5, beta=0.55, lambda=18.0, mu=1.2, hCrit=0.70, k=5`): introduced in `v1.2.0` (`run_supplementary_experiments.ts` / `val_holdout_seeds.csv`, informed by `sweep_reroute_k.csv` and `sweep_lambda_mu.csv` on KV School `S1`) as a fixed heuristic compromise across the 3 original scenarios.

## 1. Layout Split (Zero Parameter Tuning on Test Geometries)
- **Tuning / Calibration Set (`S_tune`):** Existing three bundled scenarios (`kv_school_campus`, `odisha_flood_ward`, `crowd_hall`) used previously to calibrate Table III defaults and the universal shared vector.
- **Unseen Held-Out Test Set (`S_test`):**
  1. `phc_clinic_fire_test` (`fire`, `N=200`, delayed East Main Gate closure at `tick=16` / `8.0 s`)
  2. `hostel_corridor_fire_test` (`fire`, `N=240`, U-shaped dormitory corridor, hazard spread only)
  3. `coastal_bazaar_flood_test` (`flood`, `N=220`, sunken creek basin, `t=0` shutter closure at `(42, 14)`)

## 2. Frozen Engine Parameters (`v1.3.0`)
No parameters were adjusted after inspecting test-layout outcomes. All unseen test runs use:
- **Density kernel normalization:** `densityNormalization = 'walkable_only'` (dividing `3x3` occupant sum by walkable patch area `walkableCells * 0.25 m^2`).
- **Frozen universal routing/PEF vector (from `v1.2.0` Table III universal vector):**
  - `alpha = 7.5`, `beta = 0.55`, `lambda = 18.0`, `mu = 1.2`, `hCrit = 0.70`, `rerouteInterval = 5` ticks
  - Fire spread parameters on fire tests (`fireSpreadRate = 0.08`, clinic wind `(0.2, 0.05)`, hostel wind `(0.1, -0.15)`); Flood parameters on flood test (`rainRate = 0.016`, `gamma = 0.14`).
- **Held-out Seed Set (`S2`):** `seed_i = (900001 + 7919 * i) >>> 0` for `i = 0..99` (`M = 100` matched seeds per arm/layout), strictly disjoint from `S1`.
- **Observation Horizon:** `maxTicks = 280` (`tau = 140.0 s`, `dt = 0.5 s`).

## 3. Baseline Arms Tested on Identical Paired Seeds
1. `legacy_static` — `t=0` geometric Dijkstra (`lambda=0, mu=0`), ignoring closures & `t=0` hazards.
2. `static_closure_aware` — `t=0` Dijkstra (`lambda=0, mu=0`), respecting closures and `t=0` lethal hazards (`h >= hCrit`), no mid-run replanning.
3. `replan_on_closure` — `lambda=0, mu=0`, replanning **only** when a doorway/exit closure state changes (`scheduledClosures` / interactive toggle).
4. `periodic_zero_weight` — `lambda=0, mu=0`, periodic `k=5` replanning respecting closures and binary hazard cutoff (`h >= hCrit`) without graded `(lambda, mu)` weights.
5. `dynamic` — Full periodic `k=5` weighted Dijkstra (`lambda=18.0, mu=1.2`) + immediate recompute on closure/tap.

All non-legacy baselines (`static_closure_aware`, `replan_on_closure`, `periodic_zero_weight`, `dynamic`) retain identical Stage 2 local PEF weights (`alpha=7.5, beta=0.55`) and exclude closed exits from local composite potential `Phi`.

## 4. Analysis Plan (Confirmatory vs. Exploratory)
- **Unit of statistical analysis:** Individual **simulation run** (`n = 100` paired seeds per arm/layout; never individual agents within a run).
- **Confirmatory Primary Endpoints (Unseen Test Layouts `S_test`, `dynamic` vs. `static_closure_aware` & `dynamic` vs. `periodic_zero_weight`):**
  1. Restricted Mean Time to 95% Evacuation (`RMST95` at `tau = 280` ticks, reported as `ΔRMST95` with paired-seed bootstrap 95% CI, `B = 5,000`, plus exact sign test and Wilcoxon signed-rank `p`).
  2. 95%-Completion Rate (`R95`, exact McNemar test + `ΔR95` risk difference with 95% CI).
  3. Safe Evacuation %, Trapped %, and Unresolved Active Fraction (`unresolved_count / N`) at `tau = 280` ticks (reported with Hodges-Lehmann / rank-biserial effect sizes and Cohen's `dz` + 95% CIs).
- **Exploratory Analyses:**
  - Fair baseline decomposition across all 5 strategies on tuning layouts (`v13_fair_baselines.csv`).
  - Density normalization A/B sensitivity (`fixed_3x3` vs. `walkable_only`, `v13_density_ab.csv`).
  - NIST TN 1822 / IMO MSC.1/Circ.1533 verification suite, Weidmann/Seyfried fundamental diagram, and JuPedSim comparison.
- **Outcome Integrity:** All results—including any null, attenuated, or negative differences relative to `periodic_zero_weight` or `fixed_3x3`—will be reported as observed without post-hoc retuning.
