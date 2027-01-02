import { GRID_HEIGHT, GRID_WIDTH, ScenarioDefinition, SimulationParams } from '../src/engine/types.ts';
import { SimulationInstance } from '../src/engine/simulation.ts';
import { validateScenario } from '../src/scenarios/schema.ts';
function emptyMatrix(val = 0): number[][] { return Array.from({ length: GRID_HEIGHT }, () => Array.from({ length: GRID_WIDTH }, () => val)); }
function makeBlankScenario(
  id: string,
  layoutRows: string[],
  defaultAgents = 50,
  paramsOverrides: Partial<SimulationParams> = {},
  scheduledClosures?: { tick: number; x: number; y: number }[],
  maxTicks = 600
): ScenarioDefinition {
  return validateScenario({
    id,
    name: id,
    subtitle: 'Verification test fixture',
    hazardMode: 'fire',
    width: GRID_WIDTH,
    height: GRID_HEIGHT,
    cellSizeMeters: 0.5,
    tickSeconds: 0.5,
    defaultAgents,
    defaultParams: {
      agentCount: defaultAgents,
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
      ...paramsOverrides,
    },
    layout: layoutRows,
    elevation: emptyMatrix(0),
    drainageOrFuel: emptyMatrix(0),
    initialHazards: [],
    scheduledClosures,
    maxTicks,
  });
}
function buildGridRows(fill = '#'): string[][] { return Array.from({ length: GRID_HEIGHT }, () => Array.from({ length: GRID_WIDTH }, () => fill)); }
function setRect(g: string[][], x0:number,y0:number,x1:number,y1:number,ch:string){for(let y=y0;y<=y1;y++)for(let x=x0;x<=x1;x++)g[y][x]=ch;}
for (const cap of [0, 1.3]) {
  const g = buildGridRows('#'); setRect(g,10,10,25,19,'.'); setRect(g,25,14,25,15,'E');
  const spawns:any[]=[]; for(let y=10;y<=19;y++)for(let x=10;x<=19;x++)spawns.push({x,y,speed:1.0,reactionDelay:0});
  const s4=new SimulationInstance(makeBlankScenario('f',g.map(r=>r.join('')),100),'dynamic',9,{routingPolicy:'dynamic',densityNormalization:'walkable_only',exitSpecificFlowPsPerM:cap} as any,spawns);
  while(!s4.isStopped) s4.step();
  const T=(s4.t100Tick??600)*0.5; console.log(`cap=${cap} Test4 flow=${(100/T).toFixed(3)} p/s (T=${T}s)`);
  const run=(close:boolean)=>{const g=buildGridRows('#');setRect(g,5,5,44,34,'.');setRect(g,44,11,44,12,'E');setRect(g,44,27,44,28,'E');setRect(g,20,5,21,5,'E');setRect(g,20,34,21,34,'E');
    const cl=close?[{tick:0,x:44,y:11},{tick:0,x:44,y:27}]:[];
    const s=new SimulationInstance(makeBlankScenario('t9',g.map(r=>r.join('')),300,{},cl,800),'dynamic',42,{routingPolicy:'dynamic',densityNormalization:'walkable_only',exitSpecificFlowPsPerM:cap} as any);
    while(!s.isStopped) s.step(); return (s.t100Tick??800)*0.5;};
  const a=run(false),b=run(true); console.log(`cap=${cap} Test9 4doors=${a}s 2doors=${b}s ratio=${(b/a).toFixed(2)}`);
}

// --- robustness: Test 9 over seeds, and zero-hazard Crowd Hall T95 ---
import { BUNDLED_SCENARIOS } from '../src/scenarios/index.ts';
for (const cap of [0, 1.3]) {
  const ratios:number[]=[];
  for (const seed of [1,2,3,4,5,6,7,8,9,10]) {
    const run=(close:boolean)=>{const g=buildGridRows('#');setRect(g,5,5,44,34,'.');setRect(g,44,11,44,12,'E');setRect(g,44,27,44,28,'E');setRect(g,20,5,21,5,'E');setRect(g,20,34,21,34,'E');
      const cl=close?[{tick:0,x:44,y:11},{tick:0,x:44,y:27}]:[];
      const s=new SimulationInstance(makeBlankScenario('t9',g.map(r=>r.join('')),300,{},cl,800),'dynamic',seed,{routingPolicy:'dynamic',densityNormalization:'walkable_only',exitSpecificFlowPsPerM:cap} as any);
      while(!s.isStopped) s.step(); return (s.t100Tick??800)*0.5;};
    ratios.push(run(true)/run(false));
  }
  const m=ratios.reduce((a,b)=>a+b,0)/ratios.length;
  console.log(`cap=${cap} Test9 ratio over 10 seeds: mean=${m.toFixed(2)} min=${Math.min(...ratios).toFixed(2)} max=${Math.max(...ratios).toFixed(2)}`);
}
const hall = (BUNDLED_SCENARIOS as any[]).find((s:any)=>s.id==='crowd_hall');
for (const cap of [0, 1.3]) {
  const t95:number[]=[];
  for (let i=0;i<10;i++){
    const sc0={...hall, initialHazards:[], monteCarloIgnitionZones:[], maxTicks:280};
    const s=new SimulationInstance(sc0,'dynamic',202627+7919*i,{routingPolicy:'dynamic',densityNormalization:'walkable_only',exitSpecificFlowPsPerM:cap} as any,undefined,[]);
    while(!s.isStopped) s.step(); t95.push((s.t95Tick??280)*0.5);
  }
  console.log(`cap=${cap} zero-hazard Crowd Hall mean T95=${(t95.reduce((a,b)=>a+b,0)/10).toFixed(1)} s (JuPedSim reference in paper: 126.2 s)`);
}
