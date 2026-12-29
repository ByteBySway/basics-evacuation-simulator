import fs from 'node:fs';
import path from 'node:path';
import { stepHazardCA } from '../src/engine/hazardCA.ts';
import { analyzeHighResFloorplan } from '../src/scenarios/imageMapImporter.ts';
import { CellType, GRID_HEIGHT, GRID_WIDTH, GridState, SimulationParams } from '../src/engine/types.ts';

const DATA_DIR = path.resolve(process.cwd(), '../data');
fs.mkdirSync(DATA_DIR, { recursive: true });

function makeEmptyGrid(): GridState {
  const size = GRID_WIDTH * GRID_HEIGHT;
  return {
    width: GRID_WIDTH,
    height: GRID_HEIGHT,
    cellType: new Uint8Array(size).fill(CellType.FLOOR),
    elevation: new Float32Array(size).fill(0),
    drainageOrFuel: new Float32Array(size).fill(0),
    hazard: new Float32Array(size).fill(0),
    hazardNext: new Float32Array(size).fill(0),
    inflowSource: new Float32Array(size).fill(0),
    exitOpen: new Uint8Array(size).fill(0),
    exitGroupId: new Int16Array(size).fill(-1),
    crowdCount: new Uint8Array(size).fill(0),
    localDensity: new Float32Array(size).fill(0),
    congestionHeat: new Float32Array(size).fill(0),
  };
}

// 1. Synthetic 200-tick Flood CA conservation verification
{
  const lines = ['test_case,tick,total_mass_m,rel_mass_error_pct,head_std_m,wall_seepage_m'];
  const params: SimulationParams = {
    agentCount: 50,
    alpha: 0,
    beta: 0,
    lambda: 0,
    mu: 0,
    hCrit: 0.65,
    rerouteInterval: 5,
    rainRate: 0,
    gamma: 0.14,
    windX: 0,
    windY: 0,
    fireSpreadRate: 0,
  };

  for (const testCase of ['flat_basin', 'solid_barrier'] as const) {
    const g = makeEmptyGrid();
    for (let x = 0; x < GRID_WIDTH; x++) {
      g.cellType[x] = CellType.WALL;
      g.cellType[(GRID_HEIGHT - 1) * GRID_WIDTH + x] = CellType.WALL;
    }
    for (let y = 0; y < GRID_HEIGHT; y++) {
      g.cellType[y * GRID_WIDTH] = CellType.WALL;
      g.cellType[y * GRID_WIDTH + GRID_WIDTH - 1] = CellType.WALL;
    }
    if (testCase === 'solid_barrier') {
      for (let y = 1; y < GRID_HEIGHT - 1; y++) {
        g.cellType[y * GRID_WIDTH + 30] = CellType.WALL;
      }
    }
    // Seed 10x10 water column on left side (below 2.5 m ceiling)
    for (let y = 15; y < 25; y++) {
      for (let x = 10; x < 20; x++) {
        g.hazard[y * GRID_WIDTH + x] = 1.2;
      }
    }
    const initMass = g.hazard.reduce((a, b) => a + b, 0);
    for (let tick = 1; tick <= 200; tick++) {
      stepHazardCA(g, 'flood', params);
      if (tick === 1 || tick % 20 === 0) {
        let mass = 0;
        let wallSeep = 0;
        const heads: number[] = [];
        for (let i = 0; i < g.hazard.length; i++) {
          if (g.cellType[i] === CellType.WALL) {
            wallSeep += g.hazard[i];
          } else {
            mass += g.hazard[i];
            heads.push(g.elevation[i] + g.hazard[i]);
          }
        }
        const meanH = heads.reduce((a, b) => a + b, 0) / heads.length;
        const stdH = Math.sqrt(heads.reduce((a, h) => a + (h - meanH) ** 2, 0) / heads.length);
        const relErr = (Math.abs(mass - initMass) / initMass) * 100;
        lines.push(`${testCase},${tick},${mass.toFixed(6)},${relErr.toExponential(4)},${stdH.toFixed(6)},${wallSeep.toFixed(6)}`);
      }
    }
  }
  const outFlood = path.join(DATA_DIR, 'val_flood_ca_200ticks.csv');
  fs.writeFileSync(outFlood, lines.join('\n') + '\n', 'utf8');
  console.log(`Wrote synthetic Flood CA verification -> ${outFlood}`);
}

