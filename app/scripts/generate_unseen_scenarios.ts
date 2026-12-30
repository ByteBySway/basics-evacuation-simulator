import fs from 'node:fs';
import path from 'node:path';
import { GRID_HEIGHT, GRID_WIDTH, ScenarioDefinition } from '../src/engine/types.ts';
import { validateScenario } from '../src/scenarios/schema.ts';
import { auditLayoutReachability } from '../src/scenarios/imageMapImporter.ts';

function createGridBuffer(fillChar = '.'): string[][] {
  return Array.from({ length: GRID_HEIGHT }, () =>
    Array.from({ length: GRID_WIDTH }, () => fillChar)
  );
}

function createMatrix(val = 0): number[][] {
  return Array.from({ length: GRID_HEIGHT }, () =>
    Array.from({ length: GRID_WIDTH }, () => val)
  );
}

function fillRect(
  grid: string[][],
  x0: number,
  y0: number,
  x1: number,
  y1: number,
  ch: string
): void {
  for (let y = Math.max(0, y0); y <= Math.min(GRID_HEIGHT - 1, y1); y++) {
    for (let x = Math.max(0, x0); x <= Math.min(GRID_WIDTH - 1, x1); x++) {
      grid[y][x] = ch;
    }
  }
}

function fillMatrixRect(
  mat: number[][],
  x0: number,
  y0: number,
  x1: number,
  y1: number,
  val: number
): void {
  for (let y = Math.max(0, y0); y <= Math.min(GRID_HEIGHT - 1, y1); y++) {
    for (let x = Math.max(0, x0); x <= Math.min(GRID_WIDTH - 1, x1); x++) {
      mat[y][x] = val;
    }
  }
}

/**
 * Unseen Held-Out Test Layout 1:
 * Primary Health Center (Clinic) with central waiting hall, OPD bays, inpatient ward,
 * an East ambulance exit, North gate, South pharmacy gate, plus a delayed mid-run closure
 * of the main East gate at tick 16 (8.0 s) so closure-replanning vs static baselines is tested.
 */
