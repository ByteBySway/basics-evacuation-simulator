import {
  Agent,
  CellType,
  DensityNormalization,
  EvacuationSample,
  GRID_SIZE,
  GRID_WIDTH,
  GridState,
  HazardMode,
  RoutingMode,
  RoutingPolicy,
  ScenarioDefinition,
  ScheduledClosure,
  SimulationCompletionStatus,
  SimulationParams,
  StageTelemetry,
} from './types.ts';
import { SeededRNG } from './prng.ts';
import {
  NEIGHBORS,
  clampHazard,
  inBounds,
  isEvacuationSink,
} from './geometry.ts';
import {
  countOpenExitCells,
  injectHazardAt,
  setExitOrDoorOpen,
  stepHazardCA,
  toggleExitAt,
} from './hazardCA.ts';
import { DynamicRouter } from './dynamicRouter.ts';
import {
  computeCompositePotential,
  stepCrowdAgents,
  updateCrowdDensity,
} from './pefCrowd.ts';
import { createGridStateFromScenario } from '../scenarios/schema.ts';

function nowMs(): number {
  return typeof performance !== 'undefined' ? performance.now() : Date.now();
}

const MAX_CURVE_HISTORY_SAMPLES = 1000;

export class SimulationInstance {
  readonly scenario: ScenarioDefinition;
  readonly routingMode: RoutingMode;
  readonly routingPolicy: RoutingPolicy;
  readonly densityNormalization: DensityNormalization;
  readonly maxTicks: number;
  readonly grid: GridState;
  readonly agents: Agent[];
  readonly params: SimulationParams;
  readonly router = new DynamicRouter();
  readonly staticDistField = new Float32Array(GRID_SIZE);
  readonly dynamicDistField = new Float32Array(GRID_SIZE);
  readonly phiField = new Float32Array(GRID_SIZE);
  readonly curveHistory: EvacuationSample[] = [];

  private rng: SeededRNG;
  private orderBuffer: Int32Array;
  private dirtyRoute = true;
  private closureDirty = false;
  private readonly scheduledClosures: ScheduledClosure[];

  tick = 0;
  evacuatedCount = 0;
  trappedCount = 0;
  t95Tick: number | null = null;
  t100Tick: number | null = null;
  peakBottleneckDensity = 0;
  congestedAgentTicksTotal = 0;
  lastTelemetry: StageTelemetry;