// 2. Synthetic 360x240 -> 60x40 CV Floorplan Scanner benchmark
{
  const W = 360;
  const H = 240;
  // Ground-truth 60x40 rectangular room with interior partition & 3 exits
  const gtWall = new Uint8Array(GRID_WIDTH * GRID_HEIGHT);
  for (let y = 0; y < GRID_HEIGHT; y++) {
    for (let x = 0; x < GRID_WIDTH; x++) {
      const isBorder = x === 0 || x === GRID_WIDTH - 1 || y === 0 || y === GRID_HEIGHT - 1;
      const isPart = x === 30 && y >= 6 && y <= 33 && y !== 20;
      if (isBorder || isPart) gtWall[y * GRID_WIDTH + x] = 1;
    }
  }

  function renderSyntheticFloorplan(shadowDrop: number, strokePx: number): Uint8ClampedArray {
    const rgba = new Uint8ClampedArray(W * H * 4);
    for (let py = 0; py < H; py++) {
      for (let px = 0; px < W; px++) {
        const gx = Math.floor(px / 6);
        const gy = Math.floor(py / 6);
        const lx = px % 6;
        const ly = py % 6;
        const bg = Math.max(40, Math.round(245 - shadowDrop * (px / (W - 1))));
        let isInk = false;
        if (gtWall[gy * GRID_WIDTH + gx] === 1) {
          if (gx === 0 || gx === GRID_WIDTH - 1 || gy === 0 || gy === GRID_HEIGHT - 1) {
            isInk = lx < strokePx || ly < strokePx;
          } else {
            isInk = lx < strokePx;
          }
        }
        const val = isInk ? Math.max(5, bg - 180) : bg;
        const idx = (py * W + px) * 4;
        rgba[idx] = val;
        rgba[idx + 1] = val;
        rgba[idx + 2] = val;
        rgba[idx + 3] = 255;
      }
    }
    return rgba;
  }

  const lines = ['condition,method,shadow_drop,stroke_px,bias_pct,precision,recall,f1,iou,bfs_reachable_pct'];
  const configs: { cond: string; method: 'adaptive' | 'otsu'; drop: number; stroke: number; bias: number }[] = [
    { cond: 'uniform_4px', method: 'otsu', drop: 0, stroke: 4, bias: 14 },
    { cond: 'uniform_4px', method: 'adaptive', drop: 0, stroke: 4, bias: 14 },
    { cond: 'shadow80_4px', method: 'otsu', drop: 80, stroke: 4, bias: 14 },
    { cond: 'shadow80_4px', method: 'adaptive', drop: 80, stroke: 4, bias: 14 },
    { cond: 'shadow175_4px', method: 'otsu', drop: 175, stroke: 4, bias: 14 },
    { cond: 'shadow175_4px', method: 'adaptive', drop: 175, stroke: 4, bias: 14 },
    { cond: 'shadow100_2px', method: 'adaptive', drop: 100, stroke: 2, bias: 14 },
    { cond: 'shadow100_1px', method: 'adaptive', drop: 100, stroke: 1, bias: 14 },
  ];

  for (const cfg of configs) {
    const rgba = renderSyntheticFloorplan(cfg.drop, cfg.stroke);
    const res = analyzeHighResFloorplan(rgba, W, H, {
      cvMode: cfg.method,
      adaptiveBiasPct: cfg.bias,
      autoBorderDoors: true,
      denoiseSpeckles: true,
    });
    let tp = 0, fp = 0, fn = 0;
    for (let y = 0; y < GRID_HEIGHT; y++) {
      for (let x = 0; x < GRID_WIDTH; x++) {
        const pred = res.scenario.layout[y][x] === '#' ? 1 : 0;
        const gt = gtWall[y * GRID_WIDTH + x];
        if (pred === 1 && gt === 1) tp++;
        else if (pred === 1 && gt === 0) fp++;
        else if (pred === 0 && gt === 1) fn++;
      }
    }
    const prec = tp + fp > 0 ? tp / (tp + fp) : 0;
    const rec = tp + fn > 0 ? tp / (tp + fn) : 0;
    const f1 = prec + rec > 0 ? (2 * prec * rec) / (prec + rec) : 0;
    const iou = tp + fp + fn > 0 ? tp / (tp + fp + fn) : 0;
    lines.push(
      `${cfg.cond},${cfg.method},${cfg.drop},${cfg.stroke},${cfg.bias},${prec.toFixed(4)},${rec.toFixed(4)},${f1.toFixed(4)},${iou.toFixed(4)},${res.audit.reachableFloorPct.toFixed(1)}`
    );
  }
  const outCv = path.join(DATA_DIR, 'val_cv_synthetic.csv');
  fs.writeFileSync(outCv, lines.join('\n') + '\n', 'utf8');
  console.log(`Wrote synthetic CV benchmark -> ${outCv}`);
}

