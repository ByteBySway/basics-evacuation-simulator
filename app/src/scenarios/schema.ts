import {
  CellType,
  GRID_HEIGHT,
  GRID_SIZE,
  GRID_WIDTH,
  GridState,
  HazardMode,
  ScenarioDefinition,
  SimulationParams,
} from '../engine/types.ts';
import {
  MAX_FLOOD_DEPTH,
  clampHazard,
  groupExitClusters,
  inBounds,
  isEvacuationSink,
  maxHazardForMode,
} from '../engine/geometry.ts';

export { isEvacuationSink };

const CHAR_TO_CELL: Record<string, CellType> = {
  '#': CellType.WALL,
  '.': CellType.FLOOR,
  'E': CellType.EXIT,
  'D': CellType.DOOR,
  'R': CellType.ROAD,
  'S': CellType.SHELTER,
};

const CELL_TO_CHAR: Record<number, string> = {
  [CellType.WALL]: '#',
  [CellType.FLOOR]: '.',
  [CellType.EXIT]: 'E',
  [CellType.DOOR]: 'D',
  [CellType.ROAD]: 'R',
  [CellType.SHELTER]: 'S',
};

export function isWalkableCellType(type: number): boolean {
  return type !== CellType.WALL;
}

function assertFiniteInRange(
  field: string,
  val: unknown,
  min: number,
  max: number,
  options: { integer?: boolean; exclusiveMin?: boolean } = {}
): number {
  if (typeof val !== 'number' || !Number.isFinite(val)) {
    throw new Error(`${field} must be a finite number, got ${String(val)}.`);
  }
  if (options.integer && !Number.isInteger(val)) {
    throw new Error(`${field} must be an integer, got ${val}.`);
  }
  const tooLow = options.exclusiveMin ? val <= min : val < min;
  if (tooLow || val > max) {
    const bracket = options.exclusiveMin ? `(${min}, ${max}]` : `[${min}, ${max}]`;
    throw new Error(`${field} must be in ${bracket}, got ${val}.`);
  }
  return val;
}

function validateHazardPoints(
  field: string,
  points: unknown,
  hazardMode: HazardMode,
  maxVal: number
): void {
  if (!Array.isArray(points)) {
    throw new Error(`${field} must be an array.`);
  }
  for (let i = 0; i < points.length; i++) {
    const hz = points[i];
    if (!hz || typeof hz !== 'object') {
      throw new Error(`${field}[${i}] must be an object with { x, y, intensity }.`);
    }
    const rec = hz as Record<string, unknown>;
    assertFiniteInRange(`${field}[${i}].x`, rec.x, 0, GRID_WIDTH - 1, { integer: true });
    assertFiniteInRange(`${field}[${i}].y`, rec.y, 0, GRID_HEIGHT - 1, { integer: true });
    assertFiniteInRange(`${field}[${i}].intensity`, rec.intensity, 0, maxVal);
    if (hazardMode === 'fire' && (rec.intensity as number) > 1.0) {
      throw new Error(`${field}[${i}].intensity must be in [0, 1] for fire mode.`);
    }
  }
}

