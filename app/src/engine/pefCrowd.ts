import {
  Agent,
  CellType,
  DensityNormalization,
  GRID_HEIGHT,
  GRID_WIDTH,
  GridState,
  RoutingMode,
  SimulationParams,
} from './types.ts';
import { SeededRNG } from './prng.ts';
import {
  NEIGHBORS,
  NEIGHBOR_DIST,
  NEIGHBOR_DX,
  NEIGHBOR_DY,
  isCellTraversable,
  isDiagonalBlockedForAgent,
  isEvacuationSink,
} from './geometry.ts';

/**
 * Recomputes grid.crowdCount and 3x3 smoothed density rho(i,j,t) in agents/m^2.
 * Under 'walkable_only' (default in v1.3.0), divides by the area of walkable cells in the
 * 3x3 neighborhood so wall cells do not dilute crowding next to doorway walls or borders.
 * Under 'fixed_3x3' (v1.2.0 legacy), divides unconditionally by 9 * cellSizeMeters^2 (2.25 m^2).
 */
export function updateCrowdDensity(
  grid: GridState,
  agents: Agent[],
  cellSizeMeters = 0.5,
  normalization: DensityNormalization = 'walkable_only'
): number {
  const { cellType, crowdCount, localDensity, congestionHeat } = grid;
  crowdCount.fill(0);

  for (let i = 0; i < agents.length; i++) {
    const a = agents[i];
    if (a.status !== 'active') continue;
    const idx = a.y * GRID_WIDTH + a.x;
    crowdCount[idx]++;
    congestionHeat[idx] = Math.min(1, congestionHeat[idx] + 0.015);
  }

  const cellAreaM2 = cellSizeMeters * cellSizeMeters;
  const fixedAreaM2 = 9 * cellAreaM2;
  let peakDensity = 0;
  for (let y = 0; y < GRID_HEIGHT; y++) {
    for (let x = 0; x < GRID_WIDTH; x++) {
      const idx = y * GRID_WIDTH + x;
      if (cellType[idx] === CellType.WALL) {
        localDensity[idx] = 0;
        continue;
      }

      let agentSum = 0;
      let walkableCells = 0;
      for (let dy = -1; dy <= 1; dy++) {
        const ny = y + dy;
        if (ny < 0 || ny >= GRID_HEIGHT) continue;
        const nRow = ny * GRID_WIDTH;
        for (let dx = -1; dx <= 1; dx++) {
          const nx = x + dx;
          if (nx < 0 || nx >= GRID_WIDTH) continue;
          const nIdx = nRow + nx;
          if (cellType[nIdx] !== CellType.WALL) {
            agentSum += crowdCount[nIdx];
            walkableCells++;
          }
        }
      }

      const denomM2 =
        normalization === 'walkable_only' ? walkableCells * cellAreaM2 : fixedAreaM2;
      const rho = denomM2 > 0 ? agentSum / denomM2 : 0;
      localDensity[idx] = rho;
      if (crowdCount[idx] > 0 && rho > peakDensity) {
        peakDensity = rho;
      }
    }
  }

  return peakDensity;
}

/**
 * Composite Potential Energy Field (inspired by MDPI Buildings 12(6):718):
 *   Phi(i,j,t) = Phi_exit(i,j,t) + alpha * Phi_hazard(i,j,t) + beta * Phi_crowd(i,j,t)
 *
 * Both Static Baseline and Dynamic modes share identical alpha and beta local repulsion
 * so comparisons isolate periodic dynamic routing cleanly.
 */
