import fs from 'node:fs';
import path from 'node:path';
import { BUNDLED_SCENARIOS } from '../src/scenarios/index.ts';
import { createGridStateFromScenario } from '../src/scenarios/schema.ts';
import { SeededRNG } from '../src/engine/prng.ts';
import { SimulationInstance, generateAgentSpawns } from '../src/engine/simulation.ts';
import {
  CellType,
  GRID_HEIGHT,
  GRID_WIDTH,
  HazardPoint,
  RoutingMode,
  ScenarioDefinition,
  SimulationParams,
} from '../src/engine/types.ts';

const S1_BASE = 202627;
const S2_BASE = 900001;
const SEED_STRIDE = 7919;

const DATA_DIR = path.resolve(process.cwd(), '../data');
fs.mkdirSync(DATA_DIR, { recursive: true });

function pickTrialIgnitions(scenario: ScenarioDefinition, rng: SeededRNG): HazardPoint[] {
  const zones = scenario.ignitionZones;
  if (zones && zones.length > 0) {
    const picked = zones[rng.nextInt(0, zones.length - 1)];
    const jitterX = Math.max(1, Math.min(GRID_WIDTH - 2, picked.x + rng.nextInt(-1, 1)));
    const jitterY = Math.max(1, Math.min(GRID_HEIGHT - 2, picked.y + rng.nextInt(-1, 1)));
    return [{ x: jitterX, y: jitterY, intensity: rng.nextRange(0.85, 1.0) }];
  }
  return scenario.initialHazards.map((h) => ({
    x: Math.max(1, Math.min(GRID_WIDTH - 2, h.x + rng.nextInt(-2, 2))),
    y: Math.max(1, Math.min(GRID_HEIGHT - 2, h.y + rng.nextInt(-2, 2))),
    intensity: Math.max(0.7, Math.min(1.0, h.intensity)),
  }));
}

function buildTrialSetup(
  scenario: ScenarioDefinition,
  baseGrid: ReturnType<typeof createGridStateFromScenario>,
  agentCount: number,
  seed: number
) {
  const trialRng = new SeededRNG(seed ^ 0x517cc1b7);
  const ignitions = pickTrialIgnitions(scenario, trialRng);

  const trialGrid = createGridStateFromScenario(scenario);
  for (const ig of ignitions) {
    for (let dy = -2; dy <= 2; dy++) {
      for (let dx = -2; dx <= 2; dx++) {
        const nx = ig.x + dx;
        const ny = ig.y + dy;
        if (nx >= 0 && nx < GRID_WIDTH && ny >= 0 && ny < GRID_HEIGHT) {
          const idx = ny * GRID_WIDTH + nx;
          if (trialGrid.cellType[idx] !== CellType.WALL) {
            trialGrid.hazard[idx] = Math.max(trialGrid.hazard[idx], ig.intensity);
          }
        }
      }
    }
  }
  const spawns = generateAgentSpawns(
    trialGrid.hazard.some((h) => h >= 0.3) ? trialGrid : baseGrid,
    agentCount,
    seed
  );
  return { ignitions, spawns };
}

interface RunRow {
  scenario_id: string;
  trial: number;
  seed: number;
  mode: string;
  agents_total: number;
  evacuated_count: number;
  trapped_count: number;
  safe_evac_rate_pct: string;
  t95_ticks: number;
  t95_seconds: string;
  t100_ticks: number;
  t100_seconds: string;
  reached_95: string;
  reached_100: string;
  peak_bottleneck_density_agents_m2: string;
  congested_agent_ticks_per_agent: string;
  mean_stage1_ms: string;
  mean_stage2_ms: string;
  mean_stage3_ms: string;
  reroute_interval?: number;
  alpha?: number;
  beta?: number;
  lambda?: number;
  mu?: number;
  h_crit?: number;
  exit_group_counts?: string;
}