export function validateScenario(raw: unknown): ScenarioDefinition {
  if (!raw || typeof raw !== 'object') {
    throw new Error('Scenario JSON must be a non-null object.');
  }
  const obj = raw as Record<string, unknown>;

  const requiredStrings = ['id', 'name', 'subtitle', 'hazardMode'] as const;
  for (const key of requiredStrings) {
    if (typeof obj[key] !== 'string' || (obj[key] as string).trim().length === 0) {
      throw new Error(`Scenario field "${key}" must be a non-empty string.`);
    }
  }
  if (obj.hazardMode !== 'flood' && obj.hazardMode !== 'fire') {
    throw new Error(`Invalid hazardMode "${String(obj.hazardMode)}"; expected "flood" or "fire".`);
  }
  const hazardMode: HazardMode = obj.hazardMode;
  const maxHazard = maxHazardForMode(hazardMode);

  if (obj.width !== GRID_WIDTH || obj.height !== GRID_HEIGHT) {
    throw new Error(
      `Scenario dimensions must be ${GRID_WIDTH}x${GRID_HEIGHT}, got ${String(obj.width)}x${String(obj.height)}.`
    );
  }

  const cellSizeMeters =
    obj.cellSizeMeters === undefined
      ? 0.5
      : assertFiniteInRange('cellSizeMeters', obj.cellSizeMeters, 0, 10, { exclusiveMin: true });

  const tickSeconds =
    obj.tickSeconds === undefined
      ? 0.5
      : assertFiniteInRange('tickSeconds', obj.tickSeconds, 0, 60, { exclusiveMin: true });

  const maxTicks =
    obj.maxTicks === undefined
      ? 280
      : assertFiniteInRange('maxTicks', obj.maxTicks, 1, 10000, { integer: true });

  assertFiniteInRange('defaultAgents', obj.defaultAgents, 50, 400, { integer: true });

  if (!obj.defaultParams || typeof obj.defaultParams !== 'object') {
    throw new Error('Scenario missing defaultParams object.');
  }
  const p = obj.defaultParams as Record<string, unknown>;
  assertFiniteInRange('defaultParams.agentCount', p.agentCount, 50, 400, { integer: true });
  assertFiniteInRange('defaultParams.alpha', p.alpha, 0, 100);
  assertFiniteInRange('defaultParams.beta', p.beta, 0, 100);
  assertFiniteInRange('defaultParams.lambda', p.lambda, 0, 200);
  assertFiniteInRange('defaultParams.mu', p.mu, 0, 100);
  assertFiniteInRange('defaultParams.hCrit', p.hCrit, 0, maxHazard, { exclusiveMin: true });
  assertFiniteInRange('defaultParams.rerouteInterval', p.rerouteInterval, 1, 200, { integer: true });
  assertFiniteInRange('defaultParams.rainRate', p.rainRate, 0, MAX_FLOOD_DEPTH);
  assertFiniteInRange('defaultParams.gamma', p.gamma, 0, 1);
  assertFiniteInRange('defaultParams.windX', p.windX, -1, 1);
  assertFiniteInRange('defaultParams.windY', p.windY, -1, 1);
  assertFiniteInRange('defaultParams.fireSpreadRate', p.fireSpreadRate, 0, 1);

  if (!Array.isArray(obj.layout) || obj.layout.length !== GRID_HEIGHT) {
    throw new Error(`layout must have exactly ${GRID_HEIGHT} rows.`);
  }
  let sinkCount = 0;
  for (let y = 0; y < GRID_HEIGHT; y++) {
    const row = obj.layout[y];
    if (typeof row !== 'string' || row.length !== GRID_WIDTH) {
      throw new Error(`layout[${y}] must be a ${GRID_WIDTH}-character string.`);
    }
    for (let x = 0; x < GRID_WIDTH; x++) {
      const ch = row[x];
      if (!(ch in CHAR_TO_CELL)) {
        throw new Error(`Invalid layout char "${ch}" at (${x}, ${y}).`);
      }
      if (ch === 'E' || ch === 'S') {
        sinkCount++;
      }
    }
  }
  if (sinkCount === 0) {
    throw new Error('Scenario must contain at least one EXIT (E) or SHELTER (S) cell.');
  }

  const validateMatrix = (name: string, mat: unknown) => {
    if (!Array.isArray(mat) || mat.length !== GRID_HEIGHT) {
      throw new Error(`${name} must be a ${GRID_HEIGHT}x${GRID_WIDTH} matrix.`);
    }
    for (let y = 0; y < GRID_HEIGHT; y++) {
      const row = mat[y];
      if (!Array.isArray(row) || row.length !== GRID_WIDTH) {
        throw new Error(`${name}[${y}] must have length ${GRID_WIDTH}.`);
      }
      for (let x = 0; x < GRID_WIDTH; x++) {
        if (typeof row[x] !== 'number' || !Number.isFinite(row[x])) {
          throw new Error(`${name}[${y}][${x}] must be a finite number.`);
        }
      }
    }
  };

  validateMatrix('elevation', obj.elevation);
  validateMatrix('drainageOrFuel', obj.drainageOrFuel);

  validateHazardPoints('initialHazards', obj.initialHazards, hazardMode, maxHazard);

  if (obj.inflowEdges !== undefined) {
    validateHazardPoints('inflowEdges', obj.inflowEdges, hazardMode, maxHazard);
  }

  if (obj.ignitionZones !== undefined) {
    if (!Array.isArray(obj.ignitionZones)) {
      throw new Error('ignitionZones must be an array.');
    }
    for (let i = 0; i < obj.ignitionZones.length; i++) {
      const z = obj.ignitionZones[i];
      if (!z || typeof z !== 'object') {
        throw new Error(`ignitionZones[${i}] must be an object with { x, y }.`);
      }
      const rec = z as Record<string, unknown>;
      assertFiniteInRange(`ignitionZones[${i}].x`, rec.x, 0, GRID_WIDTH - 1, { integer: true });
      assertFiniteInRange(`ignitionZones[${i}].y`, rec.y, 0, GRID_HEIGHT - 1, { integer: true });
    }
  }

  if (obj.scheduledClosures !== undefined) {
    if (!Array.isArray(obj.scheduledClosures)) {
      throw new Error('scheduledClosures must be an array.');
    }
    for (let i = 0; i < obj.scheduledClosures.length; i++) {
      const sc = obj.scheduledClosures[i];
      if (!sc || typeof sc !== 'object') {
        throw new Error(`scheduledClosures[${i}] must be an object with { tick, x, y }.`);
      }
      const rec = sc as Record<string, unknown>;
      assertFiniteInRange(`scheduledClosures[${i}].tick`, rec.tick, 0, 10000, { integer: true });
      assertFiniteInRange(`scheduledClosures[${i}].x`, rec.x, 0, GRID_WIDTH - 1, { integer: true });
      assertFiniteInRange(`scheduledClosures[${i}].y`, rec.y, 0, GRID_HEIGHT - 1, { integer: true });
    }
  }

  return {
    ...(raw as ScenarioDefinition),
    cellSizeMeters,
    tickSeconds,
    maxTicks,
  };
}

