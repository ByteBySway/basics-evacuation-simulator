import fs from 'node:fs';
import path from 'node:path';
import { BUNDLED_SCENARIOS, UNSEEN_TEST_SCENARIOS } from '../src/scenarios/index.ts';
import { createGridStateFromScenario } from '../src/scenarios/schema.ts';
import { SeededRNG } from '../src/engine/prng.ts';
import { SimulationInstance, generateAgentSpawns } from '../src/engine/simulation.ts';
import {
  CellType,
  DensityNormalization,
  GRID_HEIGHT,
  GRID_WIDTH,
  HazardPoint,
  RoutingMode,
  RoutingPolicy,
  ScenarioDefinition,
  SimulationParams,
} from '../src/engine/types.ts';

const S1_BASE = 202627;
const S2_BASE = 900001;
const SEED_STRIDE = 7919;

const DATA_DIR = path.resolve(process.cwd(), '../data');
fs.mkdirSync(DATA_DIR, { recursive: true });

const FROZEN_UNIVERSAL_PARAMS: Partial<SimulationParams> = {
  alpha: 7.5,
  beta: 0.55,
  lambda: 18.0,
  mu: 1.2,
  hCrit: 0.7,
  rerouteInterval: 5,
};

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

interface V13Row {
  scenario_id: string;
  trial: number;
  seed: number;
  policy: RoutingPolicy;
  density_kernel: DensityNormalization;
  agents_total: number;
  evacuated_count: number;
  trapped_count: number;
  unresolved_count: number;
  unresolved_pct: string;
  safe_evac_rate_pct: string;
  t95_ticks: number;
  t95_seconds: string;
  t100_ticks: number;
  t100_seconds: string;
  reached_95: string;
  reached_100: string;
  peak_bottleneck_density_agents_m2: string;
  congested_agent_ticks_per_agent: string;
  reroute_events: number;
  mean_stage1_ms: string;
  mean_stage2_ms: string;
  mean_stage3_ms: string;
}

function runPolicyTrial(
  scenario: ScenarioDefinition,
  policy: RoutingPolicy,
  densityKernel: DensityNormalization,
  trialIndex: number,
  seed: number,
  params: SimulationParams,
  spawns: { x: number; y: number; speed: number; reactionDelay: number }[],
  ignitions: HazardPoint[],
  maxTicks = 280
): V13Row {
  const mode: RoutingMode =
    policy === 'legacy_static' || policy === 'static_closure_aware' ? 'static' : 'dynamic';
  const effectiveParams: SimulationParams = {
    ...params,
    lambda: policy === 'dynamic' ? params.lambda : 0,
    mu: policy === 'dynamic' ? params.mu : 0,
    routingPolicy: policy,
    densityNormalization: densityKernel,
  };

  const sim = new SimulationInstance(scenario, mode, seed, effectiveParams, spawns, ignitions);
  let s1Total = 0;
  let s2Total = 0;
  let s3Total = 0;
  let rerouteEvents = 0;
  let ticksRun = 0;

  while (ticksRun < maxTicks && !sim.isComplete) {
    const tel = sim.step();
    s1Total += tel.stage1Ms;
    s2Total += tel.stage2Ms;
    s3Total += tel.stage3Ms;
    if (tel.reroutedThisTick) rerouteEvents++;
    ticksRun++;
  }

  const denom = Math.max(1, ticksRun);
  const totalAgents = sim.agents.length;
  const unresolvedCount = Math.max(0, totalAgents - sim.evacuatedCount - sim.trappedCount);
  const unresolvedPct = totalAgents > 0 ? (unresolvedCount / totalAgents) * 100 : 0;
  const safeRate = totalAgents > 0 ? (sim.evacuatedCount / totalAgents) * 100 : 100;
  const tickSec = scenario.tickSeconds ?? 0.5;
  const t95Ticks = sim.t95Tick ?? maxTicks;
  const t100Ticks = sim.t100Tick ?? maxTicks;

  return {
    scenario_id: scenario.id,
    trial: trialIndex + 1,
    seed,
    policy,
    density_kernel: densityKernel,
    agents_total: totalAgents,
    evacuated_count: sim.evacuatedCount,
    trapped_count: sim.trappedCount,
    unresolved_count: unresolvedCount,
    unresolved_pct: unresolvedPct.toFixed(4),
    safe_evac_rate_pct: safeRate.toFixed(4),
    t95_ticks: t95Ticks,
    t95_seconds: (t95Ticks * tickSec).toFixed(1),
    t100_ticks: t100Ticks,
    t100_seconds: (t100Ticks * tickSec).toFixed(1),
    reached_95: sim.t95Tick !== null ? 'true' : 'false',
    reached_100: sim.t100Tick !== null ? 'true' : 'false',
    peak_bottleneck_density_agents_m2: sim.peakBottleneckDensity.toFixed(4),
    congested_agent_ticks_per_agent: sim.lastTelemetry.congestedAgentTicksPerAgent.toFixed(4),
    reroute_events: rerouteEvents,
    mean_stage1_ms: (s1Total / denom).toFixed(4),
    mean_stage2_ms: (s2Total / denom).toFixed(4),
    mean_stage3_ms: (s3Total / denom).toFixed(4),
  };
}

