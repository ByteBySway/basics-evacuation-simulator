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