export function createGridStateFromScenario(scenario: ScenarioDefinition): GridState {
  const cellType = new Uint8Array(GRID_SIZE);
  const elevation = new Float32Array(GRID_SIZE);
  const drainageOrFuel = new Float32Array(GRID_SIZE);
  const hazard = new Float32Array(GRID_SIZE);
  const hazardNext = new Float32Array(GRID_SIZE);
  const inflowSource = new Float32Array(GRID_SIZE);
  const exitOpen = new Uint8Array(GRID_SIZE);
  const exitGroupId = new Int16Array(GRID_SIZE);
  exitGroupId.fill(-1);

  for (let y = 0; y < GRID_HEIGHT; y++) {
    const row = scenario.layout[y];
    const elevRow = scenario.elevation[y];
    const dfRow = scenario.drainageOrFuel[y];
    for (let x = 0; x < GRID_WIDTH; x++) {
      const idx = y * GRID_WIDTH + x;
      const type = CHAR_TO_CELL[row[x]];
      cellType[idx] = type;
      elevation[idx] = elevRow[x];
      drainageOrFuel[idx] = dfRow[x];
      if (isEvacuationSink(type) || type === CellType.DOOR) {
        exitOpen[idx] = 1;
      }
    }
  }

  // Group contiguous EXIT / SHELTER clusters using shared helper
  groupExitClusters(cellType, exitGroupId);

  for (const h of scenario.initialHazards) {
    if (inBounds(h.x, h.y)) {
      const idx = h.y * GRID_WIDTH + h.x;
      if (cellType[idx] !== CellType.WALL) {
        hazard[idx] = clampHazard(h.intensity, scenario.hazardMode);
      }
    }
  }

  if (scenario.inflowEdges) {
    for (const inf of scenario.inflowEdges) {
      if (inBounds(inf.x, inf.y)) {
        const idx = inf.y * GRID_WIDTH + inf.x;
        if (cellType[idx] !== CellType.WALL) {
          const maxInf = maxHazardForMode(scenario.hazardMode);
          inflowSource[idx] = Math.max(0, Math.min(maxInf, inf.intensity));
          hazard[idx] = Math.max(
            hazard[idx],
            clampHazard(inf.intensity * 2, scenario.hazardMode)
          );
        }
      }
    }
  }

  return {
    width: GRID_WIDTH,
    height: GRID_HEIGHT,
    cellType,
    elevation,
    drainageOrFuel,
    hazard,
    hazardNext,
    inflowSource,
    exitOpen,
    exitGroupId,
    crowdCount: new Uint8Array(GRID_SIZE),
    localDensity: new Float32Array(GRID_SIZE),
    congestionHeat: new Float32Array(GRID_SIZE),
  };
}

export function exportScenarioFromGrid(
  base: ScenarioDefinition,
  grid: GridState,
  params: SimulationParams
): ScenarioDefinition {
  const layout: string[] = [];
  const elevation: number[][] = [];
  const drainageOrFuel: number[][] = [];
  const initialHazards: { x: number; y: number; intensity: number }[] = [];

  for (let y = 0; y < GRID_HEIGHT; y++) {
    let rowChars = '';
    const elevRow: number[] = [];
    const dfRow: number[] = [];
    for (let x = 0; x < GRID_WIDTH; x++) {
      const idx = y * GRID_WIDTH + x;
      rowChars += CELL_TO_CHAR[grid.cellType[idx]] ?? '.';
      elevRow.push(Number(grid.elevation[idx].toFixed(3)));
      dfRow.push(Number(grid.drainageOrFuel[idx].toFixed(4)));
      if (grid.hazard[idx] > 0.05) {
        const clamped = clampHazard(grid.hazard[idx], base.hazardMode);
        initialHazards.push({ x, y, intensity: Number(clamped.toFixed(3)) });
      }
    }
    layout.push(rowChars);
    elevation.push(elevRow);
    drainageOrFuel.push(dfRow);
  }

  return {
    ...base,
    cellSizeMeters: base.cellSizeMeters ?? 0.5,
    tickSeconds: base.tickSeconds ?? 0.5,
    maxTicks: base.maxTicks ?? 280,
    defaultAgents: Math.round(params.agentCount),
    defaultParams: { ...params, agentCount: Math.round(params.agentCount) },
    layout,
    elevation,
    drainageOrFuel,
    initialHazards,
  };
}