function writeV13Csv(filename: string, rows: V13Row[]): void {
  const cols: (keyof V13Row)[] = [
    'scenario_id',
    'trial',
    'seed',
    'policy',
    'density_kernel',
    'agents_total',
    'evacuated_count',
    'trapped_count',
    'unresolved_count',
    'unresolved_pct',
    'safe_evac_rate_pct',
    't95_ticks',
    't95_seconds',
    't100_ticks',
    't100_seconds',
    'reached_95',
    'reached_100',
    'peak_bottleneck_density_agents_m2',
    'congested_agent_ticks_per_agent',
    'reroute_events',
    'mean_stage1_ms',
    'mean_stage2_ms',
    'mean_stage3_ms',
  ];
  const lines = [cols.join(',')];
  for (const r of rows) {
    lines.push(cols.map((c) => String(r[c])).join(','));
  }
  const outPath = path.join(DATA_DIR, filename);
  fs.writeFileSync(outPath, lines.join('\n') + '\n', 'utf8');
  console.log(`Wrote ${rows.length} rows -> ${outPath}`);
}

const ALL_POLICIES: RoutingPolicy[] = [
  'legacy_static',
  'static_closure_aware',
  'replan_on_closure',
  'periodic_zero_weight',
  'dynamic',
];

// 1. Fair Baselines on Tuning Scenarios (S1, M=100, walkable_only): 1,500 rows
console.log('1) Running fair 5-policy baseline comparison on BUNDLED_SCENARIOS (S1, M=100)...');
const fairRows: V13Row[] = [];
for (const sc of BUNDLED_SCENARIOS) {
  const baseGrid = createGridStateFromScenario(sc);
  for (let i = 0; i < 100; i++) {
    const seed = (S1_BASE + i * SEED_STRIDE) >>> 0;
    const { ignitions, spawns } = buildTrialSetup(sc, baseGrid, sc.defaultParams.agentCount, seed);
    for (const policy of ALL_POLICIES) {
      fairRows.push(
        runPolicyTrial(sc, policy, 'walkable_only', i, seed, sc.defaultParams, spawns, ignitions)
      );
    }
  }
}
writeV13Csv('v13_fair_baselines.csv', fairRows);

// 2. Pre-Registered Confirmatory Unseen Test Layouts (S2, M=100, frozen universal params): 1,500 rows
console.log('2) Running pre-registered confirmatory evaluation on UNSEEN_TEST_SCENARIOS (S2, M=100)...');
const unseenRows: V13Row[] = [];
for (const sc of UNSEEN_TEST_SCENARIOS) {
  const baseGrid = createGridStateFromScenario(sc);
  const frozenParams: SimulationParams = {
    ...sc.defaultParams,
    ...FROZEN_UNIVERSAL_PARAMS,
  };
  for (let i = 0; i < 100; i++) {
    const seed = (S2_BASE + i * SEED_STRIDE) >>> 0;
    const { ignitions, spawns } = buildTrialSetup(sc, baseGrid, frozenParams.agentCount, seed);
    for (const policy of ALL_POLICIES) {
      unseenRows.push(
        runPolicyTrial(sc, policy, 'walkable_only', i, seed, frozenParams, spawns, ignitions)
      );
    }
  }
}
writeV13Csv('v13_unseen_layouts.csv', unseenRows);

// 3. Density Kernel A/B Comparison (fixed_3x3 vs walkable_only, S1, M=100): 1,200 rows
console.log('3) Running density normalization A/B comparison (fixed_3x3 vs walkable_only, S1, M=100)...');
const densityRows: V13Row[] = [];
for (const sc of BUNDLED_SCENARIOS) {
  const baseGrid = createGridStateFromScenario(sc);
  for (let i = 0; i < 100; i++) {
    const seed = (S1_BASE + i * SEED_STRIDE) >>> 0;
    const { ignitions, spawns } = buildTrialSetup(sc, baseGrid, sc.defaultParams.agentCount, seed);
    for (const policy of ['static_closure_aware', 'dynamic'] as RoutingPolicy[]) {
      for (const kernel of ['fixed_3x3', 'walkable_only'] as DensityNormalization[]) {
        densityRows.push(
          runPolicyTrial(sc, policy, kernel, i, seed, sc.defaultParams, spawns, ignitions)
        );
      }
    }
  }
}
writeV13Csv('v13_density_ab.csv', densityRows);