export function computeCompositePotential(
  grid: GridState,
  exitDistField: Float32Array,
  params: SimulationParams,
  outPhi: Float32Array,
  routingMode: RoutingMode
): void {
  const { cellType, hazard, localDensity, exitOpen } = grid;
  const alpha = params.alpha;
  const beta = params.beta;
  const hCrit = params.hCrit;

  for (let y = 0; y < GRID_HEIGHT; y++) {
    const row = y * GRID_WIDTH;
    for (let x = 0; x < GRID_WIDTH; x++) {
      const idx = row + x;
      const type = cellType[idx];

      if (type === CellType.WALL) {
        outPhi[idx] = Infinity;
        continue;
      }
      const policy = params.routingPolicy ?? (routingMode === 'dynamic' ? 'dynamic' : 'legacy_static');
      if (policy !== 'legacy_static' && isEvacuationSink(type) && exitOpen[idx] === 0) {
        outPhi[idx] = Infinity;
        continue;
      }

      const h = hazard[idx];
      if (h >= hCrit) {
        outPhi[idx] = Infinity;
        continue;
      }

      const phiExit = exitDistField[idx];
      if (!Number.isFinite(phiExit)) {
        outPhi[idx] = Infinity;
        continue;
      }

      // Include immediate 1-cell hazard buffer so agents avoid brushing lethal edges
      let maxNeighborH = 0;
      for (let n = 0; n < NEIGHBORS.length; n++) {
        const nx = x + NEIGHBOR_DX[n];
        const ny = y + NEIGHBOR_DY[n];
        if (nx < 0 || nx >= GRID_WIDTH || ny < 0 || ny >= GRID_HEIGHT) continue;
        const nh = hazard[ny * GRID_WIDTH + nx];
        if (nh > maxNeighborH) maxNeighborH = nh;
      }

      const phiHazard = h + 0.25 * maxNeighborH;
      const phiCrowd = localDensity[idx];

      outPhi[idx] = phiExit + alpha * phiHazard + beta * phiCrowd;
    }
  }
}

/** Evaluates a single cell's Composite Potential safely on demand. */
export function evaluateCellPotential(
  phiExit: number,
  phiHazard: number,
  phiCrowd: number,
  alpha: number,
  beta: number
): number {
  if (!Number.isFinite(phiExit)) return Infinity;
  return phiExit + alpha * phiHazard + beta * phiCrowd;
}

/**
 * 8-Directional Crowd Mobility Stepper.
 *
 * Agents evaluate all 8 Moore directions using shared NEIGHBORS, isCellTraversable,
 * and isDiagonalBlockedForAgent (OR rule) with sqrt(2) diagonal step scaling via moveBudget.
 */
const exitCreditByGrid = new WeakMap<object, Float32Array>();

