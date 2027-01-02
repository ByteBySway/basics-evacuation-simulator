import { describe, expect, it } from 'vitest';
import { BUNDLED_SCENARIOS } from '../src/scenarios/index.ts';
import {
  createGridStateFromScenario,
  exportScenarioFromGrid,
  validateScenario,
} from '../src/scenarios/schema.ts';
import {
  FloodMassAccounting,
  MAX_FLOOD_DEPTH,
  stepFireCA,
  stepFloodCA,
  toggleExitAt,
} from '../src/engine/hazardCA.ts';
import {
  NEIGHBORS,
  groupExitClusters,
  isCellTraversable,
  isDiagonalBlockedForAgent,
  isDiagonalBlockedForHazard,
} from '../src/engine/geometry.ts';
import { DynamicRouter } from '../src/engine/dynamicRouter.ts';
import { stepCrowdAgents, updateCrowdDensity } from '../src/engine/pefCrowd.ts';
import {
  pairedTTestPValue,
  runMonteCarloSimulation,
} from '../src/engine/monteCarlo.ts';
import { SeededRNG } from '../src/engine/prng.ts';
import { SimulationInstance } from '../src/engine/simulation.ts';
import { buildSensorSnapshotJson, summarizeExitLoad } from '../src/engine/exitTelemetry.ts';
import {
  Agent,
  CellType,
  GRID_HEIGHT,
  GRID_SIZE,
  GRID_WIDTH,
  SimulationParams,
} from '../src/engine/types.ts';

function baseParams(overrides: Partial<SimulationParams> = {}): SimulationParams {
  return {
    agentCount: 60,
    alpha: 8,
    beta: 0.5,
    lambda: 20,
    mu: 1.5,
    hCrit: 0.72,
    rerouteInterval: 5,
    rainRate: 0,
    gamma: 0.14,
    windX: 0,
    windY: 0,
    fireSpreadRate: 0.12,
    ...overrides,
  };
}

function blankGrid(fillType: CellType = CellType.FLOOR) {
  const g = createGridStateFromScenario(BUNDLED_SCENARIOS[0]);
  g.cellType.fill(fillType);
  g.hazard.fill(0);
  g.hazardNext.fill(0);
  g.inflowSource.fill(0);
  g.drainageOrFuel.fill(0);
  g.elevation.fill(0);
  g.exitOpen.fill(1);
  g.crowdCount.fill(0);
  g.localDensity.fill(0);
  return g;
}