// 3. Separate open-doorway synthetic CV fixture (positive BFS reachability path)
{
  const W = 360;
  const H = 240;
  const gtWall = new Uint8Array(GRID_WIDTH * GRID_HEIGHT);
  for (let y = 0; y < GRID_HEIGHT; y++) {
    for (let x = 0; x < GRID_WIDTH; x++) {
      const isLeftDoor = x === 0 && y >= 19 && y <= 21;
      const isRightDoor = x === GRID_WIDTH - 1 && y >= 19 && y <= 21;
      const isBorder =
        (x === 0 || x === GRID_WIDTH - 1 || y === 0 || y === GRID_HEIGHT - 1) &&
        !isLeftDoor &&
        !isRightDoor;
      const isPart = x === 30 && y >= 6 && y <= 33 && y !== 20;
      if (isBorder || isPart) gtWall[y * GRID_WIDTH + x] = 1;
    }
  }

  function renderOpenDoorwayFloorplan(shadowDrop: number, strokePx: number): Uint8ClampedArray {
    const rgba = new Uint8ClampedArray(W * H * 4);
    for (let py = 0; py < H; py++) {
      for (let px = 0; px < W; px++) {
        const gx = Math.floor(px / 6);
        const gy = Math.floor(py / 6);
        const lx = px % 6;
        const ly = py % 6;
        const bg = Math.max(40, Math.round(245 - shadowDrop * (px / (W - 1))));
        let isInk = false;
        if (gtWall[gy * GRID_WIDTH + gx] === 1) {
          if (gx === 0 || gx === GRID_WIDTH - 1 || gy === 0 || gy === GRID_HEIGHT - 1) {
            isInk = lx < strokePx || ly < strokePx;
          } else {
            isInk = lx < strokePx;
          }
        }
        const val = isInk ? Math.max(5, bg - 180) : bg;
        const idx = (py * W + px) * 4;
        rgba[idx] = val;
        rgba[idx + 1] = val;
        rgba[idx + 2] = val;
        rgba[idx + 3] = 255;
      }
    }
    return rgba;
  }

  const lines = ['condition,method,shadow_drop,stroke_px,bias_pct,precision,recall,f1,iou,bfs_reachable_pct'];
  const openConfigs: { cond: string; method: 'adaptive' | 'otsu'; drop: number; stroke: number; bias: number }[] = [
    { cond: 'open_uniform_4px', method: 'otsu', drop: 0, stroke: 4, bias: 14 },
    { cond: 'open_uniform_4px', method: 'adaptive', drop: 0, stroke: 4, bias: 14 },
    { cond: 'open_shadow80_4px', method: 'adaptive', drop: 80, stroke: 4, bias: 14 },
    { cond: 'open_shadow175_4px', method: 'adaptive', drop: 175, stroke: 4, bias: 14 },
  ];

  for (const cfg of openConfigs) {
    const rgba = renderOpenDoorwayFloorplan(cfg.drop, cfg.stroke);
    const res = analyzeHighResFloorplan(rgba, W, H, {
      cvMode: cfg.method,
      adaptiveBiasPct: cfg.bias,
      autoBorderDoors: true,
      denoiseSpeckles: true,
    });
    let tp = 0, fp = 0, fn = 0;
    for (let y = 0; y < GRID_HEIGHT; y++) {
      for (let x = 0; x < GRID_WIDTH; x++) {
        const pred = res.scenario.layout[y][x] === '#' ? 1 : 0;
        const gt = gtWall[y * GRID_WIDTH + x];
        if (pred === 1 && gt === 1) tp++;
        else if (pred === 1 && gt === 0) fp++;
        else if (pred === 0 && gt === 1) fn++;
      }
    }
    const prec = tp + fp > 0 ? tp / (tp + fp) : 0;
    const rec = tp + fn > 0 ? tp / (tp + fn) : 0;
    const f1 = prec + rec > 0 ? (2 * prec * rec) / (prec + rec) : 0;
    const iou = tp + fp + fn > 0 ? tp / (tp + fp + fn) : 0;
    lines.push(
      `${cfg.cond},${cfg.method},${cfg.drop},${cfg.stroke},${cfg.bias},${prec.toFixed(4)},${rec.toFixed(4)},${f1.toFixed(4)},${iou.toFixed(4)},${res.audit.reachableFloorPct.toFixed(1)}`
    );
  }
  const outOpenCv = path.join(DATA_DIR, 'val_cv_open_doorway_synthetic.csv');
  fs.writeFileSync(outOpenCv, lines.join('\n') + '\n', 'utf8');
  console.log(`Wrote synthetic open-doorway CV benchmark -> ${outOpenCv}`);
}
