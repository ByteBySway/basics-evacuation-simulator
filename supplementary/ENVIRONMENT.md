# BASICs Execution Environment

## Software Versions (Verified)

- **Node.js**: `v22.24.0` (CI uses Node.js `22`)
- **TypeScript**: `5.7.3` (`app/package-lock.json`)
- **Vite**: `6.1.0` (`vite-plugin-singlefile` `2.3.4`)
- **Vitest**: `3.0.5`
- **tsx**: `4.19.3`
- **Python**: `3.13`
- **Pinned Python packages** (`analysis/requirements.txt`):
  - `numpy==2.5.2`
  - `pandas==3.1.2`
  - `scipy==1.18.1`
  - `matplotlib==3.11.1`

## Determinism vs. Host-Dependent Fields

- **Deterministic**: All simulation state transitions, agent counts, completion indicators (`reached_95`, `reached_100`), event/censoring times (`t95_ticks`, `t100_ticks`), `peak_bottleneck_density_agents_m2`, `congested_agent_ticks_per_agent`, and `exit_group_counts` are fully deterministic across platforms via the 32-bit Mulberry32 PRNG (`app/src/engine/prng.ts`).
- **Host-dependent**: `mean_stage1_ms`, `mean_stage2_ms`, and `mean_stage3_ms` measure wall-clock execution time (`performance.now()`) and vary with host CPU, OS, V8 JIT warm-up, and concurrent load.
- **CSV precision**: `app/benchmark_results.csv` formats `safe_evac_rate_pct` to 2 decimal places (`toFixed(2)`), whereas `data/*.csv` uses 4 decimal places (`toFixed(4)`), producing a maximum `0.0033 pp` rounding difference on the 300-agent `crowd_hall` scenario with zero integer occupant difference.
