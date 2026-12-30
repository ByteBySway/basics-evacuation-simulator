import {
  CellType,
  GRID_HEIGHT,
  GRID_SIZE,
  GRID_WIDTH,
  GridState,
  HazardMode,
  SimulationParams,
} from './types.ts';
import {
  MAX_FIRE_INTENSITY,
  MAX_FLOOD_DEPTH,
  NEIGHBORS,
  NEIGHBOR_DX,
  NEIGHBOR_DY,
  NEIGHBOR_INV_DIST,
  clamp01,
  clampFloodDepth,
  inBounds,
  isDiagonalBlockedForHazard,
  isEvacuationSink,
} from './geometry.ts';

export { MAX_FIRE_INTENSITY, MAX_FLOOD_DEPTH, clamp01, clampFloodDepth };

/**
 * Explicit water-balance accounting for a single stepFloodCA() call (units: meters summed over grid cells).
 * Exact mass conservation (massAfter - massBefore == 0) holds ONLY when rainAdded == 0,
 * inflowAdded == 0, drainRemoved == 0, clippedOverCap == 0, and clampedBelowZero == 0.
 */
export interface FloodMassAccounting {
  massBefore: number;
  massAfter: number;
  rainAdded: number;
  inflowAdded: number;
  drainRemoved: number;
  clippedOverCap: number;
  clampedBelowZero: number;
  outflowCapped: number;
}

/**
 * Hazard Update: Flood Cellular Automaton (inspired by CA-DERO surface runoff formulation)
 *
 * Updates water depth h(i,j,t) in meters [0, MAX_FLOOD_DEPTH = 2.5 m] across the
 * 8-neighbor Moore neighborhood using discrete hydraulic-head gradient flux (z + h),
 * uniform rainfall R (m/tick), cell inflowSource (m/tick), and drainage d(i,j) (m/tick).
 *
 * Diagonal wall rule: uses isDiagonalBlockedForHazard (AND rule), blocking transport
 * only through a sealed diagonal wall crease so water can wrap around a single pillar corner.
 *
 * Conservation scope: Under zero rainfall, zero inflow, zero drainage, and depths
 * strictly within [0, MAX_FLOOD_DEPTH], symmetric pairwise exchange conserves total
 * water depth up to floating-point rounding. If depth exceeds MAX_FLOOD_DEPTH (2.5 m),
 * excess water is clipped and recorded in accounting.clippedOverCap; if drainage exceeds
 * available depth, the deficit is recorded in accounting.clampedBelowZero.
 */
export function stepFloodCA(
  grid: GridState,
  params: SimulationParams,
  accounting?: FloodMassAccounting
): void {
  const { cellType, elevation, drainageOrFuel, hazard, hazardNext, inflowSource } = grid;
  const R = params.rainRate;
  const gamma = params.gamma;

  if (accounting) {
    accounting.massBefore = 0;
    accounting.massAfter = 0;
    accounting.rainAdded = 0;
    accounting.inflowAdded = 0;
    accounting.drainRemoved = 0;
    accounting.clippedOverCap = 0;
    accounting.clampedBelowZero = 0;
    accounting.outflowCapped = 0;
  }

  for (let y = 0; y < GRID_HEIGHT; y++) {
    const rowOffset = y * GRID_WIDTH;
    for (let x = 0; x < GRID_WIDTH; x++) {
      const idx = rowOffset + x;
      if (cellType[idx] === CellType.WALL) {
        hazardNext[idx] = 0;
        continue;
      }

      const hCur = hazard[idx];
      if (accounting) accounting.massBefore += hCur;
      const headCur = elevation[idx] + hCur;
      let inflow = 0;
      let outflowDemand = 0;

      for (let n = 0; n < NEIGHBORS.length; n++) {
        const dx = NEIGHBOR_DX[n];
        const dy = NEIGHBOR_DY[n];
        const nx = x + dx;
        const ny = y + dy;
        if (nx < 0 || nx >= GRID_WIDTH || ny < 0 || ny >= GRID_HEIGHT) continue;
        const nIdx = ny * GRID_WIDTH + nx;
        if (cellType[nIdx] === CellType.WALL) continue;
        if (dx !== 0 && dy !== 0 && isDiagonalBlockedForHazard(cellType, x, y, nx, ny)) continue;

        const invDist = NEIGHBOR_INV_DIST[n];
        const hN = hazard[nIdx];
        const headN = elevation[nIdx] + hN;
        const diff = headN - headCur;

        if (diff > 0 && hN > 0) {
          const transfer = Math.min(hN * 0.125, gamma * diff * invDist);
          inflow += transfer;
        } else if (diff < 0 && hCur > 0) {
          const transferOut = Math.min(hCur * 0.125, gamma * -diff * invDist);
          outflowDemand += transferOut;
        }
      }

      let actualOutflow = outflowDemand;
      if (outflowDemand > hCur && outflowDemand > 0) {
        if (accounting) accounting.outflowCapped += outflowDemand - hCur;
        actualOutflow = hCur;
      }

      const source = inflowSource[idx];
      const drain = drainageOrFuel[idx];
      const rawNext = hCur + R + source - drain + inflow - actualOutflow;
      const clampedNext = clampFloodDepth(rawNext);
      hazardNext[idx] = clampedNext;

      if (accounting) {
        accounting.rainAdded += R;
        accounting.inflowAdded += source;
        accounting.drainRemoved += drain;
        if (rawNext > MAX_FLOOD_DEPTH) {
          accounting.clippedOverCap += rawNext - MAX_FLOOD_DEPTH;
        } else if (rawNext < 0) {
          accounting.clampedBelowZero += -rawNext;
        }
        accounting.massAfter += clampedNext;
      }
    }
  }

  hazard.set(hazardNext);
}

