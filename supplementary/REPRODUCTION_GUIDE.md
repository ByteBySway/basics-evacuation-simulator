# BASICs Reproducibility Guide

This guide documents the software environment, random-seed definitions, dataset schemas, and step-by-step execution instructions to reproduce all simulation datasets, survival-analysis statistics (Tables IV and V), and figures (Figures 3–6) for the BASICs evacuation engine.

## 1. Software Dependencies

### Simulation Engine (Node.js / TypeScript)
- **Node.js**: v20+ (tested on Node.js with `npm` and `tsx 4.19.3`)
- **TypeScript**: `5.7.3`
- **Vitest**: `3.0.5` (`app/package-lock.json` pins all JS/TS dependencies)

### Statistical Analysis & Plotting (Python)
- **Python**: `3.11+` (tested on Python `3.13`)
- Exact pinned packages in [`analysis/requirements.txt`](../analysis/requirements.txt):
  - `numpy==2.5.2`
  - `pandas==3.1.2`
  - `scipy==1.18.1`
  - `matplotlib==3.11.1`

## 2. Random-Seed Definitions

All simulation stochasticity (agent spawn placement, walking speed multipliers `U[0.85, 1.15]`, reaction delays `{0..5}` ticks, Fisher–Yates update order, tie-breaking jitter `U[-0.01, +0.01]`, and Monte Carlo ignition zones) is driven deterministically by the 32-bit Mulberry32 PRNG (`app/src/engine/prng.ts`).

- **Primary seed set (`S1`)**: `seed_i = (202627 + 7919 * i) >>> 0` for `i = 0, ..., 99` (100 seeds; `S1[0..19]` for `k`-sweep, `S1[0..14]` for `N`-sweep and `(lambda, mu)` grid).
- **Held-out validation seed set (`S2`)**: `seed_i = (900001 + 7919 * i) >>> 0` for `i = 0, ..., 99` (`S1 ∩ S2 = ∅`, since `900001 - 202627 = 697374 ≡ 502 (mod 7919)`).
- **Bootstrap seed**: `42` (`B = 5,000` paired-seed resamples for `ΔRMST95` 95% CIs).

## 3. Experimental Datasets

All simulation outputs are capped at `maxTicks = 280` (`τ = 140.0 s` at `Δt = 0.5 s/tick`, `Δx = 0.5 m/cell`).

| File | Rows | Scenarios & Configurations | Seed Set |
|---|---:|---|---|
| `app/benchmark_results.csv` | 600 | 3 layouts × `static` (PEF only) & `dynamic` | `S1[0..99]` |
| `data/ablation_5mode.csv` | 1,500 | 3 layouts × 5 modes (`static_no_pef`, `static_pef`, `hazard_only`, `crowd_only`, `dynamic`) | `S1[0..99]` |
| `data/sweep_reroute_k.csv` | 360 | 3 layouts × `dynamic`, `k ∈ {1, 2, 5, 10, 20, 40}` | `S1[0..19]` |
| `data/sweep_crowd_N.csv` | 540 | 3 layouts × `static` & `dynamic`, `N ∈ {50, 100, 150, 200, 300, 400}` | `S1[0..14]` |
| `data/sweep_lambda_mu.csv` | 300 | KV School × `dynamic`, `λ ∈ {0, 5, 11, 22, 40}` × `μ ∈ {0, 0.5, 1.5, 3.0}` | `S1[0..14]` |
| `data/val_holdout_seeds.csv` | 900 | 3 layouts × `static_pef`, `dynamic_tuned`, `dynamic_universal` | `S2[0..99]` |

> **Accounting note**: The 4,200 executed CSV rows across the 6 files comprise **3,425 unique `(scenario, seed, mode, N, k, alpha, beta, lambda, mu, h_crit)` configurations** and **775 repeated cross-table executions** (600 `static`/`dynamic` baselines shared between `benchmark_results.csv` and `ablation_5mode.csv`, 40 `k=5` runs, 90 default-`N` runs, and 45 `(lambda, mu)` baseline runs). These are execution records, not 4,200 independent observations.

## 4. Execution Instructions

### Step 1: Verify Engine Unit Tests & Build
```bash
cd app
npm ci
npm test
npm run build
```
Expected: `16/16` Vitest unit tests pass and single-file production bundle builds cleanly (`dist/index.html`).

### Step 2: Regenerate Simulation Datasets (Optional — CSVs Already Included)
```bash
cd app
npm run benchmark
npx tsx scripts/run_supplementary_experiments.ts
```
Note: Deterministic counts, rates, and tick times (`evacuated_count`, `trapped_count`, `t95_ticks`, `t100_ticks`, `congested_agent_ticks_per_agent`) are bit-for-bit reproducible across platforms; wall-clock `mean_stage*_ms` columns depend on host CPU/runtime.

### Step 3: Validate Datasets, Run Statistical Analysis & Unit Tests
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
- `analysis/dataset_audit.json` (4,200 rows, 3,425 unique configurations, 775 repeated executions)
- Console printout of **Table IV** and **Table V**, plus `analysis/table_iv.csv` and `analysis/table_v.csv`
- `analysis/survival_stats.json` (strict JSON with `allow_nan=False`)
- `analysis/figures/fig3_primary_benchmark.png` through `fig6_scalability.png`
- `12/12` Python statistical and artifact tests passing and `16/16` SHA-256 checksums verified
