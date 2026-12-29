# BASICs Repository Audit Report

## 1. Dataset Validation & Execution Accounting (`analysis/dataset_audit.json`)

All six primary/extended simulation CSVs were validated by `analysis/validate_datasets.py`:

| Dataset | Executed Rows | New Unique Configs | Reused Configs |
|---|---:|---:|---:|
| `app/benchmark_results.csv` | 600 | 600 | 0 |
| `data/ablation_5mode.csv` | 1,500 | 900 | 600 |
| `data/sweep_reroute_k.csv` | 360 | 320 | 40 |
| `data/sweep_crowd_N.csv` | 540 | 450 | 90 |
| `data/sweep_lambda_mu.csv` | 300 | 255 | 45 |
| `data/val_holdout_seeds.csv` | 900 | 900 | 0 |
| **Total** | **4,200** | **3,425** | **775** |

Validated checks include: required base and dataset-specific columns, finite numeric values, integer type checks, physical conservation (`0 <= evacuated_count + trapped_count <= agents_total`), `safe_evac_rate_pct` rounding consistency (`100 * E / N`), tick-second consistency (`t_seconds = 0.5 * t_ticks`), completion flags (`reached_95`, `reached_100`) vs. the `280`-tick administrative censoring horizon, valid non-negative JSON `exit_group_counts` summing to `evacuated_count`, and exact experimental grid membership.

### Why Repeated Executions Equal 775
Computing the effective parameter tuple `(scenario_id, seed, routing_mode, agent_count, alpha, beta, eff_lambda, eff_mu, hCrit, eff_reroute_interval)` across all 4,200 rows confirms **775** repeated executions:
- `600`: `static`/`static_pef` and `dynamic` runs shared between `benchmark_results.csv` and `ablation_5mode.csv`.
- `40`: `k=5` runs for `kv_school_campus` and `odisha_flood_ward` shared with `benchmark_results.csv` (`crowd_hall` default `k=4` is not in `{1,2,5,10,20,40}`).
- `90`: default-`N` (`N=200` KV/Odisha, `N=300` Crowd Hall) runs in `sweep_crowd_N.csv` (`15 seeds x 3 scenarios x 2 modes`).
- `45`: `sweep_lambda_mu.csv` overlaps with `S1[0..14]` at `(22, 1.5)` (15 default `dynamic` runs), `(0, 1.5)` (15 `crowd_only` runs in `ablation_5mode.csv`), and `(22, 0)` (15 `hazard_only` runs in `ablation_5mode.csv`).

## 2. Cross-Dataset & Seed-Set Verification
- **Seed disjointness**: `S1` (100 distinct seeds) and `S2` (100 distinct seeds) have empty intersection (`S1 ∩ S2 = ∅`), and all sweep subsets match `S1[0..19]` / `S1[0..14]` exactly.
- **Cross-dataset match**: All 600 shared `(scenario_id, seed, mode)` pairs between `benchmark_results.csv` and `ablation_5mode.csv` match identically on `evacuated_count`, `trapped_count`, `t95_ticks`, `t100_ticks`, `reached_95`, `reached_100`, `peak_bottleneck_density_agents_m2`, and `congested_agent_ticks_per_agent`, with `max_safe_evac_rate_pct_rounding_diff = 0.0033` pp (2-decimal vs. 4-decimal formatting).

## 3. Evidence Tiers & Validation Scope
This repository explicitly separates three distinct levels of evidence:

1. **Internal synthetic verification** (included and CI-verified):
   - `data/val_flood_ca_200ticks.csv` (22 rows): closed-boundary hydrostatic Flood CA check (`flat_basin`, `solid_barrier`, zero rain, zero exits; max relative mass error `4.2344e-6%`, wall seepage `0.000000 m`).
   - `data/val_cv_synthetic.csv` (8 rows): synthetic `360x240 -> 60x40` floorplan renders across shadow drops `0-175` and stroke widths `1-4 px`. Precision/recall/F1/IoU are mathematically consistent. Note that `bfs_reachable_pct = 0.0` across all 8 rows because the synthetic fixture renders solid ink borders on all 4 outer edges with no open doorway gap.
2. **Published reference comparisons** (reported in the accompanying manuscript, not empirically re-collected in this repository):
   - Literature reference comparisons such as Weidmann speed-density and doorway-flow curves (where the uncalibrated crowd CA exhibits notable deviations documented as a primary limitation in the paper) and software V&V standards (ISO 20414:2020, NIST Technical Note 1822).
3. **Independent external validation** (not included in this release):
   - No empirical human evacuation drill trajectories, NIST FDS+Evac runs, 2D shallow-water hydrodynamic solver benchmarks, or photographed physical paper floorplans are included here.