function runTrial(
  scenario: ScenarioDefinition,
  routingMode: RoutingMode,
  modeLabel: string,
  trialIndex: number,
  seed: number,
  params: SimulationParams,
  spawns: { x: number; y: number; speed: number; reactionDelay: number }[],
  ignitions: HazardPoint[],
  maxTicks = 280,
  includeExtra = false
): RunRow {
  const sim = new SimulationInstance(scenario, routingMode, seed, params, spawns, ignitions);
  let s1Total = 0;
  let s2Total = 0;
  let s3Total = 0;
  let ticksRun = 0;

  while (ticksRun < maxTicks && !sim.isComplete) {
    const tel = sim.step();
    s1Total += tel.stage1Ms;
    s2Total += tel.stage2Ms;
    s3Total += tel.stage3Ms;
    ticksRun++;
  }

  const denom = Math.max(1, ticksRun);
  const totalAgents = sim.agents.length;
  const safeRate = totalAgents > 0 ? (sim.evacuatedCount / totalAgents) * 100 : 100;
  const tickSec = scenario.tickSeconds ?? 0.5;
  const t95Ticks = sim.t95Tick ?? maxTicks;
  const t100Ticks = sim.t100Tick ?? maxTicks;

  const row: RunRow = {
    scenario_id: scenario.id,
    trial: trialIndex + 1,
    seed,
    mode: modeLabel,
    agents_total: totalAgents,
    evacuated_count: sim.evacuatedCount,
    trapped_count: sim.trappedCount,
    safe_evac_rate_pct: safeRate.toFixed(4),
    t95_ticks: t95Ticks,
    t95_seconds: (t95Ticks * tickSec).toFixed(1),
    t100_ticks: t100Ticks,
    t100_seconds: (t100Ticks * tickSec).toFixed(1),
    reached_95: sim.t95Tick !== null ? 'true' : 'false',
    reached_100: sim.t100Tick !== null ? 'true' : 'false',
    peak_bottleneck_density_agents_m2: sim.peakBottleneckDensity.toFixed(4),
    congested_agent_ticks_per_agent: sim.lastTelemetry.congestedAgentTicksPerAgent.toFixed(4),
    mean_stage1_ms: (s1Total / denom).toFixed(4),
    mean_stage2_ms: (s2Total / denom).toFixed(4),
    mean_stage3_ms: (s3Total / denom).toFixed(4),
  };

  if (includeExtra) {
    const groupCounts: Record<string, number> = {};
    for (const ag of sim.agents) {
      if (ag.status === 'evacuated') {
        const idx = ag.y * GRID_WIDTH + ag.x;
        const gid = sim.grid.exitGroupId[idx];
        const key = gid >= 0 ? `g${gid}` : 'other';
        groupCounts[key] = (groupCounts[key] ?? 0) + 1;
      }
    }
    row.reroute_interval = params.rerouteInterval;
    row.alpha = params.alpha;
    row.beta = params.beta;
    row.lambda = params.lambda;
    row.mu = params.mu;
    row.h_crit = params.hCrit;
    row.exit_group_counts = JSON.stringify(groupCounts);
  }
  return row;
}

function writeCsv(filePath: string, rows: RunRow[], extraCols: (keyof RunRow)[] = []) {
  const baseCols: (keyof RunRow)[] = [
    'scenario_id',
    'trial',
    'seed',
    'mode',
    'agents_total',
    'evacuated_count',
    'trapped_count',
    'safe_evac_rate_pct',
    't95_ticks',
    't95_seconds',
    't100_ticks',
    't100_seconds',
    'reached_95',
    'reached_100',
    'peak_bottleneck_density_agents_m2',
    'congested_agent_ticks_per_agent',
    'mean_stage1_ms',
    'mean_stage2_ms',
    'mean_stage3_ms',
  ];
  const cols = [...baseCols, ...extraCols];
  const lines = [cols.join(',')];
  for (const r of rows) {
    lines.push(
      cols
        .map((c) => {
          const val = r[c] ?? '';
          const s = String(val);
          return s.includes(',') || s.includes('"') ? `"${s.replace(/"/g, '""')}"` : s;
        })
        .join(',')
    );
  }
  fs.writeFileSync(filePath, lines.join('\n') + '\n', 'utf8');
  console.log(`Wrote ${rows.length} rows -> ${filePath}`);
}

// 1. ablation_5mode.csv (1,500 rows: 3 layouts x 100 seeds x 5 modes)
console.log('1/5 Running 5-mode ablation (1,500 runs)...');
{
  const rows: RunRow[] = [];
  for (const sc of BUNDLED_SCENARIOS) {
    const baseGrid = createGridStateFromScenario(sc);
    const p = sc.defaultParams;
    for (let i = 0; i < 100; i++) {
      const seed = (S1_BASE + i * SEED_STRIDE) >>> 0;
      const { ignitions, spawns } = buildTrialSetup(sc, baseGrid, p.agentCount, seed);
      rows.push(runTrial(sc, 'static', 'static_no_pef', i, seed, { ...p, alpha: 0, beta: 0, lambda: 0, mu: 0 }, spawns, ignitions, 280, true));
      rows.push(runTrial(sc, 'static', 'static_pef', i, seed, { ...p, lambda: 0, mu: 0 }, spawns, ignitions, 280, true));
      rows.push(runTrial(sc, 'dynamic', 'hazard_only', i, seed, { ...p, mu: 0 }, spawns, ignitions, 280, true));
      rows.push(runTrial(sc, 'dynamic', 'crowd_only', i, seed, { ...p, lambda: 0 }, spawns, ignitions, 280, true));
      rows.push(runTrial(sc, 'dynamic', 'dynamic', i, seed, p, spawns, ignitions, 280, true));
    }
  }
  writeCsv(path.join(DATA_DIR, 'ablation_5mode.csv'), rows, ['exit_group_counts']);
}

