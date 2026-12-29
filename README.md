# BASICs - Bi-Layer Automata & Shortest-Path Intelligent Crowd Simulator

[![CI](https://github.com/Suryansh7174/basics-evacuation-simulator/actions/workflows/ci.yml/badge.svg)](https://github.com/Suryansh7174/basics-evacuation-simulator/actions/workflows/ci.yml)
![TypeScript](https://img.shields.io/badge/TypeScript_5.7-161b22?style=flat-square&logo=typescript&logoColor=c9a66b)
![React](https://img.shields.io/badge/React_19-161b22?style=flat-square&logo=react&logoColor=c9a66b)
![Vite](https://img.shields.io/badge/Vite_6-161b22?style=flat-square&logo=vite&logoColor=c9a66b)
![Vitest](https://img.shields.io/badge/Tests_16_Passing-161b22?style=flat-square&logo=vitest&logoColor=c9a66b)

An offline-first, zero-backend evacuation simulation engine, companion interactive guide, and reproducible benchmark suite built with **Vite, React, TypeScript, HTML5 Canvas, and Web Workers**.

## Live Deployments

- **Working Simulator Application:** [basics-app-deploy.vercel.app](https://basics-app-deploy.vercel.app/)
- **Project Guide & Interactive Docs:** [basics-escape.vercel.app](https://basics-escape.vercel.app/)

## Research Contribution

BASICs investigates whether coupling lightweight cellular automata (CA) hazard physics with periodically recomputed dynamic-weight reverse multi-source Dijkstra routing and an isotropic potential energy field (PEF) crowd CA improves comparative evacuation outcomes over static shortest-path wayfinding inside a single-file offline browser bundle.

## Four-Stage Architecture & Methodology

The simulation core (`app/src/engine/`) runs deterministically on a `60x40` lattice (`Delta x = 0.5 m`, `Delta t = 0.5 s/tick`, `maxTicks = 280` = `140 s`) using contiguous typed arrays (`Uint8Array`, `Int16Array`, `Int32Array`, `Float32Array`) and a 32-bit `Mulberry32` PRNG (`prng.ts`):

1. **Stage 1 - Hazard Cellular Automaton (`hazardCA.ts`)** - supports persistent directional indoor fire/smoke spread (wind + slope + fuel) and pairwise mass-conserving elevation-driven flood runoff (capped at `2.5 m`).
2. **Stage 3 - Periodically Recomputed Dynamic-Weight Reverse Multi-Source Dijkstra (`dynamicRouter.ts`)** - snapshot-based routing recomputed every `k` ticks (default `k = 4` or `5`) or immediately on live hazard/exit edits, using a preallocated typed-array binary min-heap (`w(v->u, t) = delta_vu + lambda * h_u(t) + mu * rho_u(t)`). Routes are recomputed from current snapshot states rather than predicting future hazard trajectories.
3. **Stage 2 - Composite PEF & Isotropic Mobility (`pefCrowd.ts`)** - combines exit potential with local hazard/crowd repulsion (`alpha`, `beta`), 3x3 fixed-kernel density smoothing (`A = 2.25 m^2`), and continuous `moveBudget` tracking for `sqrt(2)` diagonal-step isotropy.
4. **Stage 4 - Paired Monte Carlo & Offline CV Importer (`monteCarlo.ts`, `imageMapImporter.ts`)** - executes paired-seed trials in Web Workers and provides a `360x240 -> 60x40` Bradley-Roth integral-image + Sobel + HSV + BFS floorplan importer.

## Repository Structure

| Directory | Description |
| :--- | :--- |
| `app/` | Vite + React + TypeScript simulation engine, 16-test Vitest suite, benchmark & synthetic verification scripts, and `benchmark_results.csv` (600 runs). |
| `data/` | Supplementary Monte Carlo CSVs (`ablation_5mode.csv`, `sweep_reroute_k.csv`, `sweep_crowd_N.csv`, `sweep_lambda_mu.csv`, `val_holdout_seeds.csv`), synthetic verification CSVs (`val_flood_ca_200ticks.csv`, `val_cv_synthetic.csv`), and `CHECKSUMS.sha256`. |
| `analysis/` | Python statistical analysis (`survival_analysis.py`), figure generator (`generate_figures.py`), dataset validator (`validate_datasets.py`), statistical unit tests (`test_statistics.py`), pinned `requirements.txt`, `survival_stats.json`, Tables IV-V CSVs, and Figures 3-6. |
| `supplementary/` | `REPRODUCTION_GUIDE.md`, `DATA_DICTIONARY.md`, `ENVIRONMENT.md`, and `AUDIT_REPORT.md`. |
| `docs-site/` | Static interactive documentation site deployed at `basics-escape.vercel.app`. |
| `video/` | HyperFrames 90-second product demo, editable GSAP/HTML scene compositions, narration script, and synchronized `.srt` subtitles. |
| `.github/` | GitHub Actions CI workflow validating both the TypeScript build/tests and Python reproducibility pipeline. |

## Experimental Design & Research Data

BASICs provides its simulation engine, experimental datasets, and statistical analysis scripts to support independent verification and reproducibility.

### Experimental datasets

- `app/benchmark_results.csv` - 600 reference simulation runs (100 matched seed pairs `S1` x 2 routing modes x 3 synthetic scenarios).
- `data/ablation_5mode.csv` - 1,500 five-mode component ablation runs (3 scenarios x 100 `S1` seeds x 5 modes).
- `data/sweep_reroute_k.csv` - 360 reroute interval sensitivity runs (`k` in `{1, 2, 5, 10, 20, 40}`, 20 `S1` seeds/scenario).
- `data/sweep_crowd_N.csv` - 540 occupant scalability runs (`N` in `{50, 100, 150, 200, 300, 400}`, 15 `S1` seeds/scenario x 2 modes).
- `data/sweep_lambda_mu.csv` - 300 routing parameter sensitivity runs (KV School 5x4 `(lambda, mu)` grid, 15 `S1` seeds/cell).
- `data/val_holdout_seeds.csv` - 900 held-out random-seed robustness runs (3 scenarios x 100 disjoint `S2` seeds x 3 arms).
- `data/val_flood_ca_200ticks.csv` & `data/val_cv_synthetic.csv` - synthetic computational verification checks for Flood CA mass conservation and `360x240 -> 60x40` CV thresholding.

The reported 4,200 simulation CSV executions comprise **3,425 unique seed-parameter configurations** and **775 repeated cross-table executions** (600 shared between `benchmark_results.csv` and `ablation_5mode.csv`, 40 default `k=5` runs, 90 default-`N` runs, and 45 `(lambda, mu)` overlaps at `(22, 1.5)`, `(0, 1.5)`, and `(22, 0)`). These are execution records, not 4,200 independent observations.

### Statistical analysis

The `analysis/` directory contains the scripts used to validate datasets and reproduce survival analysis, paired statistical comparisons, tables, and figures:

- `analysis/validate_datasets.py` - validates schemas, row counts, seed-set disjointness (`S1` vs `S2`), cross-dataset consistency, and effective configuration accounting (`analysis/dataset_audit.json`).
- `analysis/survival_analysis.py` - computes RMST95, RMST100, Kaplan-Meier medians with Greenwood 95% CIs, paired bootstrap 95% CIs, exact McNemar tests, exact sign tests, Wilcoxon signed-rank tests, continuity-corrected paired event-order chi-square tests, TOST equivalence, Holm-Bonferroni corrections, and Tables IV & V (`analysis/table_iv.csv`, `analysis/table_v.csv`, strict JSON `analysis/survival_stats.json`).
- `analysis/generate_figures.py` - reproduces Figures 3-6 in `analysis/figures/`.
- `analysis/test_statistics.py` - unit and artifact regression tests (`12` tests).
- `analysis/requirements.txt` - pinned Python dependencies (`numpy`, `pandas`, `scipy`, `matplotlib`).

## Reproducibility & Software Testing

```bash
# 1. TypeScript engine tests, build, and optional dataset regeneration
cd app
npm ci
npm test
npm run build
# Optional: npm run benchmark && npx tsx scripts/run_supplementary_experiments.ts && npx tsx scripts/run_synthetic_verification.ts

# 2. Python dataset validation, statistical analysis, figures, and unit tests
cd ..
python -m venv .venv
# Activate .venv, then:
pip install -r analysis/requirements.txt
python analysis/validate_datasets.py
python analysis/survival_analysis.py
python analysis/generate_figures.py
python -m unittest discover -s analysis -p "test_*.py" -v
python analysis/verify_checksums.py --verify
```

See [`supplementary/REPRODUCTION_GUIDE.md`](supplementary/REPRODUCTION_GUIDE.md), [`supplementary/DATA_DICTIONARY.md`](supplementary/DATA_DICTIONARY.md), [`supplementary/ENVIRONMENT.md`](supplementary/ENVIRONMENT.md), and [`supplementary/AUDIT_REPORT.md`](supplementary/AUDIT_REPORT.md) for full details.

## Limitations & Validation Scope

All benchmark evacuation layouts, flood-conservation checks, and computer-vision test cases are **synthetic**. Results demonstrate comparative algorithmic routing performance under the specified simulation assumptions rather than calibrated life-safety egress guarantees or empirical physical validation.

## License & Citation

- **Software License:** MIT License (`LICENSE`, Copyright (c) 2026 Suryansh Kabisatpathy).
- **Research Data:** Generated synthetic datasets and figures in `data/` and `analysis/` are provided for academic verification and reproduction.
- **Citation:** See [`CITATION.cff`](CITATION.cff) and [`.zenodo.json`](.zenodo.json) for structured citation and archival metadata.