function buildPhcClinicFireTest(): ScenarioDefinition {
  const g = createGridBuffer('.');
  const elev = createMatrix(0.15);
  const fuel = createMatrix(0.3);

  fillRect(g, 0, 0, GRID_WIDTH - 1, 0, '#');
  fillRect(g, 0, GRID_HEIGHT - 1, GRID_WIDTH - 1, GRID_HEIGHT - 1, '#');
  fillRect(g, 0, 0, 0, GRID_HEIGHT - 1, '#');
  fillRect(g, GRID_WIDTH - 1, 0, GRID_WIDTH - 1, GRID_HEIGHT - 1, '#');

  // West Inpatient Ward rooms (x = 1..16)
  fillRect(g, 16, 1, 16, 38, '#');
  for (const y of [10, 20, 30]) {
    fillRect(g, 1, y, 16, y, '#');
  }
  fillRect(g, 16, 4, 16, 5, 'D');
  fillRect(g, 16, 14, 16, 15, 'D');
  fillRect(g, 16, 24, 16, 25, 'D');
  fillRect(g, 16, 34, 16, 35, 'D');

  // North OPD Consulting Bays (y = 1..12, x = 18..46)
  fillRect(g, 18, 12, 46, 12, '#');
  for (const x of [27, 37, 46]) {
    fillRect(g, x, 1, x, 12, '#');
  }
  fillRect(g, 22, 12, 23, 12, 'D');
  fillRect(g, 31, 12, 32, 12, 'D');
  fillRect(g, 41, 12, 42, 12, 'D');

  // South Pharmacy & Lab Wing (y = 28..38, x = 18..46)
  fillRect(g, 18, 28, 46, 28, '#');
  for (const x of [28, 38, 46]) {
    fillRect(g, x, 28, x, 38, '#');
  }
  fillRect(g, 22, 28, 23, 28, 'D');
  fillRect(g, 32, 28, 33, 28, 'D');
  fillRect(g, 41, 28, 42, 28, 'D');

  // Central reception island & structural columns in waiting hall (x = 24..38, y = 17..23)
  fillRect(g, 28, 18, 32, 21, '#');
  fillRect(g, 49, 8, 49, 31, '#');
  fillRect(g, 49, 13, 49, 15, '.');
  fillRect(g, 49, 24, 49, 26, '.');
  fillRect(g, 49, 18, 49, 20, 'D');

  // Three perimeter exits
  fillRect(g, 25, 0, 27, 0, 'E');   // North Ambulance Exit (3 cells = 1.5 m)
  fillRect(g, 59, 18, 59, 20, 'E'); // East Main Gate (3 cells = 1.5 m, closes at tick 16)
  fillRect(g, 34, 39, 35, 39, 'E'); // South Pharmacy Exit (2 cells = 1.0 m)

  fillMatrixRect(fuel, 1, 1, 15, 38, 0.65);
  fillMatrixRect(fuel, 18, 1, 45, 11, 0.55);
  fillMatrixRect(fuel, 18, 29, 45, 38, 0.68);
  fillMatrixRect(fuel, 18, 14, 47, 26, 0.2);

  for (let y = 0; y < GRID_HEIGHT; y++) {
    for (let x = 0; x < GRID_WIDTH; x++) {
      if (g[y][x] === '#') fuel[y][x] = 0;
      if (g[y][x] === 'E') fuel[y][x] = 0.05;
    }
  }

  return validateScenario({
    id: 'phc_clinic_fire_test',
    name: 'PHC Clinic & Ward (Unseen Test)',
    subtitle: 'Multi-wing health clinic with delayed East Gate closure at t=8 s (Fire CA)',
    hazardMode: 'fire',
    width: GRID_WIDTH,
    height: GRID_HEIGHT,
    cellSizeMeters: 0.5,
    tickSeconds: 0.5,
    defaultAgents: 200,
    defaultParams: {
      agentCount: 200,
      alpha: 7.5,
      beta: 0.55,
      lambda: 18.0,
      mu: 1.2,
      hCrit: 0.7,
      rerouteInterval: 5,
      rainRate: 0,
      gamma: 0.08,
      windX: 0.2,
      windY: 0.05,
      fireSpreadRate: 0.08,
    },
    layout: g.map((r) => r.join('')),
    elevation: elev,
    drainageOrFuel: fuel,
    initialHazards: [{ x: 45, y: 20, intensity: 0.9 }],
    ignitionZones: [
      { x: 44, y: 19 },
      { x: 35, y: 14 },
      { x: 24, y: 25 },
      { x: 18, y: 15 },
    ],
    scheduledClosures: [{ tick: 16, x: 59, y: 19 }],
    maxTicks: 280,
  });
}

/**
 * Unseen Held-Out Test Layout 2:
 * Double-loaded U-shaped student hostel wing with narrow corridor bends and
 * three exits (East Foyer, NW Stairwell, SW Stairwell). No scheduled closure.
 */
