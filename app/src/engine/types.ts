export const GRID_WIDTH = 60;
export const GRID_HEIGHT = 40;
export const GRID_SIZE = GRID_WIDTH * GRID_HEIGHT;
export const SQRT2 = Math.SQRT2;

export const enum CellType {
  FLOOR = 0,
  WALL = 1,
  EXIT = 2,
  DOOR = 3,
  ROAD = 4,
  SHELTER = 5,
}

export type CellTypeName = 'FLOOR' | 'WALL' | 'EXIT' | 'DOOR' | 'ROAD' | 'SHELTER';

export type HazardMode = 'flood' | 'fire';

export type RoutingMode = 'static' | 'dynamic';

export type RoutingPolicy =
  | 'legacy_static'
  | 'static_closure_aware'
  | 'replan_on_closure'
  | 'periodic_zero_weight'
  | 'dynamic';

export type DensityNormalization = 'fixed_3x3' | 'walkable_only';

export type AblationModeKey = 'static' | 'hazard_only' | 'crowd_only' | 'dynamic';

export interface ScheduledClosure {
  tick: number;
  x: number;
  y: number;
}

export type AgentStatus = 'active' | 'evacuated' | 'trapped';

export type SimulationCompletionStatus = 'active' | 'evacuated' | 'trapped' | 'time_limit';

export interface HazardPoint {
  x: number;
  y: number;
  intensity: number;
}

export interface SimulationParams {
  agentCount: number;       // N in [50, 400], default 200
  alpha: number;            // PEF hazard repulsion weight
  beta: number;             // PEF crowd density repulsion weight
  lambda: number;           // Dynamic Dijkstra hazard weight (>= 0)
  mu: number;               // Dynamic Dijkstra crowd density weight (>= 0)
  hCrit: number;            // Critical hazard threshold >= impassable (m in flood, [0,1] in fire)
  rerouteInterval: number;  // k ticks between Dijkstra sweeps (positive integer)
  rainRate: number;         // Flood uniform rainfall R (m/tick)
  gamma: number;            // Flood hydraulic-head gradient transfer coefficient
  windX: number;            // Fire wind vector x component [-1, 1]
  windY: number;            // Fire wind vector y component [-1, 1]
  fireSpreadRate: number;   // Fire spread base coefficient
  routingPolicy?: RoutingPolicy;
  densityNormalization?: DensityNormalization;
  /** Optional exit throughput cap in persons/s per metre of exit width. 0/undefined = unthrottled (v1.3.0 behaviour). */
  exitSpecificFlowPsPerM?: number;
}

export interface ScenarioDefinition {
  id: string;
  name: string;
  subtitle: string;
  hazardMode: HazardMode;
  width: number;
  height: number;
  cellSizeMeters: number;      // Physical cell side length (default 0.5 m -> 0.25 m^2 footprint)
  tickSeconds: number;         // Simulated seconds per tick (default 0.5 s)
  defaultAgents: number;
  defaultParams: SimulationParams;
  layout: string[];            // 40 rows of 60 chars: #, ., E, D, R, S
  elevation: number[][];       // 40x60 elevation z (meters)
  drainageOrFuel: number[][];  // 40x60 drainage (m/tick, flood) or fuel density ([0,1], fire)
  initialHazards: HazardPoint[]; // intensity: [0,1] for fire, depth in meters [0,2.5] for flood
  inflowEdges?: HazardPoint[]; // Persistent inflow boundary cells (rate in m/tick for flood)
  ignitionZones?: { x: number; y: number }[]; // Valid Monte Carlo ignition candidates
  scheduledClosures?: ScheduledClosure[]; // Deterministic mid-run doorway/exit closures
  maxTicks?: number;
}

export interface GridState {
  width: number;
  height: number;
  cellType: Uint8Array;
  elevation: Float32Array;
  drainageOrFuel: Float32Array;
  hazard: Float32Array;
  hazardNext: Float32Array;
  inflowSource: Float32Array;
  exitOpen: Uint8Array;         // 1 if open EXIT/SHELTER/DOOR, 0 if closed
  exitGroupId: Int16Array;      // Contiguous exit/shelter group ID (-1 if not exit/shelter)
  crowdCount: Uint8Array;       // Number of active agents currently on cell
  localDensity: Float32Array;   // 3x3 fixed-kernel crowd density rho(i,j,t) in agents/m^2
  congestionHeat: Float32Array; // Cumulative occupancy heat for visualization
}