/**
 * Hazard Update: Fire & Smoke Cellular Automaton - adapted from Weinhouse & Augustin
 * (2025, arXiv:2510.09708) for persistent indoor heat/smoke without mid-evacuation burnout.
 *
 * Units: dimensionless intensity h(i,j,t) in [0, 1].
 * Diagonal wall rule: uses isDiagonalBlockedForHazard (AND rule) so smoke/heat can
 * wrap around a single protruding pillar corner while remaining blocked by sealed creases.
 * Slope term: (elevCur - elevN) / distance has units of m/cell; coefficient 0.35 has
 * implied units of cell/m to keep slopeFactor dimensionless.
 */
export function stepFireCA(grid: GridState, params: SimulationParams): void {
  const { cellType, elevation, drainageOrFuel, hazard, hazardNext, inflowSource } = grid;
  const { windX, windY, fireSpreadRate } = params;

  // Precompute per-direction wind factor once per tick instead of 19,200 Math.exp calls
  const windFactorTable = [0, 0, 0, 0, 0, 0, 0, 0];
  for (let n = 0; n < NEIGHBORS.length; n++) {
    const invDist = NEIGHBOR_INV_DIST[n];
    const ux = -NEIGHBOR_DX[n] * invDist;
    const uy = -NEIGHBOR_DY[n] * invDist;
    windFactorTable[n] = Math.exp(0.85 * (windX * ux + windY * uy));
  }

  for (let y = 0; y < GRID_HEIGHT; y++) {
    const rowOffset = y * GRID_WIDTH;
    for (let x = 0; x < GRID_WIDTH; x++) {
      const idx = rowOffset + x;
      if (cellType[idx] === CellType.WALL) {
        hazardNext[idx] = 0;
        continue;
      }

      const hCur = hazard[idx];
      const fuel = drainageOrFuel[idx];
      const elevCur = elevation[idx];

      let heatFlux = 0;
      for (let n = 0; n < NEIGHBORS.length; n++) {
        const dx = NEIGHBOR_DX[n];
        const dy = NEIGHBOR_DY[n];
        const nx = x + dx;
        const ny = y + dy;
        if (nx < 0 || nx >= GRID_WIDTH || ny < 0 || ny >= GRID_HEIGHT) continue;
        const nIdx = ny * GRID_WIDTH + nx;
        const hN = hazard[nIdx];
        if (hN <= 0.12) continue;
        if (cellType[nIdx] === CellType.WALL) continue;
        if (dx !== 0 && dy !== 0 && isDiagonalBlockedForHazard(cellType, x, y, nx, ny)) continue;

        const invDist = NEIGHBOR_INV_DIST[n];
        const slope = (elevCur - elevation[nIdx]) * invDist;
        const slopeFactor = Math.max(0.55, Math.min(1.85, 1 + 0.35 * slope));

        heatFlux += hN * windFactorTable[n] * slopeFactor * invDist;
      }

      const effectiveFuel = Math.max(0.05, fuel);
      const selfGrowth = hCur > 0.08 ? 0.085 * effectiveFuel * (1 - hCur) : 0;
      const spreadGrowth = fireSpreadRate * effectiveFuel * heatFlux;
      const sourceBoost = inflowSource[idx];

      hazardNext[idx] = clamp01(hCur + selfGrowth + spreadGrowth + sourceBoost);
    }
  }

  hazard.set(hazardNext);
}