function buildHostelCorridorFireTest(): ScenarioDefinition {
  const g = createGridBuffer('.');
  const elev = createMatrix(0.3);
  const fuel = createMatrix(0.35);

  fillRect(g, 0, 0, GRID_WIDTH - 1, 0, '#');
  fillRect(g, 0, GRID_HEIGHT - 1, GRID_WIDTH - 1, GRID_HEIGHT - 1, '#');
  fillRect(g, 0, 0, 0, GRID_HEIGHT - 1, '#');
  fillRect(g, GRID_WIDTH - 1, 0, GRID_WIDTH - 1, GRID_HEIGHT - 1, '#');

  // North Dormitory Wing (y = 1..10, x = 8..50)
  fillRect(g, 8, 10, 50, 10, '#');
  for (let x = 8; x <= 50; x += 7) {
    fillRect(g, x, 1, x, 10, '#');
  }
  for (let x = 11; x <= 46; x += 7) {
    fillRect(g, x, 10, x + 1, 10, 'D');
  }

  // South Dormitory Wing (y = 29..38, x = 8..50)
  fillRect(g, 8, 29, 50, 29, '#');
  for (let x = 8; x <= 50; x += 7) {
    fillRect(g, x, 29, x, 38, '#');
  }
  for (let x = 11; x <= 46; x += 7) {
    fillRect(g, x, 29, x + 1, 29, 'D');
  }

  // Central Courtyards / Core Block separating N & S wings into U-corridor (x = 14..45, y = 16..23)
  fillRect(g, 14, 16, 44, 23, '#');
  // Cross ventilation & stairwell dividers
  fillRect(g, 5, 14, 5, 25, '#');
  fillRect(g, 52, 13, 52, 26, '#');
  fillRect(g, 52, 17, 52, 22, 'D');

  // Exits: NW Stairwell (2 cells), SW Stairwell (2 cells), East Main Foyer (4 cells)
  fillRect(g, 3, 0, 4, 0, 'E');
  fillRect(g, 3, 39, 4, 39, 'E');
  fillRect(g, 59, 18, 59, 21, 'E');

  fillMatrixRect(fuel, 9, 1, 49, 9, 0.74);
  fillMatrixRect(fuel, 9, 30, 49, 38, 0.74);
  fillMatrixRect(fuel, 46, 11, 58, 28, 0.45);
  fillMatrixRect(elev, 1, 1, 7, 8, 0.8);
  fillMatrixRect(elev, 1, 31, 7, 38, 0.8);

  for (let y = 0; y < GRID_HEIGHT; y++) {
    for (let x = 0; x < GRID_WIDTH; x++) {
      if (g[y][x] === '#') fuel[y][x] = 0;
      if (g[y][x] === 'E') fuel[y][x] = 0.05;
    }
  }

  return validateScenario({
    id: 'hostel_corridor_fire_test',
    name: 'U-Corridor Student Hostel (Unseen Test)',
    subtitle: 'Double-loaded hostel rooms around central block, 3 exits (Fire CA)',
    hazardMode: 'fire',
    width: GRID_WIDTH,
    height: GRID_HEIGHT,
    cellSizeMeters: 0.5,
    tickSeconds: 0.5,
    defaultAgents: 240,
    defaultParams: {
      agentCount: 240,
      alpha: 7.5,
      beta: 0.55,
      lambda: 18.0,
      mu: 1.2,
      hCrit: 0.7,
      rerouteInterval: 5,
      rainRate: 0,
      gamma: 0.08,
      windX: 0.1,
      windY: -0.15,
      fireSpreadRate: 0.08,
    },
    layout: g.map((r) => r.join('')),
    elevation: elev,
    drainageOrFuel: fuel,
    initialHazards: [{ x: 48, y: 19, intensity: 0.92 }],
    ignitionZones: [
      { x: 48, y: 19 },
      { x: 46, y: 12 },
      { x: 46, y: 27 },
      { x: 25, y: 12 },
      { x: 25, y: 27 },
    ],
    maxTicks: 280,
  });
}

/**
 * Unseen Held-Out Test Layout 3:
 * Coastal Market Bazaar & Creek Basin (Flood CA): NW creek surge inflow, sunken market canal,
 * elevated East Cyclone Shelter & North-East Ridge Platform, plus one t=0 locked market shutter.
 */
