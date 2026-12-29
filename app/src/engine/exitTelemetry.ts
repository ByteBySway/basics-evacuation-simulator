import { SimulationInstance } from './simulation.ts';
import { CellType, GRID_HEIGHT, GRID_SIZE, GRID_WIDTH } from './types.ts';
import { NEIGHBORS, groupExitClusters, inBounds } from './geometry.ts';

export type ExitZoneStatus = 'CLEAR' | 'HAZARD' | 'LOCKED';

export interface ExitZoneSummary {
  id: number;
  label: string;
  sinkType: 'EXIT' | 'SHELTER';
  centroidX: number;
  centroidY: number;
  cellCount: number;
  openCells: number;
  maxHazard: number;
  evacuatedCount: number;
  evacuatedSharePct: number;
  status: ExitZoneStatus;
}

function quadrantLabel(cx: number, cy: number, isShelter: boolean): string {
  const horiz = cx < GRID_WIDTH * 0.33 ? 'W' : cx > GRID_WIDTH * 0.67 ? 'E' : '';
  const vert = cy < GRID_HEIGHT * 0.33 ? 'N' : cy > GRID_HEIGHT * 0.67 ? 'S' : '';
  const dir = vert + horiz || 'Central';
  return `${dir} ${isShelter ? 'Shelter' : 'Exit'}`;
}

/**
 * Computes live per-exit/shelter evacuation distribution, open gate status,
 * and hazard compromise state without modifying simulation state.
 */
export function summarizeExitLoad(sim: SimulationInstance): ExitZoneSummary[] {
  const { cellType, exitOpen, hazard } = sim.grid;
  const hCrit = sim.params.hCrit;

  const { groupOfCell, clusters } = groupExitClusters(cellType);

  const counts = new Int32Array(clusters.length);
  let totalEvac = 0;
  for (const agent of sim.agents) {
    if (agent.status !== 'evacuated') continue;
    const idx = agent.y * GRID_WIDTH + agent.x;
    const gid = groupOfCell[idx];
    if (gid >= 0) {
      counts[gid]++;
      totalEvac++;
    }
  }

  const summaries: ExitZoneSummary[] = clusters.map((members, gid) => {
    let sumX = 0;
    let sumY = 0;
    let openCells = 0;
    let maxHazard = 0;
    let shelterCells = 0;

    for (const idx of members) {
      const cx = idx % GRID_WIDTH;
      const cy = (idx - cx) / GRID_WIDTH;
      sumX += cx;
      sumY += cy;
      if (cellType[idx] === CellType.SHELTER) shelterCells++;
      if (exitOpen[idx] === 1) openCells++;
      maxHazard = Math.max(maxHazard, hazard[idx]);

      for (const { dx, dy } of NEIGHBORS) {
        const nx = cx + dx;
        const ny = cy + dy;
        if (!inBounds(nx, ny)) continue;
        const nIdx = ny * GRID_WIDTH + nx;
        if (cellType[nIdx] !== CellType.WALL) {
          maxHazard = Math.max(maxHazard, hazard[nIdx]);
        }
      }
    }

    const centroidX = Math.round(sumX / members.length);
    const centroidY = Math.round(sumY / members.length);
    const isShelter = shelterCells > members.length / 2;
    const status: ExitZoneStatus =
      openCells === 0 ? 'LOCKED' : maxHazard >= hCrit * 0.8 ? 'HAZARD' : 'CLEAR';

    return {
      id: gid + 1,
      label: quadrantLabel(centroidX, centroidY, isShelter),
      sinkType: isShelter ? 'SHELTER' : 'EXIT',
      centroidX,
      centroidY,
      cellCount: members.length,
      openCells,
      maxHazard,
      evacuatedCount: counts[gid],
      evacuatedSharePct: totalEvac > 0 ? (counts[gid] / totalEvac) * 100 : 0,
      status,
    };
  });

  // Sort deterministically by grid y then x
  return summaries.sort((a, b) => a.centroidY - b.centroidY || a.centroidX - b.centroidX);
}

/**
 * Generates a deterministic JSON telemetry & sensor-state snapshot packet suitable
 * for audit logging or downstream signage relays.
 */
export function buildSensorSnapshotJson(
  dynamicSim: SimulationInstance,
  staticSim?: SimulationInstance | null
): string {
  const tickSec = dynamicSim.scenario.tickSeconds ?? 0.5;
  const hThresh = dynamicSim.params.hCrit * 0.85;
  const activeAlerts: { x: number; y: number; h: number }[] = [];

  for (let i = 0; i < GRID_SIZE; i++) {
    if (
      dynamicSim.grid.cellType[i] !== CellType.WALL &&
      dynamicSim.grid.hazard[i] >= hThresh
    ) {
      const x = i % GRID_WIDTH;
      const y = (i - x) / GRID_WIDTH;
      activeAlerts.push({ x, y, h: Number(dynamicSim.grid.hazard[i].toFixed(3)) });
    }
  }

  const exitZones = summarizeExitLoad(dynamicSim).map((z) => ({
    ...z,
    maxHazard: Number(z.maxHazard.toFixed(3)),
    evacuatedSharePct: Number(z.evacuatedSharePct.toFixed(1)),
  }));

  const payload = {
    schema: 'basics-edge-telemetry-v1',
    scenarioId: dynamicSim.scenario.id,
    scenarioName: dynamicSim.scenario.name,
    hazardMode: dynamicSim.scenario.hazardMode,
    hazardUnits: dynamicSim.scenario.hazardMode === 'flood' ? 'meters' : 'normalized_intensity_0_1',
    tick: dynamicSim.tick,
    maxTicks: dynamicSim.maxTicks,
    completionStatus: dynamicSim.completionStatus,
    timeSeconds: Number((dynamicSim.tick * tickSec).toFixed(2)),
    dynamicTelemetry: {
      safeEvacRatePct: Number(dynamicSim.lastTelemetry.evacuationRatePct.toFixed(2)),
      evacuatedCount: dynamicSim.lastTelemetry.evacuatedCount,
      trappedCount: dynamicSim.lastTelemetry.trappedCount,
      activeCount: dynamicSim.lastTelemetry.activeCount,
      congestedAgentTicksPerAgent: Number(
        dynamicSim.lastTelemetry.congestedAgentTicksPerAgent.toFixed(2)
      ),
      stage1Ms: Number(dynamicSim.lastTelemetry.stage1Ms.toFixed(3)),
      stage2Ms: Number(dynamicSim.lastTelemetry.stage2Ms.toFixed(3)),
      stage3Ms: Number(dynamicSim.lastTelemetry.stage3Ms.toFixed(3)),
    },
    staticBaselineComparison: staticSim
      ? {
          safeEvacRatePct: Number(staticSim.lastTelemetry.evacuationRatePct.toFixed(2)),
          trappedCount: staticSim.lastTelemetry.trappedCount,
          activeCount: staticSim.lastTelemetry.activeCount,
          completionStatus: staticSim.completionStatus,
        }
      : null,
    exitZones,
    criticalHazardCellsCount: activeAlerts.length,
    criticalHazardSample: activeAlerts.slice(0, 40),
  };

  return JSON.stringify(payload, null, 2);
}