## 4. Statistical Methodology & Corrections (`analysis/survival_analysis.py`)
- **Strict JSON**: Zero-variance `PeakRho` paired t-test (`kv_school_campus`, all differences `0.0`) is emitted as JSON `null` with an explanatory `t_test_p_rho_note` (`allow_nan=False`).
- **Paired event-order chi-square**: Accurately named `paired_event_order_chi2()` (not Mantel-Haenszel), recording `dyn_first`, `stat_first`, `ties`, `df=1`, `continuity_corrected=True`, formula, and assumptions.
- **Kaplan-Meier median 95% CI upgrade**: `kaplan_meier_median_greenwood()` now uses the **complementary log-log (cloglog) transformed Greenwood band** with the right-continuous step-function inversion convention (`median = min{t : S(t) <= 0.5}`, `ci_low = min{t : L(t) <= 0.5}`, `ci_high = min{t : U(t) <= 0.5}`, matching the `survival::survfit(conf.type='log-log')` formula; R itself was not installed in the audit container, so verification uses exact analytical unit tests). Fixing the previous `above_candidates[-1]` inversion shifted the four estimable dynamic upper bounds by `+1` tick:
  - `kv_school_campus` dynamic `T95`: `78.0 [76, 82]` (was `[76, 81]`)
  - `odisha_flood_ward` dynamic `T95`: `94.0 [93, 95]` (was `[93, 94]`)
  - `crowd_hall` dynamic `T95`: `83.0 [83, 84]` (was `[83, 83]`)
  - `crowd_hall` dynamic `T100`: `95.0 [94, 96]` (was `[94, 95]`)
- **Restricted/capped `T95` test scope**: Exact sign tests, Wilcoxon signed-rank tests, and `paired_event_order_chi2()` applied to capped `T95` (`tau = 280` ticks) explicitly evaluate the **paired restricted/capped endpoint**, not independent censoring-aware survival tests.

## 5. Performance-Claim Audit (`"Sub-Millisecond"`)
Measured from the committed `app/benchmark_results.csv` (headless Node.js execution on the reference laptop, excluding Canvas rendering and Web Worker IPC):

| Mode (`n=300`) | Stage 1 Mean (ms) | Stage 2 Mean (ms) | Stage 3 Mean (ms) | Sum Mean (ms) | Sum Median (ms) | Sum p95 (ms) | Sum Max (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `static` | 0.2108 | 0.1369 | 0.0000 | 0.3477 | 0.3389 | 0.5023 | 0.6959 |
| `dynamic` | 0.1718 | 0.1622 | 0.0643 | 0.3982 | 0.3786 | 0.5375 | 0.7732 |

Dynamic per-scenario sum means: `kv_school_campus = 0.4358 ms`, `odisha_flood_ward = 0.3430 ms`, `crowd_hall = 0.4158 ms`. Because wall-clock timing is hardware-dependent (and excludes browser rendering/IPC), the unqualified `"Sub-Millisecond"` label was removed from the `CITATION.cff` and `.zenodo.json` titles and replaced with this scoped description.

## 6. Software, Statistical & Checksum Verification
- **TypeScript tests**: `27/27` Vitest unit and regression tests (`16` in `app/tests/engine.test.ts` + `11` in `app/tests/repair_regressions.test.ts`).
- **Production build**: `tsc --noEmit && vite build` succeeds cleanly.
- **Synthetic CV/Flood regeneration**: Verified byte-for-byte deterministic (LF-normalized) in CI (`build-and-test`).
- **Full clean-clone reproduction**: Verified via GitHub Actions `full-reproduction.yml` (run [`52529854504`](https://github.com/ByteBySway/basics-evacuation-simulator/actions/runs/52529854504) on commit `8433e828a6641cb7a6e66f3ff8b45143700d8d04`, Ubuntu x86_64, Node `v22.24.0`, Python `3.13.18`): **all 4,200 simulation rows + 30 synthetic verification rows** regenerated with `all_deterministic_fields_matched: true` (machine-readable record saved at `supplementary/full_reproduction_audit_8433e82.json`). Host-dependent `mean_stage*_ms` timings varied as expected (e.g., `benchmark_results.csv` overall mean `0.086 + 0.096 + 0.028 = 0.210 ms/tick` on the runner vs. `0.191 + 0.150 + 0.032 = 0.373 ms/tick` baseline).
- **Python tests**: `18/18` unit, validator, synthetic-check, manifest-integrity, and table-to-JSON consistency tests (`analysis/test_statistics.py`).
- **Checksums**: `16/16` tracked artifacts strictly verified via `python analysis/verify_checksums.py --verify` (complete manifest coverage, zero duplicates, zero unexpected paths, LF-normalized text hashing; never auto-regenerated in CI).

## 7. Remaining Manual Release Actions
1. **Zenodo archival DOI**: Connect the repository to Zenodo and archive the chosen release tag (e.g., `v1.2.0` at merged `main`) to mint a permanent DOI, then add it to `CITATION.cff`, `.zenodo.json`, `README.md`, and the manuscript.
2. **Dataset licensing confirmation**: Confirm with all authors whether MIT (currently declared in `.zenodo.json`) or a dedicated data license (e.g., CC-BY-4.0) is intended for the research datasets.
3. **Author surname spelling check**: Confirm spelling consistency between repository metadata (`Suryansh Kabisatpathy`) and the manuscript (`Suryansh Kabisathpathy`).