describe('BASICs repair & hardening regression tests', () => {
  it('shared NEIGHBORS contains all 8 unique Moore directions including SE (1,1)', () => {
    expect(NEIGHBORS).toHaveLength(8);
    const keys = new Set(NEIGHBORS.map((n) => `${n.dx},${n.dy}`));
    expect(keys.size).toBe(8);
    for (const dx of [-1, 0, 1]) {
      for (const dy of [-1, 0, 1]) {
        if (dx === 0 && dy === 0) continue;
        expect(keys.has(`${dx},${dy}`)).toBe(true);
      }
    }
    const se = NEIGHBORS.find((n) => n.dx === 1 && n.dy === 1);
    expect(se).toBeDefined();
    expect(se?.distance).toBe(Math.SQRT2);
  });

  it('propagates flood, fire, and routing independently across all 8 directions including SE', () => {
    const cx = 30;
    const cy = 20;
    const router = new DynamicRouter();

    for (const { dx, dy, distance } of NEIGHBORS) {
      // Flood propagation in each direction independently
      const fg = blankGrid(CellType.FLOOR);
      fg.hazard[cy * GRID_WIDTH + cx] = 1.0;
      stepFloodCA(fg, baseParams({ rainRate: 0, gamma: 0.14 }));
      expect(fg.hazard[(cy + dy) * GRID_WIDTH + (cx + dx)]).toBeGreaterThan(0);

      // Fire propagation in each direction independently
      const fireG = blankGrid(CellType.FLOOR);
      fireG.drainageOrFuel.fill(0.8);
      fireG.hazard[cy * GRID_WIDTH + cx] = 0.9;
      stepFireCA(fireG, baseParams({ windX: 0, windY: 0, fireSpreadRate: 0.12 }));
      expect(fireG.hazard[(cy + dy) * GRID_WIDTH + (cx + dx)]).toBeGreaterThan(0);

      // Routing distance from center to single exit in direction (dx, dy)
      const rg = blankGrid(CellType.WALL);
      rg.cellType[cy * GRID_WIDTH + cx] = CellType.FLOOR;
      rg.cellType[(cy + dy) * GRID_WIDTH + (cx + dx)] = CellType.EXIT;
      // Open orthogonal corners for diagonal steps so agent rule permits them
      if (dx !== 0 && dy !== 0) {
        rg.cellType[cy * GRID_WIDTH + (cx + dx)] = CellType.FLOOR;
        rg.cellType[(cy + dy) * GRID_WIDTH + cx] = CellType.FLOOR;
      }
      const dist = router.computeField(rg, baseParams({ lambda: 0, mu: 0 }));
      expect(dist[cy * GRID_WIDTH + cx]).toBeCloseTo(distance, 5);
    }
  });

  it('distinguishes open corner (0 walls), single pillar corner (1 wall), and sealed crease (2 walls)', () => {
    const g = blankGrid(CellType.FLOOR);
    // Open corner: (10,10) -> (11,11)
    expect(isDiagonalBlockedForAgent(g.cellType, 10, 10, 11, 11)).toBe(false);
    expect(isDiagonalBlockedForHazard(g.cellType, 10, 10, 11, 11)).toBe(false);

    // Single adjacent wall: (11,10)=WALL -> blocks agent (OR), allows hazard (AND)
    g.cellType[10 * GRID_WIDTH + 11] = CellType.WALL;
    expect(isDiagonalBlockedForAgent(g.cellType, 10, 10, 11, 11)).toBe(true);
    expect(isDiagonalBlockedForHazard(g.cellType, 10, 10, 11, 11)).toBe(false);

    // Two adjacent walls: sealed crease -> blocks both agent and hazard
    g.cellType[11 * GRID_WIDTH + 10] = CellType.WALL;
    expect(isDiagonalBlockedForAgent(g.cellType, 10, 10, 11, 11)).toBe(true);
    expect(isDiagonalBlockedForHazard(g.cellType, 10, 10, 11, 11)).toBe(true);
  });

  it('excludes closed EXIT/SHELTER cells as intermediate nodes in DynamicRouter and redirects to open exits', () => {
    const g = blankGrid(CellType.WALL);
    // Corridor: (10,10) FLOOR -> (11,10) CLOSED EXIT -> (12,10) OPEN EXIT
    g.cellType[10 * GRID_WIDTH + 10] = CellType.FLOOR;
    g.cellType[10 * GRID_WIDTH + 11] = CellType.EXIT;
    g.exitOpen[10 * GRID_WIDTH + 11] = 0; // closed!
    g.cellType[10 * GRID_WIDTH + 12] = CellType.EXIT;
    g.exitOpen[10 * GRID_WIDTH + 12] = 1; // open

    expect(isCellTraversable(g.cellType, g.exitOpen, g.hazard, 11, 10, false, true, 0.7)).toBe(false);
    const router = new DynamicRouter();
    const dynDist = router.computeField(g, baseParams());
    expect(dynDist[10 * GRID_WIDTH + 11]).toBe(Infinity);
    expect(dynDist[10 * GRID_WIDTH + 10]).toBe(Infinity);

    // Static baseline intentionally ignores closed exits
    const staticDist = router.computeField(g, baseParams(), {
      ignoreDynamicWeights: true,
      ignoreClosedAndHazard: true,
    });
    expect(staticDist[10 * GRID_WIDTH + 10]).toBeCloseTo(1, 5);

    // Add detour to another open exit at (10,11) -> dynamic routes there cleanly
    g.cellType[11 * GRID_WIDTH + 10] = CellType.EXIT;
    g.exitOpen[11 * GRID_WIDTH + 10] = 1;
    const dynRedirect = router.computeField(g, baseParams());
    expect(dynRedirect[10 * GRID_WIDTH + 10]).toBeCloseTo(1, 5);
  });

  it('blocks emergency escape agents from entering closed doors, closed exits, walls, or diagonal corners', () => {
    const g = blankGrid(CellType.WALL);
    const ax = 20;
    const ay = 20;
    g.cellType[ay * GRID_WIDTH + ax] = CellType.FLOOR;
    g.hazard[ay * GRID_WIDTH + ax] = 0.9; // lethal >= 0.72

    // Closed exit to East, closed door to West, safe floor diagonally SE blocked by walls on E/S
    g.cellType[ay * GRID_WIDTH + (ax + 1)] = CellType.EXIT;
    g.exitOpen[ay * GRID_WIDTH + (ax + 1)] = 0;
    g.hazard[ay * GRID_WIDTH + (ax + 1)] = 0.0;

    g.cellType[ay * GRID_WIDTH + (ax - 1)] = CellType.DOOR;
    g.exitOpen[ay * GRID_WIDTH + (ax - 1)] = 0;
    g.hazard[ay * GRID_WIDTH + (ax - 1)] = 0.0;

    g.cellType[(ay + 1) * GRID_WIDTH + (ax + 1)] = CellType.FLOOR;
    g.hazard[(ay + 1) * GRID_WIDTH + (ax + 1)] = 0.0;

    const agent: Agent = {
      id: 0,
      x: ax,
      y: ay,
      prevX: ax,
      prevY: ay,
      speed: 1.0,
      moveBudget: 0,
      reactionDelay: 0,
      status: 'active',
      evacuatedAtTick: null,
      lastStepTick: 0,
      congested: false,
    };
    g.crowdCount[ay * GRID_WIDTH + ax] = 1;
    const phi = new Float32Array(GRID_SIZE).fill(0);

    stepCrowdAgents(g, [agent], phi, baseParams(), 'dynamic', 1, new SeededRNG(1), new Int32Array([0]));
    // Cannot enter closed exit, closed door, or cut diagonally -> stays at (20,20) and becomes trapped (h=0.9 >= 0.84)
    expect(agent.x).toBe(ax);
    expect(agent.y).toBe(ay);
    expect(agent.status).toBe('trapped');
    expect(g.crowdCount[ay * GRID_WIDTH + ax]).toBe(0);
    expect(g.crowdCount[ay * GRID_WIDTH + (ax + 1)]).toBe(0);
    expect(g.crowdCount[ay * GRID_WIDTH + (ax - 1)]).toBe(0);

    // Open an adjacent exit to the North -> escaping agent evacuates cleanly
    g.cellType[(ay - 1) * GRID_WIDTH + ax] = CellType.EXIT;
    g.exitOpen[(ay - 1) * GRID_WIDTH + ax] = 1;
    g.hazard[(ay - 1) * GRID_WIDTH + ax] = 0.0;
    agent.status = 'active';
    g.crowdCount[ay * GRID_WIDTH + ax] = 1;

    const res = stepCrowdAgents(g, [agent], phi, baseParams(), 'dynamic', 2, new SeededRNG(1), new Int32Array([0]));
    expect(res.evacuatedThisTick).toBe(1);
    expect(agent.status).toBe('evacuated');
    expect(g.crowdCount[ay * GRID_WIDTH + ax]).toBe(0);
  });

  it('preserves 1.8 m flood depth through exportScenarioFromGrid -> validateScenario -> createGridStateFromScenario', () => {
    const floodScenario = structuredClone(BUNDLED_SCENARIOS[1]); // odisha_flood_ward
    const grid = createGridStateFromScenario(floodScenario);
    const targetX = 20;
    const targetY = 20;
    grid.cellType[targetY * GRID_WIDTH + targetX] = CellType.FLOOR;
    grid.hazard[targetY * GRID_WIDTH + targetX] = 1.8;

    const exported = exportScenarioFromGrid(floodScenario, grid, floodScenario.defaultParams);
    const validated = validateScenario(exported);
    const reloaded = createGridStateFromScenario(validated);
    expect(reloaded.hazard[targetY * GRID_WIDTH + targetX]).toBeCloseTo(1.8, 3);
  });

  it('tracks flood depth clipping and drainage in FloodMassAccounting', () => {
    const g = blankGrid(CellType.FLOOR);
    g.hazard[20 * GRID_WIDTH + 20] = MAX_FLOOD_DEPTH; // at 2.5 m cap
    const acc: FloodMassAccounting = {
      massBefore: 0,
      massAfter: 0,
      rainAdded: 0,
      inflowAdded: 0,
      drainRemoved: 0,
      clippedOverCap: 0,
      clampedBelowZero: 0,
      outflowCapped: 0,
    };

    // Rain adds water everywhere -> cell at 2.5 m must record clippedOverCap > 0
    stepFloodCA(g, baseParams({ rainRate: 0.2, gamma: 0 }), acc);
    expect(acc.rainAdded).toBeGreaterThan(0);
    expect(acc.clippedOverCap).toBeGreaterThan(0);
    expect(acc.massAfter).toBeCloseTo(
      acc.massBefore + acc.rainAdded + acc.inflowAdded - acc.drainRemoved - acc.clippedOverCap + acc.clampedBelowZero,
      3
    );

    // Zero rain/inflow/drain strictly below cap -> exact conservation
    const g2 = blankGrid(CellType.FLOOR);
    g2.hazard[20 * GRID_WIDTH + 20] = 1.5;
    stepFloodCA(g2, baseParams({ rainRate: 0, gamma: 0.14 }), acc);
    expect(acc.clippedOverCap).toBe(0);
    expect(acc.clampedBelowZero).toBe(0);
    expect(Math.abs(acc.massAfter - acc.massBefore)).toBeLessThan(1e-5);
  });

  it('rejects invalid scenario parameters with explicit field errors and preserves defaults', () => {
    const makeValid = () => structuredClone(BUNDLED_SCENARIOS[0]);

    const badAgents = makeValid();
    badAgents.defaultParams.agentCount = 100.5;
    expect(() => validateScenario(badAgents)).toThrow(/agentCount/);

    const badK = makeValid();
    badK.defaultParams.rerouteInterval = 0;
    expect(() => validateScenario(badK)).toThrow(/rerouteInterval/);

    const badLambda = makeValid();
    badLambda.defaultParams.lambda = -1;
    expect(() => validateScenario(badLambda)).toThrow(/lambda/);

    const badWind = makeValid();
    badWind.defaultParams.windX = 1.5;
    expect(() => validateScenario(badWind)).toThrow(/windX/);

    const badFireH = makeValid();
    badFireH.initialHazards = [{ x: 10, y: 10, intensity: 1.5 }];
    expect(() => validateScenario(badFireH)).toThrow(/intensity/);

    const badCoord = makeValid();
    badCoord.initialHazards = [{ x: 10.2, y: 10, intensity: 0.5 }];
    expect(() => validateScenario(badCoord)).toThrow(/initialHazards\[0\]\.x/);

    const badFloodH = structuredClone(BUNDLED_SCENARIOS[1]);
    badFloodH.initialHazards = [{ x: 10, y: 10, intensity: 2.9 }];
    expect(() => validateScenario(badFloodH)).toThrow(/intensity/);

    const badMaxTicks = makeValid();
    badMaxTicks.maxTicks = -5;
    expect(() => validateScenario(badMaxTicks)).toThrow(/maxTicks/);

    const defaultsCheck = makeValid();
    delete defaultsCheck.maxTicks;
    const valid = validateScenario(defaultsCheck);
    expect(valid.maxTicks).toBe(280);
  });

  it('stops stalled simulations at maxTicks with time_limit status and bounded history', () => {
    const sc = structuredClone(BUNDLED_SCENARIOS[0]);
    sc.maxTicks = 15;
    const sim = new SimulationInstance(sc, 'dynamic', 2026);
    // Lock all exits by toggling every open exit cluster
    for (let y = 0; y < GRID_HEIGHT; y++) {
      for (let x = 0; x < GRID_WIDTH; x++) {
        const idx = y * GRID_WIDTH + x;
        if (
          (sim.grid.cellType[idx] === CellType.EXIT || sim.grid.cellType[idx] === CellType.SHELTER) &&
          sim.grid.exitOpen[idx] === 1
        ) {
          toggleExitAt(sim.grid, x, y);
        }
      }
    }

    while (!sim.isStopped) {
      sim.step();
    }
    expect(sim.tick).toBe(15);
    expect(sim.isTimeLimitReached).toBe(true);
    expect(sim.completionStatus).toBe('time_limit');
    expect(sim.lastTelemetry.activeCount).toBeGreaterThan(0);
    expect(sim.evacuatedCount + sim.trappedCount + sim.lastTelemetry.activeCount).toBe(sim.agents.length);
    expect(sim.curveHistory.length).toBeLessThanOrEqual(sc.maxTicks + 1);
  });

  it('reports completed vs incomplete Monte Carlo trials and guards pairedTTestPValue', () => {
    expect(pairedTTestPValue([1, 2], [1])).toBe(1);
    expect(pairedTTestPValue([Number.NaN, 1], [1, 1])).toBe(1);
    expect(pairedTTestPValue([Number.NaN, 1, 2], [1, 1, 1])).toBeCloseTo(0.5, 5);

    const mc = runMonteCarloSimulation(BUNDLED_SCENARIOS[0], {
      trialsCount: 3,
      baseSeed: 101,
      maxTicks: 40, // short cap forces incomplete trials
    });
    expect(mc.dynamicSummary.maxTicks).toBe(40);
    expect(mc.dynamicSummary.completed95Count + mc.dynamicSummary.incomplete95Count).toBe(3);
    expect(mc.dynamicSummary.incomplete95Count).toBe(3);
    expect(mc.dynamicSummary.meanT95CompletedOnly).toBeNull();
  });

  it('groups diagonally adjacent exit cells (including SE 1,1) into one cluster and emits hazardUnits', () => {
    const g = blankGrid(CellType.FLOOR);
    g.cellType[10 * GRID_WIDTH + 10] = CellType.EXIT;
    g.cellType[11 * GRID_WIDTH + 11] = CellType.EXIT; // SE (1,1) diagonal neighbor!
    const { clusters } = groupExitClusters(g.cellType);
    expect(clusters).toHaveLength(1);
    expect(clusters[0]).toHaveLength(2);

    const sim = new SimulationInstance(BUNDLED_SCENARIOS[1], 'dynamic', 42);
    const zones = summarizeExitLoad(sim);
    expect(zones.length).toBeGreaterThanOrEqual(2);
    const snap = JSON.parse(buildSensorSnapshotJson(sim));
    expect(snap.hazardUnits).toBe('meters');
    expect(snap.maxTicks).toBe(sim.maxTicks);
    expect(snap.completionStatus).toBe(sim.completionStatus);
  });

  it('distinguishes legacy_static, static_closure_aware, replan_on_closure, periodic_zero_weight, and dynamic policies', () => {
    const sc = structuredClone(BUNDLED_SCENARIOS[2]); // crowd_hall
    // Seal East Central Exit cluster at t=0 (59,19) and South-East Exit cluster at tick 2 (59,32)
    sc.scheduledClosures = [
      { tick: 0, x: 59, y: 19 },
      { tick: 2, x: 59, y: 32 },
    ];
    sc.maxTicks = 12;

    const legacy = new SimulationInstance(sc, 'static', 7, { routingPolicy: 'legacy_static' });
    const closureStatic = new SimulationInstance(sc, 'static', 7, {
      routingPolicy: 'static_closure_aware',
    });
    const closureReplan = new SimulationInstance(sc, 'dynamic', 7, {
      routingPolicy: 'replan_on_closure',
    });
    const periodicZero = new SimulationInstance(sc, 'dynamic', 7, {
      routingPolicy: 'periodic_zero_weight',
      rerouteInterval: 3,
    });

    // At t=0, Central Exit (59,19) is closed: legacy_static assigns distance 0 there, others Infinity
    const centralIdx = 19 * GRID_WIDTH + 59;
    expect(legacy.staticDistField[centralIdx]).toBe(0);
    expect(closureStatic.staticDistField[centralIdx]).toBe(Infinity);
    expect(closureReplan.dynamicDistField[centralIdx]).toBe(Infinity);

    // Advance 3 ticks cleanly: SE Exit closes at tick 2 -> replan_on_closure reroutes on tick 2 only, NOT tick 3
    const t1Closure = closureReplan.step();
    const t2Closure = closureReplan.step();
    const t3Closure = closureReplan.step();
    expect(t1Closure.reroutedThisTick).toBe(false);
    expect(t2Closure.reroutedThisTick).toBe(true);
    expect(t3Closure.reroutedThisTick).toBe(false);
    expect(closureReplan.dynamicDistField[32 * GRID_WIDTH + 59]).toBe(Infinity);

    // static_closure_aware never recomputes after t=0 (still 0 at SE Exit after tick 2)
    closureStatic.step();
    const t2Static = closureStatic.step();
    expect(t2Static.reroutedThisTick).toBe(false);
    expect(closureStatic.staticDistField[32 * GRID_WIDTH + 59]).toBe(0);

    // periodic_zero_weight recomputes on schedule tick 3 even without new closure
    periodicZero.step();
    periodicZero.step();
    const t3Zero = periodicZero.step();
    expect(t3Zero.reroutedThisTick).toBe(true);
  });

  it('normalizes 3x3 walkable_only density without wall dilution compared to fixed_3x3', () => {
    const g = blankGrid(CellType.WALL);
    // Single 1x3 vertical doorway corridor surrounded on E & W by walls -> 3 walkable cells in (10,10)'s 3x3 patch
    for (let y = 9; y <= 11; y++) {
      g.cellType[y * GRID_WIDTH + 10] = CellType.FLOOR;
    }
    const mkAgent = (id: number, y: number): Agent => ({
      id,
      x: 10,
      y,
      prevX: 10,
      prevY: y,
      speed: 1,
      moveBudget: 0,
      reactionDelay: 0,
      status: 'active',
      evacuatedAtTick: null,
      lastStepTick: 0,
      congested: false,
    });
    const agents = [mkAgent(0, 9), mkAgent(1, 10), mkAgent(2, 11)]; // All 3 walkable cells occupied -> true density = 4.0 agents/m^2

    const fixedPeak = updateCrowdDensity(g, agents, 0.5, 'fixed_3x3');
    const fixedCenter = g.localDensity[10 * GRID_WIDTH + 10];
    expect(fixedCenter).toBeCloseTo(3 / 2.25, 4); // diluted by 6 wall cells!
    expect(fixedPeak).toBeCloseTo(3 / 2.25, 4);

    const walkablePeak = updateCrowdDensity(g, agents, 0.5, 'walkable_only');
    const walkableCenter = g.localDensity[10 * GRID_WIDTH + 10];
    expect(walkableCenter).toBeCloseTo(3 / (3 * 0.25), 4); // true 4.00 agents/m^2
    expect(walkablePeak).toBeCloseTo(4.0, 4);
  });

  it('maintains 1.00 m/s cardinal corridor speed (NIST Verif.2.1) without diagonal zig-zag drift', () => {
    const g = Array.from({ length: GRID_HEIGHT }, () => Array(GRID_WIDTH).fill('#'));
    for (let y = 18; y <= 21; y++) {
      for (let x = 2; x <= 54; x++) g[y][x] = '.';
      g[y][55] = 'E';
    }
    const sc = validateScenario({
      id: 'cardinal_speed_test',
      name: 'Cardinal Speed Test',
      subtitle: '2m wide straight corridor',
      hazardMode: 'fire',
      width: GRID_WIDTH,
      height: GRID_HEIGHT,
      cellSizeMeters: 0.5,
      tickSeconds: 0.5,
      defaultAgents: 50,
      defaultParams: {
        agentCount: 50,
        alpha: 0,
        beta: 0,
        lambda: 0,
        mu: 0,
        hCrit: 0.72,
        rerouteInterval: 4,
        rainRate: 0,
        gamma: 0.08,
        windX: 0,
        windY: 0,
        fireSpreadRate: 0,
      },
      layout: g.map((r) => r.join('')),
      elevation: Array.from({ length: GRID_HEIGHT }, () => Array(GRID_WIDTH).fill(0)),
      drainageOrFuel: Array.from({ length: GRID_HEIGHT }, () => Array(GRID_WIDTH).fill(0)),
      initialHazards: [],
      maxTicks: 100,
    });
    const sim = new SimulationInstance(
      sc,
      'dynamic',
      1,
      { routingPolicy: 'dynamic', densityNormalization: 'walkable_only' },
      [{ x: 5, y: 19, speed: 1.0, reactionDelay: 0 }]
    );
    while (!sim.isStopped) sim.step();
    expect(sim.agents[0].status).toBe('evacuated');
    expect(sim.agents[0].evacuatedAtTick).toBe(50); // 25.0 m at 1.0 m/s = 25.0 s (50 ticks)
  });

  it('preserves prevX/prevY across non-moving ticks so the 0.22 backtracking penalty activates', () => {
    const g = blankGrid(CellType.FLOOR);
    const phi = new Float32Array(GRID_WIDTH * GRID_HEIGHT).fill(10);
    // Agent at (10,10) previously stepped from (9,10); (9,10) is slightly better (-0.10 slope)
    // than (11,10) (-0.00 slope), so WITHOUT the 0.22 penalty it would bounce back to (9,10).
    // Even after a wait tick (moveBudget < 1.0), prevX/prevY MUST remain (9,10).
    phi[10 * GRID_WIDTH + 10] = 10.0;
    phi[10 * GRID_WIDTH + 9] = 9.9;
    phi[10 * GRID_WIDTH + 11] = 10.0;
    for (let y = 0; y < GRID_HEIGHT; y++) {
      for (let x = 0; x < GRID_WIDTH; x++) {
        if (y !== 10 || x < 9 || x > 11) {
          g.cellType[y * GRID_WIDTH + x] = CellType.WALL;
        }
      }
    }
    const agent: Agent = {
      id: 0,
      x: 10,
      y: 10,
      prevX: 9,
      prevY: 10,
      speed: 0.6,
      moveBudget: 0.0, // First tick waits (0.6 < 1.0), second tick moves (1.2 >= 1.0)
      reactionDelay: 0,
      status: 'active',
      evacuatedAtTick: null,
      lastStepTick: 0,
      congested: false,
    };
    g.crowdCount[10 * GRID_WIDTH + 10] = 1;
    const rng = new SeededRNG(42);
    const order = new Int32Array(1);
    const baseParams = { ...BUNDLED_SCENARIOS[0].defaultParams, hCrit: 0.9 };

    // Tick 1: agent waits (moveBudget = 0.6 < 1.0)
    stepCrowdAgents(g, [agent], phi, baseParams, 'dynamic', 1, rng, order, 0.5, 0.5);
    expect(agent.x).toBe(10);
    expect(agent.prevX).toBe(9);
    expect(agent.prevY).toBe(10);

    // Tick 2: agent moves; backPenalty (0.22) outweighs 0.10 slope gain to (9,10), choosing (11,10)
    stepCrowdAgents(g, [agent], phi, baseParams, 'dynamic', 2, rng, order, 0.5, 0.5);
    expect(agent.x).toBe(11);
    expect(agent.prevX).toBe(10);
    expect(agent.prevY).toBe(10);
  });

  it('throttles doorway flow accurately near exitSpecificFlowPsPerM (<= 1.33 p/s IMO cap at 1.3 p/s/m)', () => {
    const g = Array.from({ length: GRID_HEIGHT }, () => Array(GRID_WIDTH).fill('#'));
    for (let y = 10; y <= 19; y++) {
      for (let x = 10; x <= 25; x++) g[y][x] = '.';
    }
    g[14][25] = 'E';
    g[15][25] = 'E'; // 1.0 m doorway (2 cells x 0.5 m)
    const spawns: { x: number; y: number; speed: number; reactionDelay: number }[] = [];
    for (let y = 10; y <= 19; y++) {
      for (let x = 10; x <= 19; x++) spawns.push({ x, y, speed: 1.0, reactionDelay: 0 });
    }
    const sc = validateScenario({
      id: 'door_cap_test',
      name: 'Door Cap Test',
      subtitle: '1.0 m doorway capacity check',
      hazardMode: 'fire',
      width: GRID_WIDTH,
      height: GRID_HEIGHT,
      cellSizeMeters: 0.5,
      tickSeconds: 0.5,
      defaultAgents: 100,
      defaultParams: {
        agentCount: 100,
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
      },
      layout: g.map((r) => r.join('')),
      elevation: Array.from({ length: GRID_HEIGHT }, () => Array(GRID_WIDTH).fill(0)),
      drainageOrFuel: Array.from({ length: GRID_HEIGHT }, () => Array(GRID_WIDTH).fill(0)),
      initialHazards: [],
      maxTicks: 400,
    });

    const capped = new SimulationInstance(
      sc,
      'dynamic',
      9,
      { routingPolicy: 'dynamic', densityNormalization: 'walkable_only', exitSpecificFlowPsPerM: 1.3 },
      spawns
    );
    while (!capped.isStopped) capped.step();
    expect(capped.evacuatedCount).toBe(100);
    const totalSeconds = (capped.t100Tick ?? 400) * 0.5;
    const flowPs = 100 / totalSeconds;
    expect(flowPs).toBeLessThanOrEqual(1.33);
    expect(flowPs).toBeGreaterThanOrEqual(1.1);
  });

  it('documents initial 1-credit burst allowance and enforces steady-state short-window door rate', () => {
    const g = blankGrid(CellType.WALL);
    // 1.0 m doorway (2 open sink cells at (25,14) and (25,15)) fed by a packed queue of 20 agents
    for (let y = 12; y <= 17; y++) {
      for (let x = 22; x <= 24; x++) {
        g.cellType[y * GRID_WIDTH + x] = CellType.FLOOR;
      }
    }
    g.cellType[14 * GRID_WIDTH + 25] = CellType.EXIT;
    g.cellType[15 * GRID_WIDTH + 25] = CellType.EXIT;
    g.exitOpen[14 * GRID_WIDTH + 25] = 1;
    g.exitOpen[15 * GRID_WIDTH + 25] = 1;

    const phi = new Float32Array(GRID_WIDTH * GRID_HEIGHT).fill(100);
    for (let y = 12; y <= 17; y++) {
      for (let x = 22; x <= 24; x++) {
        phi[y * GRID_WIDTH + x] = Math.abs(25 - x) + Math.abs(y - 14.5) * 0.2;
      }
    }
    phi[14 * GRID_WIDTH + 25] = 0;
    phi[15 * GRID_WIDTH + 25] = 0;

    const agents: Agent[] = [];
    let id = 0;
    for (let x = 24; x >= 22; x--) {
      for (let y = 12; y <= 17; y++) {
        agents.push({
          id: id++,
          x,
          y,
          prevX: x,
          prevY: y,
          speed: 2.0,
          moveBudget: 1.0,
          reactionDelay: 0,
          status: 'active',
          evacuatedAtTick: null,
          lastStepTick: 0,
          congested: false,
        });
        g.crowdCount[y * GRID_WIDTH + x] = 1;
      }
    }

    const rng = new SeededRNG(7);
    const order = new Int32Array(agents.length);
    const params = {
      ...BUNDLED_SCENARIOS[0].defaultParams,
      hCrit: 0.9,
      exitSpecificFlowPsPerM: 1.3,
    };

    const perTickEvac: number[] = [];
    for (let tick = 1; tick <= 11; tick++) {
      const res = stepCrowdAgents(g, agents, phi, params, 'dynamic', tick, rng, order, 0.5, 0.5);
      perTickEvac.push(res.evacuatedThisTick);
    }

    // Tick 1 allows the initial burst: 1 credit per open sink cell -> exactly 2 agents immediately
    expect(perTickEvac[0]).toBe(2);
    // Steady-state 10-tick window (5.0 s, ticks 2..11) at 1.3 p/s/m x 1.0 m nominal width = 6.5 expected credits -> at most 7 admissions
    const steadyAdmissions = perTickEvac.slice(1).reduce((a, b) => a + b, 0);
    expect(steadyAdmissions).toBeLessThanOrEqual(7);
    expect(steadyAdmissions).toBeGreaterThanOrEqual(5);
  });
});
