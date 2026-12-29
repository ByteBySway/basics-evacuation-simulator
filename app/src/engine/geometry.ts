import { CellType, GRID_HEIGHT, GRID_SIZE, GRID_WIDTH, HazardMode } from './types.ts';

/**
 * Single shared 8-direction Moore neighborhood used across routing, hazard
 * propagation, crowd movement, exit clustering, map import, and canvas vectors.
 */
export const NEIGHBORS = [
  { dx: -1, dy: -1, distance: Math.SQRT2 },
  { dx: 0, dy: -1, distance: 1 },
  { dx: 1, dy: -1, distance: Math.SQRT2 },
  { dx: -1, dy: 0, distance: 1 },
  { dx: 1, dy: 0, distance: 1 },
  { dx: -1, dy: 1, distance: Math.SQRT2 },
  { dx: 0, dy: 1, distance: 1 },
  { dx: 1, dy: 1, distance: Math.SQRT2 },
] as const;

// Derived directly from NEIGHBORS (single source of truth) for allocation-free hot loops
export const NEIGHBOR_DX = Int8Array.from(NEIGHBORS, (n) => n.dx);
export const NEIGHBOR_DY = Int8Array.from(NEIGHBORS, (n) => n.dy);
export const NEIGHBOR_DIST = Float64Array.from(NEIGHBORS, (n) => n.distance);
export const NEIGHBOR_INV_DIST = Float64Array.from(NEIGHBORS, (n) => 1 / n.distance);

export const MAX_FIRE_INTENSITY = 1.0;
export const MAX_FLOOD_DEPTH = 2.5;

export function inBounds(x: number, y: number, width = GRID_WIDTH, height = GRID_HEIGHT): boolean {
  return x >= 0 && x < width && y >= 0 && y < height;
}

export function isEvacuationSink(type: number): boolean {
  return type === CellType.EXIT || type === CellType.SHELTER;
}

export function clamp01(v: number): number {
  return v <= 0 ? 0 : v >= MAX_FIRE_INTENSITY ? MAX_FIRE_INTENSITY : v;
}

export function clampFloodDepth(v: number): number {
  return v <= 0 ? 0 : v >= MAX_FLOOD_DEPTH ? MAX_FLOOD_DEPTH : v;
}

export function clampHazard(v: number, mode: HazardMode): number {
  return mode === 'flood' ? clampFloodDepth(v) : clamp01(v);
}

export function maxHazardForMode(mode: HazardMode): number {
  return mode === 'flood' ? MAX_FLOOD_DEPTH : MAX_FIRE_INTENSITY;
}

/**
 * Agent diagonal movement restriction (OR rule):
 * Blocks a diagonal step if EITHER orthogonal corner cell is a wall, preventing
 * finite-radius occupants from clipping through wall corners.
 */
export function isDiagonalBlockedForAgent(
  cellType: Uint8Array,
  x: number,
  y: number,
  nx: number,
  ny: number,
  width = GRID_WIDTH
): boolean {
  if (nx === x || ny === y) return false;
  return cellType[y * width + nx] === CellType.WALL || cellType[ny * width + x] === CellType.WALL;
}

/**
 * Hazard diagonal transport restriction (AND rule):
 * Blocks diagonal flood/fire propagation only when BOTH orthogonal corner cells
 * are walls (a sealed diagonal crease). Continuous water and smoke can wrap
 * around a single protruding pillar corner, whereas agents cannot clip through it.
 */
export function isDiagonalBlockedForHazard(
  cellType: Uint8Array,
  x: number,
  y: number,
  nx: number,
  ny: number,
  width = GRID_WIDTH
): boolean {
  if (nx === x || ny === y) return false;
  return cellType[y * width + nx] === CellType.WALL && cellType[ny * width + x] === CellType.WALL;
}

/**
 * Shared cell traversability check for routing and crowd movement.
 * Accounts for grid bounds, walls, closed doors, closed exits/shelters, and
 * optionally critical hazard thresholds. Uses primitive parameters to avoid
 * heap allocations inside Dijkstra/crowd inner loops.
 */
export function isCellTraversable(
  cellType: Uint8Array,
  exitOpen: Uint8Array,
  hazard: Float32Array,
  x: number,
  y: number,
  ignoreClosedAndHazard = false,
  checkHazard = true,
  hCrit = Infinity
): boolean {
  if (!inBounds(x, y)) return false;
  const idx = y * GRID_WIDTH + x;
  const type = cellType[idx];
  if (type === CellType.WALL) return false;

  if (!ignoreClosedAndHazard) {
    if (type === CellType.DOOR && exitOpen[idx] === 0) return false;
    if (isEvacuationSink(type) && exitOpen[idx] === 0) return false;
    if (checkHazard && hazard[idx] >= hCrit) {
      return false;
    }
  }
  return true;
}

/**
 * Shared 8-neighbor connected-component labeling for EXIT and SHELTER cells.
 * Populates groupOfCell with 0-based cluster IDs (-1 for non-sink cells) and
 * returns the list of cell index clusters.
 */
export function groupExitClusters(
  cellType: Uint8Array,
  outGroupId?: Int16Array
): { groupOfCell: Int16Array; clusters: number[][] } {
  const groupOfCell = outGroupId ?? new Int16Array(GRID_SIZE);
  groupOfCell.fill(-1);
  const queue = new Int32Array(GRID_SIZE);
  const clusters: number[][] = [];

  for (let i = 0; i < GRID_SIZE; i++) {
    if (!isEvacuationSink(cellType[i]) || groupOfCell[i] !== -1) continue;
    const gid = clusters.length;
    const members: number[] = [];
    let head = 0;
    let tail = 0;
    queue[tail++] = i;
    groupOfCell[i] = gid;

    while (head < tail) {
      const cur = queue[head++];
      members.push(cur);
      const cx = cur % GRID_WIDTH;
      const cy = (cur - cx) / GRID_WIDTH;
      for (const { dx, dy } of NEIGHBORS) {
        const nx = cx + dx;
        const ny = cy + dy;
        if (!inBounds(nx, ny)) continue;
        const nIdx = ny * GRID_WIDTH + nx;
        if (isEvacuationSink(cellType[nIdx]) && groupOfCell[nIdx] === -1) {
          groupOfCell[nIdx] = gid;
          queue[tail++] = nIdx;
        }
      }
    }
    clusters.push(members);
  }

  return { groupOfCell, clusters };
}