  constructor(
    scenario: ScenarioDefinition,
    routingMode: RoutingMode,
    seed: number,
    paramsOverride?: Partial<SimulationParams>,
    precomputedSpawns?: { x: number; y: number; speed: number; reactionDelay: number }[],
    forcedIgnitions?: { x: number; y: number; intensity: number }[]
  ) {
    this.scenario = scenario;
    this.routingMode = routingMode;
    this.params = { ...scenario.defaultParams, ...paramsOverride };
    this.routingPolicy =
      this.params.routingPolicy ?? (routingMode === 'dynamic' ? 'dynamic' : 'legacy_static');
    this.densityNormalization = this.params.densityNormalization ?? 'walkable_only';
    this.maxTicks = Math.max(1, Math.round(scenario.maxTicks ?? 280));
    this.params.agentCount = Math.max(50, Math.min(400, Math.round(this.params.agentCount)));
    this.rng = new SeededRNG(seed);
    this.grid = createGridStateFromScenario(scenario);
    this.scheduledClosures = scenario.scheduledClosures ?? [];

    for (const sc of this.scheduledClosures) {
      if (sc.tick === 0) {
        setExitOrDoorOpen(this.grid, sc.x, sc.y, false);
      }
    }

    if (forcedIgnitions && forcedIgnitions.length > 0) {
      // Replace initial point hazards with trial-specific ignition points while preserving river inflow
      this.grid.hazard.fill(0);
      if (scenario.inflowEdges) {
        for (const inf of scenario.inflowEdges) {
          if (!inBounds(inf.x, inf.y)) continue;
          const idx = inf.y * GRID_WIDTH + inf.x;
          if (this.grid.cellType[idx] !== CellType.WALL) {
            this.grid.hazard[idx] = Math.max(
              this.grid.hazard[idx],
              clampHazard(inf.intensity * 2, scenario.hazardMode)
            );
          }
        }
      }
      for (const ig of forcedIgnitions) {
        injectHazardAt(this.grid, ig.x, ig.y, scenario.hazardMode, 1);
        if (!inBounds(ig.x, ig.y)) continue;
        const idx = ig.y * GRID_WIDTH + ig.x;
        if (this.grid.cellType[idx] !== CellType.WALL) {
          this.grid.hazard[idx] = clampHazard(ig.intensity, scenario.hazardMode);
        }
      }
    }

    // Compute t = 0 baseline distance field according to routing policy
    const staticField = this.router.computeField(this.grid, this.params, {
      ignoreDynamicWeights: true,
      ignoreClosedAndHazard: this.routingPolicy === 'legacy_static',
    });
    this.staticDistField.set(staticField);

    // Initialize agents (identical spawn positions/attributes when given precomputedSpawns)
    const spawns = precomputedSpawns ?? generateAgentSpawns(this.grid, this.params.agentCount, seed);
    this.agents = spawns.map((sp, id) => {
      const idx = sp.y * GRID_WIDTH + sp.x;
      this.grid.crowdCount[idx]++;
      return {
        id,
        x: sp.x,
        y: sp.y,
        prevX: sp.x,
        prevY: sp.y,
        speed: sp.speed,
        moveBudget: 0,
        reactionDelay: sp.reactionDelay,
        status: 'active',
        evacuatedAtTick: null,
        lastStepTick: 0,
        congested: false,
      };
    });
    this.orderBuffer = new Int32Array(this.agents.length);

    // Initial density & routing setup
    const peak0 = updateCrowdDensity(
      this.grid,
      this.agents,
      this.scenario.cellSizeMeters ?? 0.5,
      this.densityNormalization
    );
    this.peakBottleneckDensity = peak0;
    const t3Start = nowMs();
    if (this.routingPolicy === 'dynamic') {
      const dyn = this.router.computeField(this.grid, this.params);
      this.dynamicDistField.set(dyn);
    } else if (
      this.routingPolicy === 'replan_on_closure' ||
      this.routingPolicy === 'periodic_zero_weight'
    ) {
      const topo = this.router.computeField(this.grid, this.params, {
        ignoreDynamicWeights: true,
        ignoreClosedAndHazard: false,
      });
      this.dynamicDistField.set(topo);
    } else {
      this.dynamicDistField.set(this.staticDistField);
    }
    const t3Ms = nowMs() - t3Start;
    this.dirtyRoute = false;

    const activeInitField =
      this.routingPolicy === 'legacy_static' || this.routingPolicy === 'static_closure_aware'
        ? this.staticDistField
        : this.dynamicDistField;
    computeCompositePotential(
      this.grid,
      activeInitField,
      this.params,
      this.phiField,
      this.routingMode
    );

    this.lastTelemetry = {
      tick: 0,
      maxTicks: this.maxTicks,
      completionStatus: this.completionStatus,
      stage1Ms: 0,
      stage2Ms: 0,
      stage3Ms: t3Ms,
      totalTickMs: t3Ms,
      activeCount: this.agents.length,
      evacuatedCount: 0,
      trappedCount: 0,
      totalAgents: this.agents.length,
      evacuationRatePct: 0,
      t95Tick: null,
      t100Tick: null,
      peakBottleneckDensity: peak0,
      congestedAgentTicksPerAgent: 0,
      meanHazardExposure: 0,
      reroutedThisTick: true,
      openExitCells: countOpenExitCells(this.grid),
    };
    this.curveHistory.push({
      tick: 0,
      evacuatedPct: 0,
      trappedPct: 0,
      peakDensity: peak0,
    });
  }

  get hazardMode(): HazardMode {
    return this.scenario.hazardMode;
  }

  /** True when every agent is resolved (evacuated or trapped). */
  get isComplete(): boolean {
    return this.evacuatedCount + this.trappedCount >= this.agents.length;
  }

  /** True when the tick counter has reached the scenario's maxTicks horizon. */
  get isTimeLimitReached(): boolean {
    return this.tick >= this.maxTicks;
  }

  /** True when stepping should halt (either all agents resolved or time limit reached). */
  get isStopped(): boolean {
    return this.isComplete || this.isTimeLimitReached;
  }

  get completionStatus(): SimulationCompletionStatus {
    if (this.agents.length === 0 || this.evacuatedCount >= this.agents.length) {
      return 'evacuated';
    }
    if (this.isComplete) {
      return this.trappedCount > 0 ? 'trapped' : 'evacuated';
    }
    if (this.isTimeLimitReached) {
      return 'time_limit';
    }
    return 'active';
  }

  private get usesStaticOnlyField(): boolean {
    return (
      this.routingPolicy === 'legacy_static' || this.routingPolicy === 'static_closure_aware'
    );
  }

  private recomputeDynamicPolicyField(): number {
    const t3Start = nowMs();
    const field =
      this.routingPolicy === 'dynamic'
        ? this.router.computeField(this.grid, this.params)
        : this.router.computeField(this.grid, this.params, {
            ignoreDynamicWeights: true,
            ignoreClosedAndHazard: false,
          });
    this.dynamicDistField.set(field);
    return nowMs() - t3Start;
  }