/** Runs the active hazard cellular automaton for one tick. */
export function stepHazardCA(
  grid: GridState,
  mode: HazardMode,
  params: SimulationParams,
  floodAccounting?: FloodMassAccounting
): void {
  if (mode === 'flood') {
    stepFloodCA(grid, params, floodAccounting);
  } else {
    stepFireCA(grid, params);
  }
}

/**
 * Interactive override: Tapping/dragging injects h = 1.0 (1.0 m in flood mode,
 * 1.0 dimensionless intensity in fire mode) without lowering cells already > 1.0 m,
 * and plants a persistent source at the brush center.
 */
export function injectHazardAt(
  grid: GridState,
  cx: number,
  cy: number,
  mode: HazardMode,
  radius = 1
): boolean {
  let changed = false;
  for (let dy = -radius; dy <= radius; dy++) {
    for (let dx = -radius; dx <= radius; dx++) {
      if (dx * dx + dy * dy > radius * radius + 0.5) continue;
      const x = cx + dx;
      const y = cy + dy;
      if (!inBounds(x, y)) continue;
      const idx = y * GRID_WIDTH + x;
      if (grid.cellType[idx] === CellType.WALL) continue;

      if (grid.hazard[idx] < 1.0) {
        grid.hazard[idx] = 1.0;
        changed = true;
      }
      if (dx === 0 && dy === 0) {
        grid.inflowSource[idx] = Math.max(
          grid.inflowSource[idx],
          mode === 'flood' ? 0.18 : 0.12
        );
        if (mode === 'fire') {
          grid.drainageOrFuel[idx] = Math.max(grid.drainageOrFuel[idx], 0.75);
        }
        changed = true;
      }
    }
  }
  return changed;
}

function resolveExitOrDoorTarget(grid: GridState, cx: number, cy: number): number {
  if (!inBounds(cx, cy)) return -1;
  const idx = cy * GRID_WIDTH + cx;
  if (isEvacuationSink(grid.cellType[idx]) || grid.cellType[idx] === CellType.DOOR) {
    return idx;
  }
  for (const { dx, dy } of NEIGHBORS) {
    const nx = cx + dx;
    const ny = cy + dy;
    if (!inBounds(nx, ny)) continue;
    const nIdx = ny * GRID_WIDTH + nx;
    if (isEvacuationSink(grid.cellType[nIdx])) {
      return nIdx;
    }
  }
  return -1;
}

function applyExitOrDoorClusterState(grid: GridState, targetIdx: number, newOpen: 0 | 1): void {
  const groupId = grid.exitGroupId[targetIdx];
  if (groupId >= 0) {
    for (let i = 0; i < GRID_SIZE; i++) {
      if (grid.exitGroupId[i] === groupId) {
        grid.exitOpen[i] = newOpen;
      }
    }
  } else {
    grid.exitOpen[targetIdx] = newOpen;
  }
}

/**
 * Deterministically sets an EXIT, SHELTER, or DOOR (and its contiguous exit cluster)
 * open or closed. Returns true only when at least one cell changed state.
 */
export function setExitOrDoorOpen(
  grid: GridState,
  cx: number,
  cy: number,
  open: boolean
): boolean {
  const targetIdx = resolveExitOrDoorTarget(grid, cx, cy);
  if (targetIdx === -1) return false;
  const newOpen: 0 | 1 = open ? 1 : 0;
  if (grid.exitOpen[targetIdx] === newOpen) return false;
  applyExitOrDoorClusterState(grid, targetIdx, newOpen);
  return true;
}

/**
 * Interactive override: Tapping any EXIT or SHELTER cell closes or reopens the entire
 * contiguous exit/shelter cluster immediately. Returns new open state or null if not an exit/door.
 */
export function toggleExitAt(grid: GridState, cx: number, cy: number): boolean | null {
  const targetIdx = resolveExitOrDoorTarget(grid, cx, cy);
  if (targetIdx === -1) return null;

  const newOpen: 0 | 1 = grid.exitOpen[targetIdx] === 1 ? 0 : 1;
  applyExitOrDoorClusterState(grid, targetIdx, newOpen);
  return newOpen === 1;
}

export function countOpenExitCells(grid: GridState): number {
  let count = 0;
  for (let i = 0; i < GRID_SIZE; i++) {
    if (isEvacuationSink(grid.cellType[i]) && grid.exitOpen[i] === 1) {
      count++;
    }
  }
  return count;
}
