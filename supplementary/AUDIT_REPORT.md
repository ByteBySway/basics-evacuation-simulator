# BASICs Repository Audit Report

## 1. Dataset Validation & Execution Accounting (`analysis/dataset_audit.json`)

All six experimental CSVs were validated by `analysis/validate_datasets.py`:

| Dataset | Executed Rows | New Unique Configs | Reused Configs |
|---|---:|---:|---:|
| `app/benchmark_results.csv` | 600 | 600 | 0 |
| `data/ablation_5mode.csv` | 1,500 | 900 | 600 |
| `data/sweep_reroute_k.csv` | 360 | 320 | 40 |
| `data/sweep_crowd_N.csv` | 540 | 450 | 90 |
| `data/sweep_lambda_mu.csv` | 300 | 255 | 45 |
| `data/val_holdout_seeds.csv` | 900 | 900 | 0 |
| **Total** | **4,200** | **3,425** | **775** |

### Why Repeated Executions Equal 775 (Not 745)
Computing the effective parameter tuple `(scenario_id, seed, routing_mode, agent_count, alpha, beta, eff_lambda, eff_mu, hCrit, eff_reroute_interval)` across all 4,200 rows confirms **775** repeated executions:
- `600`: `static`/`static_pef` and `dynamic` runs shared between `benchmark_results.csv` and `ablation_5mode.csv`.
- `40`: `k=5` runs for `kv_school_campus` and `odisha_flood_ward` shared with `benchmark_results.csv` (`crowd_hall` default `k=4` is not in `{1,2,5,10,20,40}`).
- `90`: default-`N` (`N=200` KV/Odisha, `N=300` Crowd Hall) runs in `sweep_crowd_N.csv` (`15 seeds × 3 scenarios × 2 modes`).
- `45`: `sweep_lambda_mu.csv` overlaps with `S1[0..14]` at `(22, 1.5)` (15 default `dynamic` runs), `(0, 1.5)` (15 `crowd_only` runs in `ablation_5mode.csv`), and `(22, 0)` (15 `hazard_only` runs in `ablation_5mode.csv`).

## 2. Cross-Dataset & Seed-Set Verification
- **Seed disjointness**: `S1` (100 seeds) and `S2` (100 seeds) have empty intersection (`S1 ∩ S2 = ∅`).
- **Cross-dataset match**: All 600 shared `(scenario_id, seed, mode)` pairs between `benchmark_results.csv` and `ablation_5mode.csv` match identically on `evacuated_count`, `trapped_count`, `t95_ticks`, `t100_ticks`, `reached_95`, `reached_100`, `peak_bottleneck_density_agents_m2`, and `congested_agent_ticks_per_agent`, with `max_safe_evac_rate_pct_rounding_diff = 0.0033` pp.

## 3. Statistical Methodology & Strict JSON Corrections
- **Non-finite JSON fix**: When paired `PeakRho` differences have zero variance (`kv_school_campus`, all differences `0.0`), `t_test_p_rho` is now emitted as JSON `null` with an explanatory `t_test_p_rho_note` instead of invalid `NaN`. Serialization enforces `allow_nan=False`.
- **Methodological label fix**: The previous `stratified_mantel_haenszel()` function computed a continuity-corrected 1-df chi-square over pooled discordant paired event-order wins/losses `(W, L)`. It has been accurately renamed to `paired_event_order_chi2()` and documented as the asymptotic McNemar-type chi-square counterpart to the exact paired sign test.

## 4. Software, Statistical & Checksum Verification
- **TypeScript tests**: `16/16` Vitest unit tests passed (`app/tests/engine.test.ts`).
- **Production build**: `tsc --noEmit && vite build` succeeded cleanly.
- **Python tests**: `12/12` unit and artifact tests passed (`analysis/test_statistics.py`).
- **Checksums**: `16/16` tracked datasets, JSON summaries, tables, and figures verified via `data/CHECKSUMS.sha256`.

## 5. Validation Scope & Limitations
- All evacuation scenarios, flood-conservation checks (`data/val_flood_ca_200ticks.csv`), and computer-vision floorplan benchmarks (`data/val_cv_synthetic.csv`) are **synthetic** computational experiments.
- No empirical human evacuation drill trajectories, NIST FDS+Evac runs, 2D shallow-water hydrodynamic solver benchmarks, or photographed physical paper floorplans are included in this release.
