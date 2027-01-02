import fs from 'node:fs';
import path from 'node:path';
import { BUNDLED_SCENARIOS, UNSEEN_TEST_SCENARIOS } from '../src/scenarios/index.ts';
import { createGridStateFromScenario, validateScenario } from '../src/scenarios/schema.ts';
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

const rawArgs = process.argv.slice(2);
let outDirArg: string | null = null;
let sliceArg = 'all';
for (let i = 0; i < rawArgs.length; i++) {
  if (rawArgs[i] === '--out-dir' && rawArgs[i + 1]) {
    outDirArg = rawArgs[i + 1];
    i++;
  } else if (rawArgs[i].startsWith('--out-dir=')) {
    outDirArg = rawArgs[i].slice('--out-dir='.length);
  } else if (!rawArgs[i].startsWith('--')) {
    sliceArg = rawArgs[i];
  }
}

const OUT_DIR = path.resolve(outDirArg ?? path.join(process.cwd(), '../data/v14'));
fs.mkdirSync(OUT_DIR, { recursive: true });

const FROZEN_UNIVERSAL_PARAMS: Partial<SimulationParams> = {
  alpha: 7.5,
  beta: 0.55,
  lambda: 18.0,
  mu: 1.2,
  hCrit: 0.7,
  rerouteInterval: 5,
};

const ALL_POLICIES: RoutingPolicy[] = [
  'legacy_static',
  'static_closure_aware',
  'replan_on_closure',
  'periodic_zero_weight',
  'dynamic',
];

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

