# Release Notes Draft: BASICs v1.3.0 — Fair Closure-Aware Baselines, Pre-Registered Unseen Layouts & Standards Validation

> **Status:** Draft only — staged on `feat/v1.3.0-fair-validation`. Tagged `v1.2.0` (`addcffd`) and Zenodo DOI `10.5281/zenodo.25763471` remain untouched until maintainer review and approval.

## Summary of Methodological Improvements Over v1.2.0

### 1. Fair Routing Baselines & Deterministic Scheduled Closures
- Preserved `legacy_static` (`static`) for backward traceability while adding four fair comparative baselines in `types.ts`, `pefCrowd.ts`, and `simulation.ts`:
  - `static_closure_aware`: respects `t = 0` door/exit closures and `h >= hCrit` hazards with no mid-run replanning.
  - `replan_on_closure`: `lambda = 0, mu = 0`, replanning only when door/exit closures change (`scheduledClosures` / live toggle).
  - `periodic_zero_weight`: `lambda = 0, mu = 0`, periodic `k`-tick replanning around closed exits and lethal hazards without graded `(lambda, mu)` weights.
  - `dynamic`: periodic `k`-tick weighted Dijkstra (`lambda, mu`) + closure triggers.
- Clarified default scenario `rerouteInterval` (`k = 5` ticks / `2.5 s` for KV School, Odisha Ward, and all unseen `v1.3.0` test layouts; `k = 4` ticks / `2.0 s` for Crowd Hall).

### 2. Pre-Registered Generalisation on Unseen Layouts (`supplementary/PRE_REGISTRATION_v1.3.0.md`)
- Froze universal parameters (`alpha = 7.5, beta = 0.55, lambda = 18.0, mu = 1.2, hCrit = 0.70, k = 5`, `walkable_only`) prior to running three brand-new unseen scenarios (`phc_clinic_fire_test` with delayed gate closure at `tick = 16`, `hostel_corridor_fire_test`, `coastal_bazaar_flood_test`) across held-out seeds `S2` (`M = 100` pairs/layout; zero post-hoc retuning).
- **Confirmatory outcomes (vs. `static_closure_aware` and `periodic_zero_weight`):**
  - `phc_clinic_fire_test`: `dynamic` reaches `98.28%` safe / `87.0%` R95 (`0.00%` unresolved) vs. `static_closure_aware` (`66.34%` safe / `0.0%` R95, `8.24%` unresolved; `Delta Safe = +31.93 pp [31.04, 32.90]`), `replan_on_closure` (`93.22%`), and `periodic_zero_weight` (`96.17%`; `Delta Safe = +2.10 pp [1.64, 2.60]`, `Delta RMST95 = +45.38t [31.82, 59.88]`).
  - `hostel_corridor_fire_test`: `dynamic` achieves `95.33%` safe (`+3.39 pp` vs. `static_closure_aware`, `+1.12 pp [0.87, 1.40]` vs. `periodic_zero_weight`) with a statistically null `RMST95` latency delta vs. `periodic_zero_weight` (`+3.81 [-1.85, +11.32]` ticks).
  - `coastal_bazaar_flood_test`: `dynamic` eliminates timeouts (`100.0%` R95, `99.98%` safe) vs. `static_closure_aware` (`69.0%` R95, `95.45%` safe) and `periodic_zero_weight` (`70.0%` R95, `95.60%` safe; `Delta Safe = +4.38 pp [4.11, 4.65]`, Wilcoxon `p_t95 = 0.878`), at a small congestion tradeoff (`14.49` vs. `13.30`/`13.48`).

### 3. Walkable-Only Density Kernel Normalization & `v1.2.0 -> v1.3.0` Delta
- Default 3x3 density normalization switched from fixed `2.25 m^2` (`fixed_3x3`) to walkable patch area (`walkable_only`), removing artificial density dilution next to walls/doorways.
- Under `walkable_only`, Odisha dynamic `PeakRho` rises `3.667 -> 4.000/m^2` and congestion metrics rise (`+0.04` to `+2.72`), causing a modest `RMST95` slowdown on `kv_school_campus` (`102.8 -> 112.3` ticks, `+9.5t`; `R95` `88% -> 87%`, `Safe` `97.81% -> 97.87%`). Static `odisha_flood_ward` reports `7.74 +/- 2.89` (`3.87%`) unresolved agents at `tau = 280`.

### 4. Verification Standards, Flow-Density & JuPedSim `1.4.3` Comparison
- **NIST TN 1822 & IMO MSC.1/Circ.1533 (adapted to building grids):** passes diagonal isotropy (`1.010 m/s`), corner rounding (`20/20`, `0` violations), response delay (`early = 0, 10/10`), and component availability (`Verif.4.1`), while **failing** cardinal single-agent speed (`0.877 m/s` vs `1.00 m/s`), unthrottled 1 m bottleneck flow (`6.250 p/s` vs `<= 1.33 p/s`), and exit-halving ratio (`1.07x` vs `~2x`).
- **Published Fundamental Diagram & External Tool:** corridor specific flow (`1.76-1.91 p/s/m`) and bottleneck scaling (`1.62-5.97 p/s`) exceed Weidmann (`0.98-1.16 p/s/m`) and Seyfried (`0.95-4.75 p/s`), and BASICs clears zero-hazard Crowd Hall `3.09x` faster than `JuPedSim 1.4.3` (`40.90 s` vs `126.22 s`), confirming uncalibrated discrete CA discharge limits.

### 5. Explicit Model Limits & Verified Reproducibility
- Fire intensity `h in [0, 1]` is dimensionless; dynamic routing uses snapshots without hazard forecasting; and synthetic simulator outputs provide no life-safety egress certification.
- Re-verified against pinned **R `4.3.3` / `survival 3.5-8`** across `20` cases / `200` event-time points (`max |diff| = 6.661e-16 <= 1e-12`, `0` `NA`/`None` mismatches), `29/29` Vitest tests, `21/21` Python unit/validator tests, and `31/31` SHA-256 checksums on branch `feat/v1.3.0-fair-validation`.
