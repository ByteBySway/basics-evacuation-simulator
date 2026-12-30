# BASICs Reproducibility Guide

This guide documents the software environment, random-seed definitions, dataset schemas, automated CI workflows, and step-by-step execution instructions to reproduce all simulation datasets, survival-analysis statistics (Tables IV-V and `v1.3.0` fair/unseen tables), and figures (Figures 3-7) for the BASICs evacuation engine.

## 1. Software Dependencies

### Simulation Engine (Node.js / TypeScript)
- **Node.js**: v20+ (CI uses Node.js `22` with `npm` and `tsx 4.19.3`)
- **TypeScript**: `5.7.3` (`app/package-lock.json` pins all JS/TS dependencies)
- **Vitest**: `3.0.5`

### Statistical Analysis & Plotting (Python)
- **Python**: `3.11+` (CI uses Python `3.13`)
- Exact pinned packages in [`analysis/requirements.txt`](../analysis/requirements.txt):
  - `numpy==2.5.2`
  - `pandas==3.1.2`
  - `scipy==1.18.1`
  - `matplotlib==3.11.1`

## 2. Random-Seed Definitions

All simulation stochasticity (agent spawn placement, walking speed multipliers `U[0.85, 1.15]`, reaction delays `{0..5}` ticks, Fisher-Yates update order, tie-breaking jitter `U[-0.01, +0.01]`, and Monte Carlo ignition zones) is driven deterministically by the 32-bit Mulberry32 PRNG (`app/src/engine/prng.ts`).

- **Primary seed set (`S1`)**: `seed_i = (202627 + 7919 * i) >>> 0` for `i = 0, ..., 99` (100 seeds; `S1[0..19]` for `k`-sweep, `S1[0..14]` for `N`-sweep and `(lambda, mu)` grid).
- **Held-out validation seed set (`S2`)**: `seed_i = (900001 + 7919 * i) >>> 0` for `i = 0, ..., 99` (`S1 ∩ S2 = ∅`, since `900001 - 202627 = 697374 ≡ 502 (mod 7919)`).
- **Bootstrap seed**: `42` (`B = 5,000` paired-seed resamples for `ΔRMST95` 95% CIs).

## 3. Experimental & Synthetic Verification Datasets

All simulation outputs are capped at `maxTicks = 280` (`τ = 140.0 s` at `Δt = 0.5 s/tick`, `Δx = 0.5 m/cell`).

| File | Rows | Scenarios & Configurations | Seed Set |
|---|---:|---|---|
| `app/benchmark_results.csv` | 600 | 3 layouts x `static` (PEF only) & `dynamic` | `S1[0..99]` |
| `data/ablation_5mode.csv` | 1,500 | 3 layouts x 5 modes (`static_no_pef`, `static_pef`, `hazard_only`, `crowd_only`, `dynamic`) | `S1[0..99]` |
| `data/sweep_reroute_k.csv` | 360 | 3 layouts x `dynamic`, `k in {1, 2, 5, 10, 20, 40}` | `S1[0..19]` |
| `data/sweep_crowd_N.csv` | 540 | 3 layouts x `static` & `dynamic`, `N in {50, 100, 150, 200, 300, 400}` | `S1[0..14]` |
| `data/sweep_lambda_mu.csv` | 300 | KV School x `dynamic`, `lambda in {0, 5, 11, 22, 40}` x `mu in {0, 0.5, 1.5, 3.0}` | `S1[0..14]` |
| `data/val_holdout_seeds.csv` | 900 | 3 layouts x `static_pef`, `dynamic_tuned`, `dynamic_universal` | `S2[0..99]` |
| `data/val_flood_ca_200ticks.csv` | 22 | Synthetic hydrostatic check (`flat_basin`, `solid_barrier`) | deterministic |
| `data/val_cv_synthetic.csv` | 8 | Synthetic `360x240 -> 60x40` CV renders (closed border; shadow `0-175`, stroke `1-4 px`) | deterministic |
| `data/val_cv_open_doorway_synthetic.csv` | 4 | Synthetic `360x240 -> 60x40` open-doorway CV renders (positive BFS reachability) | deterministic |

> **Accounting note**: The 4,200 executed CSV rows across the 6 simulation files comprise **3,425 unique `(scenario, seed, mode, N, k, alpha, beta, lambda, mu, h_crit)` configurations** and **775 repeated cross-table executions**. These are execution records, not 4,200 independent observations.

## 4. Execution Instructions

### Step 1: Verify Engine Unit Tests, Build & Synthetic Checks
```bash
cd app
npm ci
npm test
npm run build
npx tsx scripts/run_synthetic_verification.ts
```
Expected: `29/29` Vitest unit and regression tests pass (`16` in `engine.test.ts`, `13` in `repair_regressions.test.ts`), single-file production bundle builds cleanly (`dist/index.html`), and regenerated `data/val_cv_synthetic.csv`, `data/val_cv_open_doorway_synthetic.csv`, and `data/val_flood_ca_200ticks.csv` match committed artifacts byte-for-byte (LF-normalized).

### Step 2: Regenerate All 4,200 Core Simulation Records + `v1.3.0` Fair/Unseen/Standards Extensions (Optional - CSVs Already Included)
```bash
cd app
npm run benchmark
npx tsx scripts/run_supplementary_experiments.ts
npx tsx scripts/run_v13_experiments.ts
npx tsx scripts/run_verification_standards.ts
cd ..
python validation/jupedsim_compare.py  # requires jupedsim==1.4.3
```
Alternatively, trigger the **Full Clean-Clone Reproduction** workflow manually in GitHub Actions (`.github/workflows/full-reproduction.yml`, `workflow_dispatch`). It runs `analysis/compare_reproduction.py` to compare all deterministic simulation fields separately from host-dependent `mean_stage1_ms`, `mean_stage2_ms`, and `mean_stage3_ms` columns, and uploads a machine-readable `full-reproduction-audit` JSON artifact.

### Step 3: Validate Datasets, Run Statistical Analysis, Tests & Strict Checksum Verification
```bash
python -m venv .venv
# Activate .venv, then:
pip install -r analysis/requirements.txt
python analysis/validate_datasets.py
python analysis/survival_analysis.py
python analysis/generate_figures.py
python -m unittest discover -s analysis -p "test_*.py" -v
python analysis/verify_checksums.py --verify
```
Expected outputs:
- `analysis/dataset_audit.json` (strict JSON; 4,200 rows, 3,425 unique configurations, 775 repeated executions, plus synthetic CV/Flood audit blocks)
- Console printout of **Table IV** and **Table V**, plus `analysis/table_iv.csv` and `analysis/table_v.csv`
- `analysis/survival_stats.json` (strict JSON with `allow_nan=False`, cloglog Greenwood KM 95% CIs, restricted/capped `T95` test scope metadata)
- `analysis/figures/fig3_primary_benchmark.png` through `fig6_scalability.png`
- `20/20` Python unit/regression tests passing and `19/19` SHA-256 checksums verified (including `supplementary/r_survival_crosscheck.json` and `supplementary/r_session_info.txt`; complete manifest coverage, no duplicates, no unexpected paths)
- Optional local R cross-check (executed automatically in CI on pinned `ubuntu-24.04` with `r-base-core=4.3.3-2build2` and `r-cran-survival=3.5-8-1`): `python analysis/compare_r_crosscheck.py --out-dir /tmp/basics_r_check --compare-against supplementary/r_survival_crosscheck.json` (asserts max pointwise diff `<= 1e-12` and baseline match)