function buildCoastalBazaarFloodTest(): ScenarioDefinition {
  const g = createGridBuffer('.');
  const elev = createMatrix(1.1);
  const drain = createMatrix(0.014);

  fillRect(g, 0, 0, GRID_WIDTH - 1, 0, '#');
  fillRect(g, 0, GRID_HEIGHT - 1, GRID_WIDTH - 1, GRID_HEIGHT - 1, '#');
  fillRect(g, 0, 0, 0, GRID_HEIGHT - 1, '#');
  fillRect(g, GRID_WIDTH - 1, 0, GRID_WIDTH - 1, GRID_HEIGHT - 1, '#');

  fillRect(g, 1, 1, 58, 38, 'R');

  // Staggered market stall blocks (#) with pedestrian lanes
  const stallsX = [
    [6, 13],
    [18, 26],
    [31, 40],
    [45, 52],
  ];
  const stallsY = [
    [5, 11],
    [17, 23],
    [29, 35],
  ];
  for (const [x0, x1] of stallsX) {
    for (const [y0, y1] of stallsY) {
      fillRect(g, x0, y0, x1, y1, '#');
      const midX = Math.floor((x0 + x1) / 2);
      fillRect(g, midX, y0, midX, y1, '.');
    }
  }

  // Market connector gate closed at t = 0 on middle-north crossing
  g[14][42] = 'D';
  fillRect(g, 42, 12, 42, 13, '#');
  fillRect(g, 42, 15, 42, 16, '#');

  // Two Elevated Flood Shelters: NE Hill Platform & SE Raised Hall
  fillRect(g, 55, 2, 57, 4, 'S');
  fillRect(g, 55, 34, 57, 36, 'S');

  for (let y = 0; y < GRID_HEIGHT; y++) {
    for (let x = 0; x < GRID_WIDTH; x++) {
      const nx = x / (GRID_WIDTH - 1);
      const ny = y / (GRID_HEIGHT - 1);
      // Lowest along NW creek (x < 25, y < 22), rising east & south-east
      let z = 0.12 + 2.1 * nx + 0.75 * ny;
      if (y >= 11 && y <= 17 && x < 48) {
        z -= 0.7 * (1 - x / 54);
      }
      if (g[y][x] === 'S') {
        z = Math.max(z, 3.0);
      }
      elev[y][x] = Math.max(0.08, Number(z.toFixed(3)));

      if (g[y][x] === '#') {
        drain[y][x] = 0;
      } else if (y >= 11 && y <= 17 && x < 48) {
        drain[y][x] = 0.005; // Sunken drainage basin
      } else if (x >= 27 && x <= 29) {
        drain[y][x] = 0.042; // Main arterial culvert drain
      } else {
        drain[y][x] = 0.015;
      }
    }
  }

  const inflowEdges = [];
  for (let y = 2; y <= 24; y++) {
    inflowEdges.push({ x: 1, y, intensity: 0.22 });
  }
  for (let x = 2; x <= 24; x += 2) {
    inflowEdges.push({ x, y: 1, intensity: 0.22 });
  }

  return validateScenario({
    id: 'coastal_bazaar_flood_test',
    name: 'Coastal Bazaar & Creek Basin (Unseen Test)',
    subtitle: 'Market blocks, sunken creek lane, t=0 shutter closure, 2 shelters (Flood CA)',
    hazardMode: 'flood',
    width: GRID_WIDTH,
    height: GRID_HEIGHT,
    cellSizeMeters: 0.5,
    tickSeconds: 0.5,
    defaultAgents: 220,
    defaultParams: {
      agentCount: 220,
      alpha: 7.5,
      beta: 0.55,
      lambda: 18.0,
      mu: 1.2,
      hCrit: 0.7,
      rerouteInterval: 5,
      rainRate: 0.016,
      gamma: 0.14,
      windX: 0,
      windY: 0,
      fireSpreadRate: 0,
    },
    layout: g.map((r) => r.join('')),
    elevation: elev,
    drainageOrFuel: drain,
    initialHazards: [
      { x: 14, y: 14, intensity: 0.9 },
      { x: 24, y: 14, intensity: 0.88 },
    ],
    inflowEdges,
    ignitionZones: [
      { x: 16, y: 14 },
      { x: 28, y: 14 },
      { x: 36, y: 14 },
      { x: 20, y: 26 },
    ],
    scheduledClosures: [{ tick: 0, x: 42, y: 14 }],
    maxTicks: 280,
  });
}

const outDir = path.resolve(process.cwd(), 'src', 'scenarios');
const items = [
  { file: 'phc_clinic_fire_test.json', data: buildPhcClinicFireTest() },
  { file: 'hostel_corridor_fire_test.json', data: buildHostelCorridorFireTest() },
  { file: 'coastal_bazaar_flood_test.json', data: buildCoastalBazaarFloodTest() },
];

for (const item of items) {
  const audit = auditLayoutReachability(item.data.layout);
  if (audit.sealedExitGroups > 0 || audit.reachableFloorPct < 99.9) {
    throw new Error(`BFS reachability check failed for ${item.file}: ${JSON.stringify(audit)}`);
  }
  const outPath = path.join(outDir, item.file);
  fs.writeFileSync(outPath, JSON.stringify(item.data, null, 2) + '\n', 'utf8');
  console.log(
    `Generated & BFS-audited ${item.file}: reachable=${audit.reachableFloorPct.toFixed(1)}%, exits=${audit.exitGroupCount}, pinch=${audit.narrowPinchExits}`
  );
}