  get unresolvedCount(): number {
    return Math.max(0, this.agents.length - this.evacuatedCount - this.trappedCount);
  }

  updateParams(next: Partial<SimulationParams>): void {
    Object.assign(this.params, next);
    this.dirtyRoute = true;
  }

  /** Interactive hazard injection triggers immediate dynamic routing recomputation. */
  applyJudgeHazard(x: number, y: number, radius = 1): boolean {
    const changed = injectHazardAt(this.grid, x, y, this.scenario.hazardMode, radius);
    if (changed) {
      this.dirtyRoute = true;
      if (this.routingPolicy === 'dynamic' || this.routingPolicy === 'periodic_zero_weight') {
        const t3Ms = this.recomputeDynamicPolicyField();
        computeCompositePotential(
          this.grid,
          this.dynamicDistField,
          this.params,
          this.phiField,
          this.routingMode
        );
        this.lastTelemetry = {
          ...this.lastTelemetry,
          stage3Ms: t3Ms,
          reroutedThisTick: true,
        };
        this.dirtyRoute = false;
      }
    }
    return changed;
  }

  /** Interactive exit toggle triggers immediate closure-aware/dynamic routing recomputation. */
  applyJudgeExitToggle(x: number, y: number): boolean | null {
    const res = toggleExitAt(this.grid, x, y);
    if (res !== null) {
      this.dirtyRoute = true;
      this.closureDirty = true;
      if (!this.usesStaticOnlyField) {
        const t3Ms = this.recomputeDynamicPolicyField();
        computeCompositePotential(
          this.grid,
          this.dynamicDistField,
          this.params,
          this.phiField,
          this.routingMode
        );
        this.lastTelemetry = {
          ...this.lastTelemetry,
          stage3Ms: t3Ms,
          reroutedThisTick: true,
          openExitCells: countOpenExitCells(this.grid),
        };
        this.dirtyRoute = false;
        this.closureDirty = false;
      } else {
        this.lastTelemetry = {
          ...this.lastTelemetry,
          openExitCells: countOpenExitCells(this.grid),
        };
      }
    }
    return res;
  }

  step(): StageTelemetry {
    const tickStart = nowMs();
    this.tick++;

    // Apply deterministic scheduled closures for this tick
    for (const sc of this.scheduledClosures) {
      if (sc.tick === this.tick && setExitOrDoorOpen(this.grid, sc.x, sc.y, false)) {
        this.closureDirty = true;
        this.dirtyRoute = true;
      }
    }

    // 1. Hazard Cellular-Automata Update
    const s1Start = nowMs();
    stepHazardCA(this.grid, this.scenario.hazardMode, this.params);
    const stage1Ms = nowMs() - s1Start;

    // 2. Policy-Based Routing Recomputation
    let stage3Ms = 0;
    let reroutedThisTick = false;
    const interval = Math.max(1, Math.round(this.params.rerouteInterval));
    const shouldRecompute =
      this.routingPolicy === 'replan_on_closure'
        ? this.closureDirty
        : (this.routingPolicy === 'periodic_zero_weight' || this.routingPolicy === 'dynamic') &&
          (this.dirtyRoute || this.tick % interval === 0);

    if (shouldRecompute) {
      stage3Ms = this.recomputeDynamicPolicyField();
      reroutedThisTick = true;
      this.dirtyRoute = false;
      this.closureDirty = false;
    }

    // 3. Composite Potential-Field Calculation + 8-Directional Crowd Movement
    const s2Start = nowMs();
    const activeExitField = this.usesStaticOnlyField
      ? this.staticDistField
      : this.dynamicDistField;
    computeCompositePotential(
      this.grid,
      activeExitField,
      this.params,
      this.phiField,
      this.routingMode
    );

    const cellSize = this.scenario.cellSizeMeters ?? 0.5;
    const tickSeconds = this.scenario.tickSeconds ?? 0.5;
    const { evacuatedThisTick, trappedThisTick, meanHazard, congestedCount } = stepCrowdAgents(
      this.grid,
      this.agents,
      this.phiField,
      this.params,
      this.routingMode,
      this.tick,
      this.rng,
      this.orderBuffer,
      cellSize,
      tickSeconds
    );

    this.evacuatedCount += evacuatedThisTick;
    this.trappedCount += trappedThisTick;
    this.congestedAgentTicksTotal += congestedCount;

    const currentPeakDensity = updateCrowdDensity(
      this.grid,
      this.agents,
      cellSize,
      this.densityNormalization
    );
    if (currentPeakDensity > this.peakBottleneckDensity) {
      this.peakBottleneckDensity = currentPeakDensity;
    }
    const stage2Ms = nowMs() - s2Start;

    const totalAgents = this.agents.length;
    const evacPct = totalAgents > 0 ? (this.evacuatedCount / totalAgents) * 100 : 100;
    const trappedPct = totalAgents > 0 ? (this.trappedCount / totalAgents) * 100 : 0;

    if (this.t95Tick === null && evacPct >= 95) {
      this.t95Tick = this.tick;
    }
    if (this.t100Tick === null && this.evacuatedCount >= totalAgents) {
      this.t100Tick = this.tick;
    }

    const totalTickMs = nowMs() - tickStart;
    this.lastTelemetry = {
      tick: this.tick,
      maxTicks: this.maxTicks,
      completionStatus: this.completionStatus,
      stage1Ms,
      stage2Ms,
      stage3Ms,
      totalTickMs,
      activeCount: Math.max(0, totalAgents - this.evacuatedCount - this.trappedCount),
      evacuatedCount: this.evacuatedCount,
      trappedCount: this.trappedCount,
      totalAgents,
      evacuationRatePct: evacPct,
      t95Tick: this.t95Tick,
      t100Tick: this.t100Tick,
      peakBottleneckDensity: this.peakBottleneckDensity,
      congestedAgentTicksPerAgent:
        totalAgents > 0 ? this.congestedAgentTicksTotal / totalAgents : 0,
      meanHazardExposure: meanHazard,
      reroutedThisTick,
      openExitCells: countOpenExitCells(this.grid),
    };

    const maxSamples = Math.min(MAX_CURVE_HISTORY_SAMPLES, this.maxTicks + 1);
    if (this.curveHistory.length < maxSamples) {
      this.curveHistory.push({
        tick: this.tick,
        evacuatedPct: evacPct,
        trappedPct,
        peakDensity: currentPeakDensity,
      });
    } else if (maxSamples > 1) {
      // Preserve sample 0 and update trailing sample without unbounded memory growth
      this.curveHistory[maxSamples - 1] = {
        tick: this.tick,
        evacuatedPct: evacPct,
        trappedPct,
        peakDensity: currentPeakDensity,
      };
    }

    return this.lastTelemetry;
  }
}