// 2. sweep_reroute_k.csv (360 rows: 3 layouts x 20 seeds x 6 k values)
console.log('2/5 Running reroute interval sweep (360 runs)...');
{
  const rows: RunRow[] = [];
  const kValues = [1, 2, 5, 10, 20, 40];
  for (const sc of BUNDLED_SCENARIOS) {
    const baseGrid = createGridStateFromScenario(sc);
    const p = sc.defaultParams;
    for (let i = 0; i < 20; i++) {
      const seed = (S1_BASE + i * SEED_STRIDE) >>> 0;
      const { ignitions, spawns } = buildTrialSetup(sc, baseGrid, p.agentCount, seed);
      for (const k of kValues) {
        rows.push(runTrial(sc, 'dynamic', 'dynamic', i, seed, { ...p, rerouteInterval: k }, spawns, ignitions, 280, true));
      }
    }
  }
  writeCsv(path.join(DATA_DIR, 'sweep_reroute_k.csv'), rows, ['reroute_interval']);
}

// 3. sweep_crowd_N.csv (540 rows: 3 layouts x 15 seeds x 2 modes x 6 N values)
console.log('3/5 Running crowd scalability sweep (540 runs)...');
{
  const rows: RunRow[] = [];
  const nValues = [50, 100, 150, 200, 300, 400];
  for (const sc of BUNDLED_SCENARIOS) {
    const baseGrid = createGridStateFromScenario(sc);
    const p = sc.defaultParams;
    for (const N of nValues) {
      for (let i = 0; i < 15; i++) {
        const seed = (S1_BASE + i * SEED_STRIDE) >>> 0;
        const { ignitions, spawns } = buildTrialSetup(sc, baseGrid, N, seed);
        rows.push(runTrial(sc, 'static', 'static', i, seed, { ...p, agentCount: N, lambda: 0, mu: 0 }, spawns, ignitions, 280, false));
        rows.push(runTrial(sc, 'dynamic', 'dynamic', i, seed, { ...p, agentCount: N }, spawns, ignitions, 280, false));
      }
    }
  }
  writeCsv(path.join(DATA_DIR, 'sweep_crowd_N.csv'), rows);
}

// 4. sweep_lambda_mu.csv (300 rows: KV School only x 15 seeds x 5 lambda x 4 mu)
console.log('4/5 Running (lambda, mu) sensitivity grid (300 runs)...');
{
  const rows: RunRow[] = [];
  const kv = BUNDLED_SCENARIOS.find((s) => s.id === 'kv_school_campus')!;
  const baseGrid = createGridStateFromScenario(kv);
  const p = kv.defaultParams;
  const lambdas = [0, 5, 11, 22, 40];
  const mus = [0, 0.5, 1.5, 3.0];
  for (let i = 0; i < 15; i++) {
    const seed = (S1_BASE + i * SEED_STRIDE) >>> 0;
    const { ignitions, spawns } = buildTrialSetup(kv, baseGrid, p.agentCount, seed);
    for (const lam of lambdas) {
      for (const mu of mus) {
        rows.push(runTrial(kv, 'dynamic', 'dynamic', i, seed, { ...p, lambda: lam, mu }, spawns, ignitions, 280, true));
      }
    }
  }
  writeCsv(path.join(DATA_DIR, 'sweep_lambda_mu.csv'), rows, ['lambda', 'mu']);
}

// 5. val_holdout_seeds.csv (900 rows: 3 layouts x 100 S2 seeds x 3 arms)
console.log('5/5 Running held-out seed robustness (900 runs)...');
{
  const rows: RunRow[] = [];
  for (const sc of BUNDLED_SCENARIOS) {
    const baseGrid = createGridStateFromScenario(sc);
    const p = sc.defaultParams;
    for (let i = 0; i < 100; i++) {
      const seed = (S2_BASE + i * SEED_STRIDE) >>> 0;
      const { ignitions, spawns } = buildTrialSetup(sc, baseGrid, p.agentCount, seed);
      rows.push(runTrial(sc, 'static', 'static_pef', i, seed, { ...p, lambda: 0, mu: 0 }, spawns, ignitions, 280, true));
      rows.push(runTrial(sc, 'dynamic', 'dynamic_tuned', i, seed, p, spawns, ignitions, 280, true));
      rows.push(
        runTrial(
          sc,
          'dynamic',
          'dynamic_universal',
          i,
          seed,
          { ...p, alpha: 7.5, beta: 0.55, lambda: 18.0, mu: 1.2, hCrit: 0.70, rerouteInterval: 5 },
          spawns,
          ignitions,
          280,
          true
        )
      );
    }
  }
  writeCsv(path.join(DATA_DIR, 'val_holdout_seeds.csv'), rows, ['alpha', 'beta', 'lambda', 'mu', 'h_crit', 'reroute_interval']);
}

console.log('All supplementary simulation datasets generated successfully.');
