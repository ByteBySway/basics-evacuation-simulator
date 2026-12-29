# BASICs — Bi-Layer Automata & Shortest-Path Intelligent Crowd Simulator

[![CI](https://github.com/Suryansh7174/basics-evacuation-simulator/actions/workflows/ci.yml/badge.svg)](https://github.com/Suryansh7174/basics-evacuation-simulator/actions/workflows/ci.yml)
![TypeScript](https://img.shields.io/badge/TypeScript_5.7-161b22?style=flat-square&logo=typescript&logoColor=c9a66b)
![React](https://img.shields.io/badge/React_19-161b22?style=flat-square&logo=react&logoColor=c9a66b)
![Vite](https://img.shields.io/badge/Vite_6-161b22?style=flat-square&logo=vite&logoColor=c9a66b)
![Vitest](https://img.shields.io/badge/Tests_16_Passing-161b22?style=flat-square&logo=vitest&logoColor=c9a66b)

An offline-first evacuation modeling simulator and companion interactive guide built with **Vite, React, TypeScript, HTML5 Canvas, and Web Workers**.

## Live Deployments

- **Working Simulator Application:** [basics-app-deploy.vercel.app](https://basics-app-deploy.vercel.app/)
- **Project Guide & Interactive Docs:** [basics-escape.vercel.app](https://basics-escape.vercel.app/)

## Architecture & Engine

The simulation runs a coupled 4-stage pipeline in `app/`:

1. **Hazard Cellular Automaton (CA)** — models smoke/fire/hazard spread across grid cells.
2. **Potential Energy Field** — computes local repulsion and crowd density pressure for realistic stepping.
3. **Dynamic Reverse Dijkstra Routing** — continuously updates shortest safe exit paths around blocked corridors.
4. **Offline CV Floorplan Scanner** — `360×240` client-side floorplan image parser for custom layouts.

## Repository Structure

| Directory | Description |
| :--- | :--- |
| `app/` | Vite + React + TypeScript simulation engine, Web Worker pipeline, 16-test Vitest suite, and 100-trial Monte Carlo benchmark (`benchmark_results.csv`). |
| `docs-site/` | Static interactive documentation site deployed at `basics-escape.vercel.app`. |
| `video/` | HyperFrames 90-second product demo, editable GSAP/HTML scene compositions, narration script, and synchronized `.srt` subtitles. |

## Local Development

```bash
cd app
npm install
npm test
npm run build
npm run dev
```

To run the Monte Carlo benchmark script:

```bash
cd app
npm run benchmark
```

## Research Data and Reproducibility

BASICs provides its simulation engine, experimental datasets, and statistical analysis scripts to support independent verification and reproducibility.

### Experimental datasets

- `app/benchmark_results.csv` — 600 reference simulation runs.
- `data/ablation_5mode.csv` — five-mode component ablation.
- `data/sweep_reroute_k.csv` — reroute interval sensitivity.
- `data/sweep_crowd_N.csv` — occupant scalability experiments.
- `data/sweep_lambda_mu.csv` — routing parameter sensitivity.
- `data/val_holdout_seeds.csv` — held-out random-seed robustness evaluation.

### Statistical analysis

The `analysis/` directory contains the scripts used to reproduce survival analysis, paired statistical comparisons, tables, and figures:

- `analysis/survival_analysis.py` — computes RMST95, RMST100, Kaplan–Meier medians with Greenwood 95% CIs, paired bootstrap 95% CIs, exact McNemar tests, exact sign tests, Wilcoxon signed-rank tests, seed-stratified Mantel–Haenszel tests, TOST equivalence, Holm–Bonferroni corrections, and Tables IV & V (`analysis/table_iv.csv`, `analysis/table_v.csv`, `analysis/survival_stats.json`).
- `analysis/generate_figures.py` — reproduces Figures 3–6 in `analysis/figures/`.
- `analysis/requirements.txt` — pinned Python dependencies (`numpy`, `pandas`, `scipy`, `matplotlib`).

### Reproducibility

See [`supplementary/REPRODUCTION_GUIDE.md`](supplementary/REPRODUCTION_GUIDE.md) for installation, execution instructions, random-seed definitions, dataset descriptions, and expected outputs.

The reported 4,200 CSV executions comprise 3,425 unique seed-parameter configurations and 775 repeated cross-table executions. These are execution records, not 4,200 independent observations.

All benchmark evacuation layouts and computer-vision test cases are synthetic. Results demonstrate comparative algorithmic performance under the specified simulation assumptions.