function runPolicyTrial(
  scenario: ScenarioDefinition,
  policy: RoutingPolicy,
  densityKernel: DensityNormalization,
  exitCap: number,
  trialIndex: number,
  seed: number,
  params: SimulationParams,
  spawns: { x: number; y: number; speed: number; reactionDelay: number }[],
  ignitions: HazardPoint[],
  maxTicks = 280
) {
  const mode: RoutingMode =
    policy === 'legacy_static' || policy === 'static_closure_aware' ? 'static' : 'dynamic';
  const effectiveParams: SimulationParams = {
    ...params,
    lambda: policy === 'dynamic' ? params.lambda : 0,
    mu: policy === 'dynamic' ? params.mu : 0,
    routingPolicy: policy,
    densityNormalization: densityKernel,
    exitSpecificFlowPsPerM: exitCap,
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
    exit_cap_ps_m: exitCap,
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

function writeCsv(filename: string, rows: Record<string, string | number>[]): void {
  const cols = Object.keys(rows[0]);
  const lines = [cols.join(',')];
  for (const r of rows) lines.push(cols.map((c) => String(r[c])).join(','));
  const outPath = path.join(OUT_DIR, filename);
  fs.writeFileSync(outPath, lines.join('\n') + '\n', 'utf8');
  console.log(`Wrote ${rows.length} rows -> ${outPath}`);
}

const ONLY = sliceArg;

for (const cap of [0, 1.3]) {
  const tag = cap === 0 ? 'cap0' : 'cap13';
  if (ONLY === 'all' || ONLY === `fair_${tag}`) {
    console.log(`Running v1.4.0 fair baselines (${tag})...`);
    const fairRows: Record<string, string | number>[] = [];
    for (const sc of BUNDLED_SCENARIOS) {
      const baseGrid = createGridStateFromScenario(sc);
      for (let i = 0; i < 100; i++) {
        const seed = (S1_BASE + i * SEED_STRIDE) >>> 0;
        const { ignitions, spawns } = buildTrialSetup(sc, baseGrid, sc.defaultParams.agentCount, seed);
        for (const policy of ALL_POLICIES) {
          fairRows.push(runPolicyTrial(sc, policy, 'walkable_only', cap, i, seed, sc.defaultParams, spawns, ignitions));
        }
      }
    }
    writeCsv(`v14_fair_baselines_${tag}.csv`, fairRows);
  }

  if (ONLY === 'all' || ONLY === `unseen_${tag}`) {
    console.log(`Running v1.4.0 unseen layouts (${tag})...`);
    const unseenRows: Record<string, string | number>[] = [];
    for (const sc of UNSEEN_TEST_SCENARIOS) {
      const baseGrid = createGridStateFromScenario(sc);
      const frozenParams: SimulationParams = { ...sc.defaultParams, ...FROZEN_UNIVERSAL_PARAMS };
      for (let i = 0; i < 100; i++) {
        const seed = (S2_BASE + i * SEED_STRIDE) >>> 0;
        const { ignitions, spawns } = buildTrialSetup(sc, baseGrid, frozenParams.agentCount, seed);
        for (const policy of ALL_POLICIES) {
          unseenRows.push(runPolicyTrial(sc, policy, 'walkable_only', cap, i, seed, frozenParams, spawns, ignitions));
        }
      }
    }
    writeCsv(`v14_unseen_layouts_${tag}.csv`, unseenRows);
  }
}

if (ONLY !== 'all' && ONLY !== 'standards') {
  process.exit(0);
}

// Standards & Flow comparison (cap=0 vs cap=1.3)
function emptyMatrix(val = 0): number[][] {
  return Array.from({ length: GRID_HEIGHT }, () => Array.from({ length: GRID_WIDTH }, () => val));
}
function buildGridRows(fill = '#'): string[][] {
  return Array.from({ length: GRID_HEIGHT }, () => Array.from({ length: GRID_WIDTH }, () => fill));
}
function setRect(g: string[][], x0: number, y0: number, x1: number, y1: number, ch: string): void {
  for (let y = Math.max(0, y0); y <= Math.min(GRID_HEIGHT - 1, y1); y++) {
    for (let x = Math.max(0, x0); x <= Math.min(GRID_WIDTH - 1, x1); x++) {
      g[y][x] = ch;
    }
  }
}
function makeBlankScenario(
  id: string,
  layoutRows: string[],
  defaultAgents = 50,
  paramsOverrides: Partial<SimulationParams> = {},
  scheduledClosures?: { tick: number; x: number; y: number }[],
  maxTicks = 600
): ScenarioDefinition {
  return validateScenario({
    id,
    name: id,
    subtitle: 'Verification test fixture',
    hazardMode: 'fire',
    width: GRID_WIDTH,
    height: GRID_HEIGHT,
    cellSizeMeters: 0.5,
    tickSeconds: 0.5,
    defaultAgents,
    defaultParams: {
      agentCount: defaultAgents,
      alpha: 0,
      beta: 0.5,
      lambda: 0,
      mu: 1.0,
      hCrit: 0.72,
      rerouteInterval: 4,
      rainRate: 0,
      gamma: 0.08,
      windX: 0,
      windY: 0,
      fireSpreadRate: 0,
      ...paramsOverrides,
    },
    layout: layoutRows,
    elevation: emptyMatrix(0),
    drainageOrFuel: emptyMatrix(0),
    initialHazards: [],
    scheduledClosures,
    maxTicks,
  });
}

function mulberry32Local(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function runTest4WithWindow(
  layoutRows: string[],
  cap: number,
  seed: number,
  spawns: { x: number; y: number; speed: number; reactionDelay: number }[]
): { clearS: number; avgFlow: number; peak1s: number; maxSingleTick: number } {
  const sim = new SimulationInstance(
    makeBlankScenario('t4', layoutRows, 100),
    'dynamic',
    seed,
    { routingPolicy: 'dynamic', densityNormalization: 'walkable_only', exitSpecificFlowPsPerM: cap },
    spawns
  );
  const perTickEvac: number[] = [];
  let prev = 0;
  while (!sim.isStopped) {
    sim.step();
    perTickEvac.push(sim.evacuatedCount - prev);
    prev = sim.evacuatedCount;
  }
  const clearS = (sim.t100Tick ?? 600) * 0.5;
  const avgFlow = 100 / clearS;
  let peak1s = 0;
  for (let i = 0; i < perTickEvac.length; i++) {
    const w = perTickEvac[i] + (i + 1 < perTickEvac.length ? perTickEvac[i + 1] : 0);
    if (w > peak1s) peak1s = w;
  }
  return {
    clearS,
    avgFlow,
    peak1s,
    maxSingleTick: Math.max(...perTickEvac, 0),
  };
}

const stdOut: Record<string, unknown> = {};
for (const cap of [0, 1.3]) {
  const key = cap === 0 ? 'cap0' : 'cap13';
  // Test 4: 8m x 5m room (40.0 m^2), 1.0 m door (2 exit cells), 100 persons
  const g4 = buildGridRows('#');
  setRect(g4, 10, 10, 25, 19, '.');
  setRect(g4, 25, 14, 25, 15, 'E');
  const g4Rows = g4.map((r) => r.join(''));

  // Adapted packed 4.0 p/m^2 fixture (x=10..19, y=10..19 = 25 m^2, seed 9)
  const sp4: { x: number; y: number; speed: number; reactionDelay: number }[] = [];
  for (let y = 10; y <= 19; y++) for (let x = 10; x <= 19; x++) sp4.push({ x, y, speed: 1.0, reactionDelay: 0 });
  const t4Packed = runTest4WithWindow(g4Rows, cap, 9, sp4);
  const t4s = t4Packed.clearS;
  const f4 = t4Packed.avgFlow;

  // Full-room 2.5 p/m^2 fixture (100 agents randomly distributed over all 158 floor cells in 40.0 m^2, 10 seeds)
  const allFloor4: { x: number; y: number }[] = [];
  for (let y = 10; y <= 19; y++) {
    for (let x = 10; x <= 25; x++) {
      if (x === 25 && (y === 14 || y === 15)) continue;
      allFloor4.push({ x, y });
    }
  }
  const t4FullRuns: { seed: number; clear_s: number; avg_flow_ps: number; peak_1s_ps: number; max_single_tick: number }[] = [];
  for (let seed = 1; seed <= 10; seed++) {
    const rng = mulberry32Local(seed * 7919 + 42);
    const shuffled = allFloor4.slice();
    for (let i = shuffled.length - 1; i > 0; i--) {
      const j = Math.floor(rng() * (i + 1));
      [shuffled[i], shuffled[j]] = [shuffled[j], shuffled[i]];
    }
    const spFull = shuffled.slice(0, 100).map((c) => ({ x: c.x, y: c.y, speed: 1.0, reactionDelay: 0 }));
    const res = runTest4WithWindow(g4Rows, cap, seed, spFull);
    t4FullRuns.push({
      seed,
      clear_s: Number(res.clearS.toFixed(1)),
      avg_flow_ps: Number(res.avgFlow.toFixed(4)),
      peak_1s_ps: res.peak1s,
      max_single_tick: res.maxSingleTick,
    });
  }
  const t4FullMeanClear = t4FullRuns.reduce((a, r) => a + r.clear_s, 0) / t4FullRuns.length;
  const t4FullMeanFlow = t4FullRuns.reduce((a, r) => a + r.avg_flow_ps, 0) / t4FullRuns.length;
  const t4FullMaxFlow = Math.max(...t4FullRuns.map((r) => r.avg_flow_ps));
  const t4FullMinFlow = Math.min(...t4FullRuns.map((r) => r.avg_flow_ps));
  const t4FullSummary = {
    seeds: 10,
    room_area_m2: 40.0,
    floor_cells: allFloor4.length,
    exit_cells: 2,
    density_p_m2: 2.5,
    mean_clear_s: Number(t4FullMeanClear.toFixed(2)),
    min_clear_s: Math.min(...t4FullRuns.map((r) => r.clear_s)),
    max_clear_s: Math.max(...t4FullRuns.map((r) => r.clear_s)),
    mean_flow_ps: Number(t4FullMeanFlow.toFixed(3)),
    min_flow_ps: Number(t4FullMinFlow.toFixed(3)),
    max_flow_ps: Number(t4FullMaxFlow.toFixed(3)),
    peak_1s_window_max_ps: Math.max(...t4FullRuns.map((r) => r.peak_1s_ps)),
    max_single_tick_evac: Math.max(...t4FullRuns.map((r) => r.max_single_tick)),
    pass_whole_period_le_133: t4FullMeanFlow <= 1.33,
    runs: t4FullRuns,
  };

  // Test 9 over 10 seeds
  const ratios: number[] = [];
  for (let seed = 1; seed <= 10; seed++) {
    const runD = (close: boolean) => {
      const g9 = buildGridRows('#');
      setRect(g9, 5, 5, 44, 34, '.');
      setRect(g9, 44, 11, 44, 12, 'E');
      setRect(g9, 44, 27, 44, 28, 'E');
      setRect(g9, 20, 5, 21, 5, 'E');
      setRect(g9, 20, 34, 21, 34, 'E');
      const cl = close ? [{ tick: 0, x: 44, y: 11 }, { tick: 0, x: 44, y: 27 }] : [];
      const s = new SimulationInstance(
        makeBlankScenario('t9', g9.map((r) => r.join('')), 300, {}, cl, 800),
        'dynamic',
        seed,
        { routingPolicy: 'dynamic', densityNormalization: 'walkable_only', exitSpecificFlowPsPerM: cap }
      );
      while (!s.isStopped) s.step();
      return (s.t100Tick ?? 800) * 0.5;
    };
    ratios.push(runD(true) / runD(false));
  }

  // Zero-hazard Crowd Hall (10 seeds matching v13_basics_zero_hazard.csv!)
  const crowdZero = structuredClone(BUNDLED_SCENARIOS[2]);
  crowdZero.initialHazards = [];
  crowdZero.defaultParams.fireSpreadRate = 0;
  crowdZero.maxTicks = 280;
  const t95Arr: number[] = [];
  const t100Arr: number[] = [];
  for (let i = 0; i < 10; i++) {
    const seed = S1_BASE + i * SEED_STRIDE;
    const s = new SimulationInstance(crowdZero, 'dynamic', seed, {
      routingPolicy: 'dynamic',
      densityNormalization: 'walkable_only',
      exitSpecificFlowPsPerM: cap,
    });
    while (!s.isStopped) s.step();
    t95Arr.push((s.t95Tick ?? 280) * 0.5);
    t100Arr.push((s.t100Tick ?? 280) * 0.5);
  }

  // Seyfried bottleneck width sweep
  const bn: Record<string, unknown>[] = [];
  for (const cellsWide of [1, 2, 3, 4, 5]) {
    const widthM = cellsWide * 0.5;
    const gb = buildGridRows('#');
    setRect(gb, 10, 12, 33, 27, '.');
    const yStart = 20 - Math.floor(cellsWide / 2);
    setRect(gb, 34, yStart, 34, yStart + cellsWide - 1, 'E');
    const spb: { x: number; y: number; speed: number; reactionDelay: number }[] = [];
    for (let x = 10; x <= 32 && spb.length < 200; x++) {
      for (let y = 13; y <= 26 && spb.length < 200; y++) spb.push({ x, y, speed: 1.0, reactionDelay: 0 });
    }
    const sb = new SimulationInstance(
      makeBlankScenario(`bn_${cellsWide}`, gb.map((r) => r.join('')), 200, { beta: 0.55, mu: 0.8 }, undefined, 1000),
      'dynamic',
      50 + cellsWide,
      { routingPolicy: 'dynamic', densityNormalization: 'walkable_only', exitSpecificFlowPsPerM: cap },
      spb
    );
    while (!sb.isStopped) sb.step();
    const clearS = (sb.t100Tick ?? 1000) * 0.5;
    const flowPs = 200 / clearS;
    bn.push({
      width_m: widthM,
      clear_s: Number(clearS.toFixed(2)),
      flow_p_s: Number(flowPs.toFixed(3)),
      spec_flow_p_s_m: Number((flowPs / widthM).toFixed(3)),
      seyfried_19w: Number((1.9 * widthM).toFixed(3)),
      evacuated: sb.evacuatedCount,
    });
  }

  // Weidmann corridor FD (4.0 m open end; unfiltered speed & both local and macroscopic densities)
  const fd: Record<string, unknown>[] = [];
  const corrAreaM2 = 40 * 14 * 0.5 * 0.5; // x=8..47 (40 cols) x y=12..25 (14 rows) x 0.25 m^2/cell = 140.0 m^2
  for (const nAgents of [60, 100, 140, 180, 220, 260, 300, 360]) {
    const gf = buildGridRows('#');
    setRect(gf, 8, 12, 48, 25, '.');
    setRect(gf, 48, 15, 48, 22, 'E');
    const spf: { x: number; y: number; speed: number; reactionDelay: number }[] = [];
    for (let x = 8; x <= 40 && spf.length < nAgents; x++) {
      for (let y = 13; y <= 24 && spf.length < nAgents; y++) spf.push({ x, y, speed: 1.0, reactionDelay: 0 });
    }
    const sf = new SimulationInstance(
      makeBlankScenario(`fd_${nAgents}`, gf.map((r) => r.join('')), nAgents, { beta: 0.55, mu: 0.8 }),
      'dynamic',
      100 + nAgents,
      { routingPolicy: 'dynamic', densityNormalization: 'walkable_only', exitSpecificFlowPsPerM: cap },
      spf
    );
    // Primary denominator: surviving active-before-and-after agent-ticks (status === 'active' at both t-1 and t)
    // so speed, local 3x3 density, and corridor-box density describe the exact same in-corridor population.
    // Agents that step onto the exit (evacuating during tick t) are separately tracked for sensitivity.
    const sM = 0.5;
    const dtS = 0.5;
    let sumFwd = 0, sum2d = 0, cntAll = 0, negDx = 0, nonzeroDy = 0;
    let sum2dInclExit = 0, cntExitedStep = 0;
    let densitySum = 0, activeBoxSum = 0, measTicks = 0;
    for (let t = 1; t <= 40 && !sf.isStopped; t++) {
      const prevX = sf.agents.map((a) => (a.status === 'active' ? a.x : -1));
      const prevY = sf.agents.map((a) => (a.status === 'active' ? a.y : -1));
      sf.step();
      if (t >= 6 && t <= 24) {
        let activeInBox = 0;
        for (let i = 0; i < sf.agents.length; i++) {
          const a = sf.agents[i];
          if (a.status === 'active' && a.x >= 8 && a.x <= 47 && a.y >= 12 && a.y <= 25) activeInBox++;
          if (prevX[i] >= 0) {
            const dx = a.x - prevX[i];
            const dy = a.y - prevY[i];
            const step2d = (Math.hypot(dx, dy) * sM) / dtS;
            sum2dInclExit += step2d;
            if (a.status === 'active') {
              if (dx < 0) negDx++;
              if (dy !== 0) nonzeroDy++;
              sumFwd += (dx * sM) / dtS;
              sum2d += step2d;
              cntAll++;
              densitySum += sf.grid.localDensity[a.y * GRID_WIDTH + a.x];
            } else {
              cntExitedStep++;
            }
          }
        }
        activeBoxSum += activeInBox;
        measTicks++;
      }
    }
    const rhoLocal = cntAll > 0 ? densitySum / cntAll : 0;
    const activeInBoxMean = measTicks > 0 ? activeBoxSum / measTicks : 0;
    const rhoMacro = activeInBoxMean / corrAreaM2;
    const vFwd = cntAll > 0 ? sumFwd / cntAll : 0;
    const v2d = cntAll > 0 ? sum2d / cntAll : 0;
    const v2dInclExit = cntAll + cntExitedStep > 0 ? sum2dInclExit / (cntAll + cntExitedStep) : 0;
    const vWLocal = rhoLocal > 0.01 && rhoLocal < 5.4 ? 1.34 * (1 - Math.exp(-1.913 * (1 / rhoLocal - 1 / 5.4))) : 0;
    const vWMacro = rhoMacro > 0.01 && rhoMacro < 5.4 ? 1.34 * (1 - Math.exp(-1.913 * (1 / rhoMacro - 1 / 5.4))) : 0;
    fd.push({
      n: nAgents,
      rho: Number(rhoLocal.toFixed(4)),
      rho_macro: Number(rhoMacro.toFixed(4)),
      active_in_box_mean: Number(activeInBoxMean.toFixed(2)),
      v_obs: Number(v2d.toFixed(4)),
      v_obs_incl_exit: Number(v2dInclExit.toFixed(4)),
      v_fwd: Number(vFwd.toFixed(4)),
      v_weidmann: Number(vWLocal.toFixed(4)),
      v_weidmann_macro: Number(vWMacro.toFixed(4)),
      samples_total: cntAll,
      samples_exited_during_step: cntExitedStep,
      samples_neg_dx: negDx,
      samples_nonzero_dy: nonzeroDy,
    });
  }

  stdOut[key] = {
    exitSpecificFlowPsPerM: cap,
    test4_1m_door_flow_ps: Number(f4.toFixed(3)),
    test4_clear_s: Number(t4s.toFixed(1)),
    test4_pass_le_133: f4 <= 1.33,
    test4_packed_peak_1s_ps: t4Packed.peak1s,
    test4_packed_max_single_tick: t4Packed.maxSingleTick,
    test4_fullroom_2_5_pm2: t4FullSummary,
    test9_10seed_mean: Number((ratios.reduce((a, b) => a + b, 0) / ratios.length).toFixed(3)),
    test9_10seed_min: Number(Math.min(...ratios).toFixed(3)),
    test9_10seed_max: Number(Math.max(...ratios).toFixed(3)),
    test9_ratios: ratios.map((r) => Number(r.toFixed(3))),
    zero_hazard_crowd_hall_t95_mean: Number((t95Arr.reduce((a, b) => a + b, 0) / t95Arr.length).toFixed(2)),
    zero_hazard_crowd_hall_t95_values: t95Arr,
    zero_hazard_crowd_hall_t100_mean: Number((t100Arr.reduce((a, b) => a + b, 0) / t100Arr.length).toFixed(2)),
    bottleneck_sweep: bn,
    corridor_fd: fd,
  };
}

const stdPath = path.join(OUT_DIR, 'v14_standards_and_flow.json');
fs.writeFileSync(stdPath, JSON.stringify(stdOut, null, 2) + '\n', 'utf8');
console.log(`Wrote standards & flow -> ${stdPath}`);