export interface Agent {
  id: number;
  x: number;
  y: number;
  prevX: number;
  prevY: number;
  speed: number;            // cells per tick [0.85, 1.15]
  moveBudget: number;       // accumulated movement budget for sqrt(2) diagonal scaling
  reactionDelay: number;    // ticks remaining before agent starts moving
  status: AgentStatus;
  evacuatedAtTick: number | null;
  lastStepTick: number;
  congested: boolean;
}

export interface EvacuationSample {
  tick: number;
  evacuatedPct: number;
  trappedPct: number;
  peakDensity: number;
}

export interface StageTelemetry {
  tick: number;
  maxTicks: number;
  completionStatus: SimulationCompletionStatus;
  stage1Ms: number;
  stage2Ms: number;
  stage3Ms: number;
  totalTickMs: number;
  activeCount: number;
  evacuatedCount: number;
  trappedCount: number;
  totalAgents: number;
  evacuationRatePct: number;
  t95Tick: number | null;
  t100Tick: number | null;
  peakBottleneckDensity: number;
  congestedAgentTicksPerAgent: number;
  meanHazardExposure: number;
  reroutedThisTick: boolean;
  openExitCells: number;
}

export interface TrialResult {
  trial: number;
  seed: number;
  scenarioId: string;
  mode: RoutingMode;
  ablationMode?: AblationModeKey;
  agentsTotal: number;
  evacuatedCount: number;
  trappedCount: number;
  unresolvedCount?: number;
  safeEvacRatePct: number;
  t95Ticks: number;
  t100Ticks: number;
  t95Seconds: number;
  t100Seconds: number;
  reached95: boolean;
  reached100: boolean;
  peakBottleneckDensity: number;
  congestedAgentTicksPerAgent: number;
  meanStage1Ms: number;
  meanStage2Ms: number;
  meanStage3Ms: number;
}

export interface ModeSummaryStats {
  mode: RoutingMode;
  ablationMode?: AblationModeKey;
  trials: number;
  maxTicks: number;
  completed95Count: number;
  incomplete95Count: number;
  completed100Count: number;
  incomplete100Count: number;
  reached95Pct: number;
  reached100Pct: number;
  /** Restricted/capped mean T95 (incomplete trials capped at maxTicks). */
  meanT95: number;
  sdT95: number;
  /** Uncensored mean T95 across completed trials only, or null if none completed. */
  meanT95CompletedOnly: number | null;
  medianT95: number;
  medianT95Label: string;
  p95T95: number;
  /** Restricted/capped mean T100 (incomplete trials capped at maxTicks). */
  meanT100: number;
  sdT100: number;
  /** Uncensored mean T100 across completed trials only, or null if none completed. */
  meanT100CompletedOnly: number | null;
  medianT100Label: string;
  meanSafeEvacRatePct: number;
  sdSafeEvacRatePct: number;
  meanTrappedCount: number;
  sdTrappedCount: number;
  meanPeakDensity: number;
  sdPeakDensity: number;
  meanCongestedAgentTicksPerAgent: number;
  sdCongestedAgentTicksPerAgent: number;
  meanStage1Ms: number;
  meanStage2Ms: number;
  meanStage3Ms: number;
}

export interface MonteCarloResult {
  scenarioId: string;
  scenarioName: string;
  hazardMode: HazardMode;
  cellSizeMeters: number;
  tickSeconds: number;
  trialsCount: number;
  baseSeed: number;
  params: SimulationParams;
  staticSummary: ModeSummaryStats;
  dynamicSummary: ModeSummaryStats;
  t95TimeReductionPct: number;
  t100TimeReductionPct: number;
  trappedReductionPct: number;
  densityReductionPct: number;
  congestedTicksReductionPct: number;
  pValueT95: number;
  pValueSafeEvac: number;
  pValueTrapped: number;
  pValueCongestedTicks: number;
  trials: TrialResult[];
  elapsedMs: number;
}

export interface AblationStudyResult {
  scenarioId: string;
  scenarioName: string;
  hazardMode: HazardMode;
  cellSizeMeters: number;
  tickSeconds: number;
  trialsCount: number;
  maxTicks: number;
  summaries: Record<AblationModeKey, ModeSummaryStats>;
  pValuesVsStatic: Record<Exclude<AblationModeKey, 'static'>, {
    pValueT95: number;
    pValueSafeEvac: number;
    pValueTrapped: number;
    pValueCongestedTicks: number;
  }>;
  elapsedMs: number;
}
