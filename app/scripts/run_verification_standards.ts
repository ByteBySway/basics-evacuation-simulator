import fs from 'node:fs';
import path from 'node:path';
import { GRID_HEIGHT, GRID_WIDTH, ScenarioDefinition, SimulationParams } from '../src/engine/types.ts';
import { BUNDLED_SCENARIOS } from '../src/scenarios/index.ts';
import { SimulationInstance } from '../src/engine/simulation.ts';
import { validateScenario } from '../src/scenarios/schema.ts';

const DATA_DIR = path.resolve(process.cwd(), '../data');
fs.mkdirSync(DATA_DIR, { recursive: true });

function emptyMatrix(val = 0): number[][] {
  return Array.from({ length: GRID_HEIGHT }, () => Array.from({ length: GRID_WIDTH }, () => val));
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

interface VerificationRow {
  distinct_test_id: string;
  test_id: string;
  standard_citation: string;
  adaptation_note: string;
  metric: string;
  measured_value: string;
  expected_criterion: string;
  passed: string;
}

const vRows: VerificationRow[] = [];

// 1) NIST Verif.2.1 / IMO Test 1 (adapted to 25 m corridor within 30 m domain) - cardinal + 45-deg diagonal
{
  const g = buildGridRows('#');
  // 2 m (4-cell) wide corridor from x=2..55 (26.5 m) at y=18..21, exit at x=55
  setRect(g, 2, 18, 54, 21, '.');
  setRect(g, 55, 18, 55, 21, 'E');
  const sc = makeBlankScenario('verif_corridor', g.map((r) => r.join('')), 50, { beta: 0, mu: 0 });
  const sim = new SimulationInstance(
    sc,
    'dynamic',
    1,
    { routingPolicy: 'dynamic', densityNormalization: 'walkable_only' },
    [{ x: 5, y: 19, speed: 1.0, reactionDelay: 0 }] // 50 cells = 25.0 m to x=55 exit
  );
  while (!sim.isStopped) sim.step();
  const arrivalS = (sim.agents[0].evacuatedAtTick ?? 999) * 0.5;
  const effSpeed = 25.0 / arrivalS;
  vRows.push({
    distinct_test_id: 'NIST_Verif_2_1_Cardinal',
    test_id: 'NIST_Verif_2_1_IMO_Test_1_Cardinal',
    standard_citation: 'NIST TN 1822 Sec. 3.1.2 (Verif.2.1) / IMO MSC.1/Circ.1533 Annex 3, Appendix 2, para. 3 (Test 1)',
    adaptation_note: 'Adapted IMO passenger-ship 40 m corridor to 25.0 m inside BASICs 30 m grid; single agent v=1.0 m/s, delay=0.',
    metric: 'arrival_time_s (and speed m/s)',
    measured_value: `${arrivalS.toFixed(1)}s (${effSpeed.toFixed(3)} m/s)`,
    expected_criterion: '25.0s +- 0.5s (~1.00 m/s)',
    passed: Math.abs(arrivalS - 25.0) <= 0.5 ? 'true' : 'false',
  });

  // 45-degree diagonal corridor isotropy check (start (5,5), exit (30,30): 25*sqrt(2) cells = 17.6777 m)
  const gd = buildGridRows('#');
  for (let i = 3; i <= 32; i++) {
    setRect(gd, i - 1, i - 1, i + 1, i + 1, '.');
  }
  gd[30][30] = 'E';
  const scD = makeBlankScenario('verif_diag', gd.map((r) => r.join('')), 50, { beta: 0, mu: 0 });
  const simD = new SimulationInstance(
    scD,
    'dynamic',
    1,
    { routingPolicy: 'dynamic', densityNormalization: 'walkable_only' },
    [{ x: 5, y: 5, speed: 1.0, reactionDelay: 0 }]
  );
  while (!simD.isStopped) simD.step();
  const diagDistM = 25 * Math.SQRT2 * 0.5; // 17.6777 m
  const diagArrivalS = (simD.agents[0].evacuatedAtTick ?? 999) * 0.5;
  const diagSpeed = diagDistM / diagArrivalS;
  vRows.push({
    distinct_test_id: 'NIST_Verif_2_1_Diagonal',
    test_id: 'NIST_Verif_2_1_Diagonal_Isotropy',
    standard_citation: 'NIST TN 1822 Sec. 3.1.2 (Verif.2.1, network rotation sensitivity)',
    adaptation_note: '45-deg staircase-free diagonal channel spanning 25*sqrt(2)*0.5 = 17.678 m at v=1.0 m/s.',
    metric: 'diagonal_speed_m_per_s',
    measured_value: `${diagSpeed.toFixed(3)} m/s (${diagArrivalS.toFixed(1)}s for 17.68m)`,
    expected_criterion: '0.95 to 1.05 m/s (zero 41.4% grid inflation)',
    passed: diagSpeed >= 0.95 && diagSpeed <= 1.05 ? 'true' : 'false',
  });
}

// 2) NIST Verif.2.3 / IMO Test 6: Rounding 90-degree left-hand corner (20 occupants in 2 m x 4 m bay)
{
  const g = buildGridRows('#');
  // Entry bay 2 m high (4 cells, y=24..27) x 4 m (8 cells, x=2..9) corridor to corner x=10..21, y=24..27, turn up x=18..21, y=4..27, E at y=4
  setRect(g, 2, 24, 21, 27, '.');
  setRect(g, 18, 4, 21, 27, '.');
  setRect(g, 18, 4, 21, 4, 'E');
  const spawns = [];
  for (let y = 24; y <= 27; y++) {
    for (let x = 2; x <= 6; x++) {
      spawns.push({ x, y, speed: 1.0, reactionDelay: 0 });
    }
  }
  const sc = makeBlankScenario('verif_corner', g.map((r) => r.join('')), 50);
  const sim = new SimulationInstance(sc, 'dynamic', 11, {
    routingPolicy: 'dynamic',
    densityNormalization: 'walkable_only',
  }, spawns);
  let boundaryViolation = false;
  while (!sim.isStopped) {
    sim.step();
    for (const a of sim.agents) {
      if (a.status === 'active' && sim.grid.cellType[a.y * GRID_WIDTH + a.x] === 1) {
        boundaryViolation = true;
      }
    }
  }
  vRows.push({
    distinct_test_id: 'NIST_Verif_2_3_Corner',
    test_id: 'NIST_Verif_2_3_IMO_Test_6_Corner',
    standard_citation: 'NIST TN 1822 Sec. 3.1.2 (Verif.2.3, Fig. 1) / IMO MSC.1/Circ.1533 Annex 3, Appendix 2, para. 8 (Test 6, Fig. 1)',
    adaptation_note: '20 persons in 2.5 m x 2.0 m bay navigating 90-deg corner at 1.0 m/s, delay=0.',
    metric: 'evacuated_count (boundary_violations)',
    measured_value: `${sim.evacuatedCount}/20 (violations=${boundaryViolation ? 1 : 0})`,
    expected_criterion: '20/20 evacuated with 0 wall violations',
    passed: sim.evacuatedCount === 20 && !boundaryViolation ? 'true' : 'false',
  });
}

// 3) NIST Verif.1.1 / IMO Test 5: Response duration verification (10 agents, 10-100 s)
{
  const g = buildGridRows('#');
  // 8 m x 5 m room (16 x 10 cells): x=10..25, y=10..19, 1 m (2-cell) central exit at x=25, y=14..15
  setRect(g, 10, 10, 25, 19, '.');
  setRect(g, 25, 14, 25, 15, 'E');
  const delaysTicks = [20, 40, 60, 80, 100, 120, 140, 160, 180, 200]; // 10 s .. 100 s
  const spawns = delaysTicks.map((d, i) => ({
    x: 12 + (i % 5),
    y: 12 + Math.floor(i / 5) * 3,
    speed: 1.0,
    reactionDelay: d,
  }));
  const sc = makeBlankScenario('verif_delay', g.map((r) => r.join('')), 50);
  const sim = new SimulationInstance(sc, 'dynamic', 5, {
    routingPolicy: 'dynamic',
    densityNormalization: 'walkable_only',
  }, spawns);
  let movedEarly = 0;
  for (let tick = 1; tick <= 240; tick++) {
    const before = sim.agents.map((a) => ({ x: a.x, y: a.y }));
    sim.step();
    for (let i = 0; i < sim.agents.length; i++) {
      if (tick <= delaysTicks[i]) {
        if (sim.agents[i].x !== before[i].x || sim.agents[i].y !== before[i].y) movedEarly++;
      }
    }
  }
  vRows.push({
    distinct_test_id: 'NIST_Verif_1_1_Response_Delay',
    test_id: 'NIST_Verif_1_1_IMO_Test_5_Response_Delay',
    standard_citation: 'NIST TN 1822 Sec. 3.1.1 (Verif.1.1) / IMO MSC.1/Circ.1533 Annex 3, Appendix 2, para. 7 (Test 5)',
    adaptation_note: '10 agents in 8 m x 5 m room with 1 m exit, prescribed delays 10-100 s.',
    metric: 'early_movements / total_evacuated',
    measured_value: `early=${movedEarly}, evacuated=${sim.evacuatedCount}/10`,
    expected_criterion: '0 movements before delay expiry & 10/10 evacuated',
    passed: movedEarly === 0 && sim.evacuatedCount === 10 ? 'true' : 'false',
  });
}

// 4) NIST Verif.4.1: Route availability (Exit 1 closes at t=1.0 s = tick 2 -> must use Exit 2)
{
  const g = buildGridRows('#');
  setRect(g, 10, 10, 30, 20, '.');
  setRect(g, 30, 14, 30, 15, 'E'); // Exit 1 (closest to x=25, y=14)
  setRect(g, 10, 14, 10, 15, 'E'); // Exit 2 (opposite end)
  const sc = makeBlankScenario(
    'verif_avail',
    g.map((r) => r.join('')),
    50,
    {},
    [{ tick: 2, x: 30, y: 14 }]
  );

  for (const policy of ['static_closure_aware', 'replan_on_closure', 'dynamic'] as const) {
    const mode = policy === 'static_closure_aware' ? 'static' : 'dynamic';
    const sim = new SimulationInstance(
      sc,
      mode,
      1,
      { routingPolicy: policy, densityNormalization: 'walkable_only' },
      [{ x: 25, y: 14, speed: 1.0, reactionDelay: 0 }]
    );
    while (!sim.isStopped) sim.step();
    const exit2Used = sim.agents[0].status === 'evacuated' && sim.agents[0].x <= 11 ? 1 : 0;
    vRows.push({
      distinct_test_id: 'NIST_Verif_4_1_Availability',
      test_id: `NIST_Verif_4_1_Availability_${policy}`,
      standard_citation: 'NIST TN 1822 Sec. 3.1.4 (Verif.4.1, Fig. 11)',
      adaptation_note: '1 occupant v=1 m/s; Exit 1 closes at tick 2 (1.0 s); policy determines reroute.',
      metric: 'redirected_to_Exit_2 (0=stalled_at_Exit_1, 1=Exit_2)',
      measured_value: `status=${sim.agents[0].status}, exit2_used=${exit2Used}`,
      expected_criterion:
        policy === 'static_closure_aware'
          ? 'Expected baseline failure (no mid-run replanning)'
          : 'Exit 1 usage = 0, evacuated via Exit 2',
      passed:
        policy === 'static_closure_aware'
          ? String(exit2Used === 0)
          : String(exit2Used === 1),
    });
  }
}

// 5) NIST Verif.5.2 / IMO Test 4: Exit flow rate <= 1.33 p/s on 1 m door (8 m x 5 m room, 100 persons)
{
  const g = buildGridRows('#');
  setRect(g, 10, 10, 25, 19, '.'); // 16 x 10 cells = 8 m x 5 m
  setRect(g, 25, 14, 25, 15, 'E'); // central 1 m (2-cell) exit
  const spawns = [];
  for (let y = 10; y <= 19; y++) {
    for (let x = 10; x <= 19; x++) {
      spawns.push({ x, y, speed: 1.0, reactionDelay: 0 });
    }
  }
  const sc = makeBlankScenario('verif_flow_cap', g.map((r) => r.join('')), 100);
  const sim = new SimulationInstance(
    sc,
    'dynamic',
    9,
    { routingPolicy: 'dynamic', densityNormalization: 'walkable_only' },
    spawns
  );
  while (!sim.isStopped) sim.step();
  const clearTimeS = (sim.t100Tick ?? 600) * 0.5;
  const meanFlowPs = 100 / clearTimeS;
  vRows.push({
    distinct_test_id: 'NIST_Verif_5_2_Max_Flow',
    test_id: 'NIST_Verif_5_2_IMO_Test_4_Max_Flow',
    standard_citation: 'NIST TN 1822 Sec. 3.1.5 (Verif.5.2) / IMO MSC.1/Circ.1533 Annex 3, Appendix 2, para. 6 (Test 4)',
    adaptation_note: '100 agents in 8 m x 5 m room with 1 m doorway; tests unthrottled CA flow vs 1.33 p/s cap.',
    metric: 'mean_exit_flow_p_per_s (clear_time_s)',
    measured_value: `${meanFlowPs.toFixed(3)} p/s (${clearTimeS.toFixed(1)}s)`,
    expected_criterion: '<= 1.33 p/s (NIST Verif.5.2 / IMO Test 4 limit)',
    passed: meanFlowPs <= 1.33 ? 'true' : 'false',
  });
}

// 6) IMO Test 9 (adapted for 300 agents <= 400 cap): Halving open exits (~2x evacuation duration)
{
  const runDoors = (closeTwo: boolean): number => {
    const g = buildGridRows('#');
    setRect(g, 5, 5, 44, 34, '.'); // 20 m x 15 m hall
    // 4 separate 1 m exits on perimeter walls
    setRect(g, 44, 11, 44, 12, 'E'); // E1
    setRect(g, 44, 27, 44, 28, 'E'); // E2
    setRect(g, 20, 5, 21, 5, 'E');   // N1
    setRect(g, 20, 34, 21, 34, 'E'); // S1
    const closures = closeTwo
      ? [
          { tick: 0, x: 44, y: 11 },
          { tick: 0, x: 44, y: 27 },
        ]
      : [];
    const sc = makeBlankScenario('verif_imo_test9', g.map((r) => r.join('')), 300, {}, closures, 800);
    const sim = new SimulationInstance(sc, 'dynamic', 42, {
      routingPolicy: 'dynamic',
      densityNormalization: 'walkable_only',
    });
    while (!sim.isStopped) sim.step();
    return (sim.t100Tick ?? 800) * 0.5;
  };
  const t4Doors = runDoors(false);
  const t2Doors = runDoors(true);
  const ratio = t2Doors / Math.max(0.5, t4Doors);
  vRows.push({
    distinct_test_id: 'IMO_Test_9_Exit_Halving',
    test_id: 'IMO_Test_9_Exit_Halving_Ratio',
    standard_citation: 'IMO MSC.1/Circ.1533 Annex 3, Appendix 2, para. 15 (Test 9, Fig. 3)',
    adaptation_note: 'Adapted from 1,000 to 300 occupants (BASICs max N=400); 4 doors open vs 2 doors closed at t=0.',
    metric: 'T_2doors / T_4doors',
    measured_value: `${t2Doors.toFixed(1)}s / ${t4Doors.toFixed(1)}s = ${ratio.toFixed(2)}x`,
    expected_criterion: 'Approximate doubling (~1.6x to 2.4x)',
    passed: ratio >= 1.6 && ratio <= 2.4 ? 'true' : 'false',
  });
}

// Write Verification Standards CSV
{
  const cols: (keyof VerificationRow)[] = [
    'distinct_test_id',
    'test_id',
    'standard_citation',
    'adaptation_note',
    'metric',
    'measured_value',
    'expected_criterion',
    'passed',
  ];
  const lines = [cols.join(',')];
  for (const r of vRows) {
    lines.push(cols.map((c) => `"${String(r[c]).replace(/"/g, '""')}"`).join(','));
  }
  const out = path.join(DATA_DIR, 'v13_verification_standards.csv');
  fs.writeFileSync(out, lines.join('\n') + '\n', 'utf8');
  console.log(`Wrote ${vRows.length} rows -> ${out}`);
}

// =========================================================================
// PART B: Flow-Density & Bottleneck Comparison (Weidmann 1993 + Seyfried 2008 arXiv:0810.1945)
// =========================================================================
interface FlowRow {
  experiment_type: 'corridor_fd' | 'bottleneck_width';
  input_label: string;
  target_density_agents_m2: string;
  door_width_m: string;
  measured_density_agents_m2: string;
  measured_speed_m_per_s: string;
  measured_flow_p_per_s: string;
  measured_specific_flow_p_per_s_m: string;
  weidmann_speed_m_per_s: string;
  weidmann_specific_flow_p_per_s_m: string;
  seyfried_linear_19w_p_per_s: string;
}

const fRows: FlowRow[] = [];

// B1) Fundamental diagram in congested corridor funnel at differing density levels
// Measure spatial occupancy in the 4 m x 15 m approach channel and mean flow per m width
for (const nAgents of [60, 100, 140, 180, 220, 260, 300, 360]) {
  const g = buildGridRows('#');
  setRect(g, 8, 12, 48, 25, '.'); // 20.5 m x 7.0 m approach corridor -> 4 m wide exit at x=48
  setRect(g, 48, 15, 48, 22, 'E'); // 4.0 m open end (8 cells) -> avoids doorway narrowing, measures dense pack flow
  const spawns: { x: number; y: number; speed: number; reactionDelay: number }[] = [];
  for (let x = 8; x <= 40 && spawns.length < nAgents; x++) {
    for (let y = 13; y <= 24 && spawns.length < nAgents; y++) {
      spawns.push({ x, y, speed: 1.0, reactionDelay: 0 });
    }
  }
  const sc = makeBlankScenario(`fd_n${nAgents}`, g.map((r) => r.join('')), nAgents, {
    beta: 0.55,
    mu: 0.8,
  });
  const sim = new SimulationInstance(sc, 'dynamic', 100 + nAgents, {
    routingPolicy: 'dynamic',
    densityNormalization: 'walkable_only',
  }, spawns);

  let speedSamples = 0;
  let speedCount = 0;
  let densitySamples = 0;
  let densitySum = 0;
  let evacuatedWindow = 0;
  const tStart = 6;
  const tEnd = 24;

  for (let t = 1; t <= 40 && !sim.isStopped; t++) {
    const prevX = sim.agents.map((a) => (a.status === 'active' ? a.x : -1));
    const tel = sim.step();
    if (t >= tStart && t <= tEnd) {
      for (let i = 0; i < sim.agents.length; i++) {
        if (prevX[i] >= 0 && sim.agents[i].status === 'active') {
          const dx = sim.agents[i].x - prevX[i];
          if (dx >= 0) {
            speedSamples += (dx * 0.5) / 0.5;
            speedCount++;
          }
          const idx = sim.agents[i].y * GRID_WIDTH + sim.agents[i].x;
          densitySum += sim.grid.localDensity[idx];
          densitySamples++;
        }
      }
      if (t === tEnd) evacuatedWindow = tel.evacuatedCount;
    }
  }

  const rhoObs = densitySamples > 0 ? densitySum / densitySamples : 0;
  const vObs = speedCount > 0 ? speedSamples / speedCount : 0;
  const jSpecObs = rhoObs * vObs;
  // Weidmann (1993) Kladek equation: v_W(rho) = 1.34 * (1 - exp(-1.913 * (1/rho - 1/5.4)))
  const vWeidmann =
    rhoObs > 0.01 && rhoObs < 5.4
      ? 1.34 * (1 - Math.exp(-1.913 * (1 / rhoObs - 1 / 5.4)))
      : 0;
  const jsWeidmann = rhoObs * vWeidmann;

  fRows.push({
    experiment_type: 'corridor_fd',
    input_label: `N=${nAgents}`,
    target_density_agents_m2: (nAgents / (33 * 0.5 * 12 * 0.5)).toFixed(3),
    door_width_m: '4.0',
    measured_density_agents_m2: rhoObs.toFixed(4),
    measured_speed_m_per_s: vObs.toFixed(4),
    measured_flow_p_per_s: (evacuatedWindow / (tEnd * 0.5)).toFixed(4),
    measured_specific_flow_p_per_s_m: jSpecObs.toFixed(4),
    weidmann_speed_m_per_s: vWeidmann.toFixed(4),
    weidmann_specific_flow_p_per_s_m: jsWeidmann.toFixed(4),
    seyfried_linear_19w_p_per_s: 'NA',
  });
}

// B2) Bottleneck width sweep: w in {0.5, 1.0, 1.5, 2.0, 2.5} m (1..5 cells) vs Seyfried Fig. 2 (1.9 * w)
for (const cellsWide of [1, 2, 3, 4, 5]) {
  const widthM = cellsWide * 0.5;
  const g = buildGridRows('#');
  setRect(g, 10, 12, 33, 27, '.'); // 12 m x 8 m holding room (24 x 16 = 384 cells)
  const yStart = 20 - Math.floor(cellsWide / 2);
  setRect(g, 34, yStart, 34, yStart + cellsWide - 1, 'E');
  const spawns: { x: number; y: number; speed: number; reactionDelay: number }[] = [];
  for (let x = 10; x <= 32 && spawns.length < 200; x++) {
    for (let y = 13; y <= 26 && spawns.length < 200; y++) {
      spawns.push({ x, y, speed: 1.0, reactionDelay: 0 });
    }
  }
  const sc = makeBlankScenario(`bn_w${cellsWide}`, g.map((r) => r.join('')), 200, {
    beta: 0.55,
    mu: 0.8,
  });
  const sim = new SimulationInstance(sc, 'dynamic', 50 + cellsWide, {
    routingPolicy: 'dynamic',
    densityNormalization: 'walkable_only',
  }, spawns);
  while (!sim.isStopped) sim.step();
  const clearS = (sim.t100Tick ?? 600) * 0.5;
  const flowPs = 200 / clearS;
  const specFlow = flowPs / widthM;

  fRows.push({
    experiment_type: 'bottleneck_width',
    input_label: `w=${widthM.toFixed(1)}m (${cellsWide} cells)`,
    target_density_agents_m2: (200 / (12 * 8)).toFixed(3),
    door_width_m: widthM.toFixed(1),
    measured_density_agents_m2: sim.peakBottleneckDensity.toFixed(4),
    measured_speed_m_per_s: 'NA',
    measured_flow_p_per_s: flowPs.toFixed(4),
    measured_specific_flow_p_per_s_m: specFlow.toFixed(4),
    weidmann_speed_m_per_s: 'NA',
    weidmann_specific_flow_p_per_s_m: 'NA',
    seyfried_linear_19w_p_per_s: (1.9 * widthM).toFixed(4),
  });
}

{
  const cols: (keyof FlowRow)[] = [
    'experiment_type',
    'input_label',
    'target_density_agents_m2',
    'door_width_m',
    'measured_density_agents_m2',
    'measured_speed_m_per_s',
    'measured_flow_p_per_s',
    'measured_specific_flow_p_per_s_m',
    'weidmann_speed_m_per_s',
    'weidmann_specific_flow_p_per_s_m',
    'seyfried_linear_19w_p_per_s',
  ];
  const lines = [cols.join(',')];
  for (const r of fRows) {
    lines.push(cols.map((c) => String(r[c])).join(','));
  }
  const out = path.join(DATA_DIR, 'v13_flow_density.csv');
  fs.writeFileSync(out, lines.join('\n') + '\n', 'utf8');
  console.log(`Wrote ${fRows.length} rows -> ${out}`);
}

// =========================================================================
// PART C: Paired 10-trial zero-hazard crowd_hall BASICs run for JuPedSim baseline comparison
// =========================================================================
{
  const crowdZero = structuredClone(BUNDLED_SCENARIOS[2]); // crowd_hall
  crowdZero.initialHazards = [];
  crowdZero.defaultParams.fireSpreadRate = 0;
  crowdZero.maxTicks = 280;
  const cols = [
    'simulator',
    'scenario_id',
    'trial',
    'seed',
    'agents_total',
    'evacuated_count',
    'safe_evac_rate_pct',
    't95_seconds',
    't100_seconds',
    'reached_95',
    'reached_100',
  ];
  const lines = [cols.join(',')];
  for (let i = 0; i < 10; i++) {
    const seed = 202627 + i * 7919;
    const sim = new SimulationInstance(crowdZero, 'dynamic', seed, {
      routingPolicy: 'dynamic',
      densityNormalization: 'walkable_only',
    });
    while (!sim.isStopped) sim.step();
    const t95s = sim.t95Tick !== null ? sim.t95Tick * 0.5 : 140.0;
    const t100s = sim.t100Tick !== null ? sim.t100Tick * 0.5 : 140.0;
    lines.push(
      [
        'BASICs_v1.3.0_DiscreteCA_Dynamic',
        'crowd_hall_zero_hazard',
        i + 1,
        seed,
        sim.agents.length,
        sim.evacuatedCount,
        ((100 * sim.evacuatedCount) / Math.max(1, sim.agents.length)).toFixed(4),
        t95s.toFixed(2),
        t100s.toFixed(2),
        sim.t95Tick !== null ? 'true' : 'false',
        sim.t100Tick !== null ? 'true' : 'false',
      ].join(',')
    );
  }
  const out = path.join(DATA_DIR, 'v13_basics_zero_hazard.csv');
  fs.writeFileSync(out, lines.join('\n') + '\n', 'utf8');
  console.log(`Wrote 10 rows -> ${out}`);
}