/**
 * Generates deterministic initial agent spawns on safe walkable FLOOR/ROAD cells
 * at least minExitDistance away from exits so routes are non-trivial and identical
 * across Static Baseline vs Dynamic comparisons.
 */
export function generateAgentSpawns(
  grid: GridState,
  agentCount: number,
  seed: number,
  minExitDistance = 4
): { x: number; y: number; speed: number; reactionDelay: number }[] {
  const rng = new SeededRNG(seed ^ 0x9e3779b9);

  // Compute unweighted BFS distance from exits
  const exitDist = new Int16Array(GRID_SIZE);
  exitDist.fill(-1);
  const q = new Int32Array(GRID_SIZE);
  let head = 0;
  let tail = 0;
  for (let i = 0; i < GRID_SIZE; i++) {
    if (isEvacuationSink(grid.cellType[i])) {
      exitDist[i] = 0;
      q[tail++] = i;
    }
  }
  while (head < tail) {
    const cur = q[head++];
    const cx = cur % GRID_WIDTH;
    const cy = (cur - cx) / GRID_WIDTH;
    const d = exitDist[cur] + 1;
    for (const { dx, dy } of NEIGHBORS) {
      const nx = cx + dx;
      const ny = cy + dy;
      if (!inBounds(nx, ny)) continue;
      const nIdx = ny * GRID_WIDTH + nx;
      if (grid.cellType[nIdx] === CellType.WALL || exitDist[nIdx] !== -1) continue;
      exitDist[nIdx] = d;
      q[tail++] = nIdx;
    }
  }

  const primaryCandidates: number[] = [];
  const fallbackCandidates: number[] = [];

  for (let i = 0; i < GRID_SIZE; i++) {
    const t = grid.cellType[i];
    if (t !== CellType.FLOOR && t !== CellType.ROAD) continue;
    if (grid.hazard[i] >= 0.3) continue;
    if (exitDist[i] < 0) continue;
    if (exitDist[i] >= minExitDistance) {
      primaryCandidates.push(i);
    } else if (exitDist[i] >= 2) {
      fallbackCandidates.push(i);
    }
  }

  rng.shuffle(primaryCandidates);
  rng.shuffle(fallbackCandidates);
  const pool = primaryCandidates.concat(fallbackCandidates);

  const count = Math.min(agentCount, pool.length);
  const spawns: { x: number; y: number; speed: number; reactionDelay: number }[] = [];
  for (let i = 0; i < count; i++) {
    const idx = pool[i];
    const x = idx % GRID_WIDTH;
    const y = (idx - x) / GRID_WIDTH;
    spawns.push({
      x,
      y,
      speed: rng.nextRange(0.85, 1.15),
      reactionDelay: rng.nextInt(0, 5),
    });
  }
  return spawns;
}