export function stepCrowdAgents(
  grid: GridState,
  agents: Agent[],
  phiField: Float32Array,
  params: SimulationParams,
  routingMode: RoutingMode,
  tick: number,
  rng: SeededRNG,
  orderBuffer: Int32Array,
  cellSizeMeters = 0.5,
  tickSeconds = 0.5
): { evacuatedThisTick: number; trappedThisTick: number; meanHazard: number; congestedCount: number } {
  const { cellType, crowdCount, hazard, exitOpen, localDensity } = grid;
  const hCrit = params.hCrit;
  const count = agents.length;
  const maxGridDensity = 1 / (cellSizeMeters * cellSizeMeters);
  const congestionCutoff = 0.44 * maxGridDensity;

  // Optional exit throughput cap (remainder-preserving token bucket):
  // Each open sink cell starts initialized with 1.0 credit (allowing one immediate entry per
  // open sink cell at the start of evacuation before throttling begins) and accrues fractional
  // credit at (exitSpecificFlowPsPerM [p/s/m] x nominal cell width [m] x tickSeconds [s]).
  // Note: this uses nominal grid cell width (clear width = n_cells * s), NOT SFPE effective
  // width (which subtracts doorway boundary layers); it is a grid-width approximation.
  // Capping at 1 + min(perTick, 0.9999) preserves fractional remainders across ticks so the
  // steady-state flow matches flowCap while keeping at most one admission per cell per tick (< 2.0).
  const flowCap = params.exitSpecificFlowPsPerM ?? 0;
  let exitCredit: Float32Array | null = null;
  if (flowCap > 0) {
    exitCredit = exitCreditByGrid.get(grid) ?? null;
    if (!exitCredit) {
      exitCredit = new Float32Array(cellType.length);
      exitCredit.fill(1);
      exitCreditByGrid.set(grid, exitCredit);
    }
    const perTick = flowCap * cellSizeMeters * tickSeconds;
    const creditCap = 1 + Math.min(perTick, 0.9999);
    for (let i = 0; i < cellType.length; i++) {
      if (isEvacuationSink(cellType[i]) && exitOpen[i] === 1) {
        exitCredit[i] = Math.min(creditCap, exitCredit[i] + perTick);
      }
    }
  }

  for (let i = 0; i < count; i++) {
    orderBuffer[i] = i;
  }
  rng.shuffleInt32(orderBuffer, count);

  let evacuatedThisTick = 0;
  let trappedThisTick = 0;
  let hazardSum = 0;
  let activeForMean = 0;
  let congestedCount = 0;

  for (let k = 0; k < count; k++) {
    const a = agents[orderBuffer[k]];
    if (a.status !== 'active') continue;

    const curIdx = a.y * GRID_WIDTH + a.x;
    const curHazard = hazard[curIdx];
    hazardSum += curHazard;
    activeForMean++;

    // Reaction delay heterogeneity
    if (a.reactionDelay > 0) {
      a.reactionDelay--;
      a.congested = false;
      continue;
    }

    // Agent already standing on an open, non-lethal evacuation sink evacuates immediately
    if (isEvacuationSink(cellType[curIdx]) && exitOpen[curIdx] === 1 && curHazard < hCrit) {
      a.status = 'evacuated';
      a.evacuatedAtTick = tick;
      a.congested = false;
      crowdCount[curIdx] = Math.max(0, crowdCount[curIdx] - 1);
      evacuatedThisTick++;
      continue;
    }

    // Emergency escape branch when overtaken by lethal hazard (h >= hCrit)
    if (curHazard >= hCrit) {
      let escapeIdx = -1;
      let escapeHazard = curHazard;
      let escapePhi = Infinity;
      let escapeDist = 1;

      for (let n = 0; n < NEIGHBORS.length; n++) {
        const dx = NEIGHBOR_DX[n];
        const dy = NEIGHBOR_DY[n];
        const nx = a.x + dx;
        const ny = a.y + dy;
        // Enforce bounds, walls, closed doors, closed exits/shelters, and diagonal corners
        if (!isCellTraversable(cellType, exitOpen, hazard, nx, ny, false, false)) {
          continue;
        }
        if (dx !== 0 && dy !== 0 && isDiagonalBlockedForAgent(cellType, a.x, a.y, nx, ny)) continue;

        const nIdx = ny * GRID_WIDTH + nx;
        const isOpenSink = isEvacuationSink(cellType[nIdx]) && exitOpen[nIdx] === 1;
        if (isOpenSink && exitCredit && exitCredit[nIdx] < 1) continue;
        const canEnter = crowdCount[nIdx] === 0 || isOpenSink;
        if (!canEnter) continue;

        const nh = hazard[nIdx];
        const nPhi = phiField[nIdx];
        if (nh < escapeHazard - 0.02 || (nh < hCrit && nPhi < escapePhi)) {
          escapeHazard = nh;
          escapePhi = nPhi;
          escapeIdx = nIdx;
          escapeDist = NEIGHBOR_DIST[n];
        }
      }

      if (escapeIdx !== -1) {
        const nx = escapeIdx % GRID_WIDTH;
        const ny = (escapeIdx - nx) / GRID_WIDTH;
        crowdCount[curIdx] = Math.max(0, crowdCount[curIdx] - 1);
        a.prevX = a.x;
        a.prevY = a.y;
        a.x = nx;
        a.y = ny;
        a.lastStepTick = tick;
        a.moveBudget = Math.max(-0.5, a.moveBudget - escapeDist);
        if (isEvacuationSink(cellType[escapeIdx]) && exitOpen[escapeIdx] === 1 && hazard[escapeIdx] < hCrit) {
          if (exitCredit) exitCredit[escapeIdx] -= 1;
          a.status = 'evacuated';
          a.evacuatedAtTick = tick;
          a.congested = false;
          evacuatedThisTick++;
        } else {
          crowdCount[escapeIdx]++;
          a.congested = true;
          congestedCount++;
        }
        continue;
      }

      // Completely surrounded by lethal hazard, closed exits/doors, walls, or crowd
      if (curHazard >= Math.min(0.95, hCrit + 0.12) || tick - a.lastStepTick >= 8) {
        a.status = 'trapped';
        a.congested = true;
        congestedCount++;
        crowdCount[curIdx] = Math.max(0, crowdCount[curIdx] - 1);
        trappedThisTick++;
        continue;
      }
      a.congested = true;
      congestedCount++;
      continue;
    }

    // Smoke intensity [0,1] or flood depth (m) slows walking speed linearly down to 30%
    const effectiveSpeed = a.speed * Math.max(0.3, 1 - 0.65 * curHazard);
    a.moveBudget += effectiveSpeed;

    if (a.moveBudget < 1.0) {
      a.congested = localDensity[curIdx] >= congestionCutoff;
      if (a.congested) congestedCount++;
      continue;
    }

    const curPhi = phiField[curIdx];
    const hasFiniteCurPhi = Number.isFinite(curPhi);
    let bestIdx = -1;
    // Rank neighbors by steepest potential descent per unit step distance (curPhi - nPhi) / stepDist
    // so equal-nPhi diagonal zig-zags (costing sqrt(2) budget) never undercut straight 1.0 cardinal steps.
    let bestScore = hasFiniteCurPhi ? -0.01 : -Infinity;
    let bestStepDist = 1;
    let blockedBetterNeighbor = false;

    for (let n = 0; n < NEIGHBORS.length; n++) {
      const dx = NEIGHBOR_DX[n];
      const dy = NEIGHBOR_DY[n];
      const nx = a.x + dx;
      const ny = a.y + dy;
      if (!isCellTraversable(cellType, exitOpen, hazard, nx, ny, false, true, hCrit)) continue;
      if (dx !== 0 && dy !== 0 && isDiagonalBlockedForAgent(cellType, a.x, a.y, nx, ny)) continue;

      const nIdx = ny * GRID_WIDTH + nx;
      const nPhi = phiField[nIdx];
      if (!Number.isFinite(nPhi)) continue;

      const stepDist = NEIGHBOR_DIST[n];
      const slopeGain = hasFiniteCurPhi ? (curPhi - nPhi) / stepDist : -nPhi;

      if (crowdCount[nIdx] > 0) {
        if (hasFiniteCurPhi ? nPhi < curPhi : true) {
          blockedBetterNeighbor = true;
        }
        continue;
      }

      if (exitCredit && isEvacuationSink(cellType[nIdx]) && exitOpen[nIdx] === 1 && exitCredit[nIdx] < 1) {
        // Exit throughput cap: no entry credit yet, agent queues at the door
        blockedBetterNeighbor = true;
        continue;
      }

      // Small deterministic jitter avoids directional tie bias on symmetric corridors
      const jitter = (rng.next() - 0.5) * 0.02;
      // Mild hysteresis discourages immediate 2-cell back-and-forth oscillation
      const backPenalty = nx === a.prevX && ny === a.prevY ? 0.22 : 0;
      const candidateGain = slopeGain + jitter - backPenalty;

      if (candidateGain > bestScore) {
        bestScore = candidateGain;
        bestIdx = nIdx;
        bestStepDist = stepDist;
      }
    }

    if (bestIdx !== -1) {
      const nx = bestIdx % GRID_WIDTH;
      const ny = (bestIdx - nx) / GRID_WIDTH;
      crowdCount[curIdx] = Math.max(0, crowdCount[curIdx] - 1);
      a.prevX = a.x;
      a.prevY = a.y;
      a.x = nx;
      a.y = ny;
      a.moveBudget -= bestStepDist;
      a.lastStepTick = tick;
      a.congested = localDensity[bestIdx] >= congestionCutoff;

      if (isEvacuationSink(cellType[bestIdx]) && exitOpen[bestIdx] === 1) {
        if (exitCredit) exitCredit[bestIdx] -= 1;
        a.status = 'evacuated';
        a.evacuatedAtTick = tick;
        a.congested = false;
        evacuatedThisTick++;
      } else {
        crowdCount[bestIdx]++;
        if (a.congested) congestedCount++;
      }
    } else {
      a.congested = blockedBetterNeighbor || localDensity[curIdx] >= congestionCutoff;
      if (
        routingMode === 'static' &&
        !Number.isFinite(curPhi) &&
        tick - a.lastStepTick > 25
      ) {
        a.congested = true;
      }
      if (a.congested) congestedCount++;
    }
  }

  return {
    evacuatedThisTick,
    trappedThisTick,
    meanHazard: activeForMean > 0 ? hazardSum / activeForMean : 0,
    congestedCount,
  };
}
