#!/usr/bin/env python3
"""
Head-to-head zero-hazard baseline comparison between BASICs (0.5 m discrete CA)
and open-source JuPedSim 1.4.3 (continuous CollisionFreeSpeedModel) on the
crowd_hall 30 m x 20 m geometry (N = 300 agents, 10 paired seeds).

Usage:
  python validation/jupedsim_compare.py
"""

from __future__ import annotations

import csv
import json
import math
import random
from pathlib import Path

import jupedsim as jps
import numpy as np
import shapely

ROOT = Path(__file__).resolve().parent.parent
SCENARIO_PATH = ROOT / "app" / "src" / "scenarios" / "crowd_hall.json"
OUT_CSV = ROOT / "data" / "v13_jupedsim_comparison.csv"


def load_crowd_hall_obstacles_and_exits():
    sc = json.loads(SCENARIO_PATH.read_text(encoding="utf-8"))
    # Build contiguous outer floor domain minus interior wall obstacles for crowd_hall (30 m x 20 m)
    # Interior walkable box: x in [0.5, 29.5], y in [0.5, 19.5]
    # Note: JuPedSim uses continuous metric coordinates; exit polygons sit along x = [29.5, 30.0]
    outer = shapely.Polygon([(0.5, 0.5), (29.5, 0.5), (29.5, 19.5), (0.5, 19.5)])
    holes = [
        # 4 auditorium structural pillars (each 3x3 cells = 1.5m x 1.5m)
        shapely.box(7.0, 5.0, 8.5, 6.5).exterior.coords[:],
        shapely.box(7.0, 13.5, 8.5, 15.0).exterior.coords[:],
        shapely.box(13.0, 5.0, 14.5, 6.5).exterior.coords[:],
        shapely.box(13.0, 13.5, 14.5, 15.0).exterior.coords[:],
        # Main East partition wall at x = [19.0, 19.5] split by doorways N (y=2.5..4.5), C (y=9.5..10.5), S (y=15.5..17.5)
        shapely.box(19.0, 0.5, 19.5, 2.5).exterior.coords[:],
        shapely.box(19.0, 4.5, 19.5, 9.5).exterior.coords[:],
        shapely.box(19.0, 10.5, 19.5, 15.5).exterior.coords[:],
        shapely.box(19.0, 17.5, 19.5, 19.5).exterior.coords[:],
        # Central funnel walls (x = [19.5, 23.0])
        shapely.box(19.5, 8.5, 23.0, 9.0).exterior.coords[:],
        shapely.box(19.5, 11.0, 23.0, 11.5).exterior.coords[:],
        # Concourse guide dividers at y = 6.0 and y = 13.5 (with cross connectors at x=23.0)
        shapely.box(23.5, 6.0, 29.5, 6.5).exterior.coords[:],
        shapely.box(23.5, 13.5, 29.5, 14.0).exterior.coords[:],
    ]
    walkable = shapely.Polygon(outer.exterior.coords[:], holes=holes)
    # Three exits along East wall x=29.5 (open alcoves)
    exits = {
        "NE": shapely.box(28.8, 2.0, 29.5, 4.5),   # 2.5 m wide
        "C": shapely.box(28.8, 9.5, 29.5, 10.5),   # 1.0 m wide
        "SE": shapely.box(28.8, 15.5, 29.5, 18.0), # 2.5 m wide
    }
    spawn_zone = shapely.difference(
        shapely.box(1.5, 1.5, 18.5, 18.5),
        shapely.union_all([shapely.Polygon(h) for h in holes[:4]]),
    )
    return sc, walkable, exits, spawn_zone


def run_jupedsim_trial(trial_idx: int, seed: int, walkable, exits, spawn_zone) -> dict:
    model = jps.CollisionFreeSpeedModel()
    sim = jps.Simulation(model=model, geometry=walkable, dt=0.05)

    exit_ids = {k: sim.add_exit_stage(geom) for k, geom in exits.items()}
    journeys = {}
    for k, eid in exit_ids.items():
        jd = jps.JourneyDescription([eid])
        journeys[k] = sim.add_journey(jd)

    # Distribute 300 agents uniformly in main hall with v0 ~ U[0.85, 1.15] m/s (matching BASICs)
    positions = jps.distribute_by_number(
        polygon=spawn_zone,
        number_of_agents=300,
        distance_to_agents=0.45,
        distance_to_polygon=0.35,
        seed=seed,
    )
    rng = random.Random(seed)
    exit_centroids = {k: geom.centroid for k, geom in exits.items()}

    for pos in positions:
        v0 = rng.uniform(0.85, 1.15)
        # Nearest Euclidean open exit allocation (continuous analogue of shortest static exit choice)
        nearest_k = min(
            exit_centroids.keys(),
            key=lambda k: math.hypot(pos[0] - exit_centroids[k].x, pos[1] - exit_centroids[k].y),
        )
        sim.add_agent(
            jps.CollisionFreeSpeedModelAgentParameters(
                position=pos,
                desired_speed=v0,
                radius=0.2,
                journey_id=journeys[nearest_k],
                stage_id=exit_ids[nearest_k],
            )
        )

    n_agents = len(positions)
    t95_sec = None
    t100_sec = None
    max_sim_sec = 140.0
    max_steps = int(max_sim_sec / 0.05)

    for step in range(1, max_steps + 1):
        sim.iterate()
        remaining = sim.agent_count()
        evacuated = n_agents - remaining
        if t95_sec is None and evacuated >= 0.95 * n_agents:
            t95_sec = step * 0.05
        if remaining == 0:
            t100_sec = step * 0.05
            break

    final_evac = n_agents - sim.agent_count()
    return {
        "simulator": "JuPedSim_1.4.3_CollisionFreeSpeed",
        "scenario_id": "crowd_hall_zero_hazard",
        "trial": trial_idx,
        "seed": seed,
        "agents_total": n_agents,
        "evacuated_count": final_evac,
        "safe_evac_rate_pct": round(100.0 * final_evac / max(1, n_agents), 4),
        "t95_seconds": round(t95_sec if t95_sec is not None else max_sim_sec, 2),
        "t100_seconds": round(t100_sec if t100_sec is not None else max_sim_sec, 2),
        "reached_95": str(t95_sec is not None).lower(),
        "reached_100": str(t100_sec is not None).lower(),
    }


def main():
    _, walkable, exits, spawn_zone = load_crowd_hall_obstacles_and_exits()
    rows = []
    for i in range(10):
        seed = 202627 + i * 7919
        r = run_jupedsim_trial(i + 1, seed, walkable, exits, spawn_zone)
        rows.append(r)

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    cols = list(rows[0].keys())
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)

    print(
        f"JuPedSim 10 trials: mean T95={np.mean([r['t95_seconds'] for r in rows]):.2f}s, "
        f"mean T100={np.mean([r['t100_seconds'] for r in rows]):.2f}s, "
        f"mean Safe={np.mean([r['safe_evac_rate_pct'] for r in rows]):.2f}% -> {OUT_CSV}"
    )


if __name__ == "__main__":
    main()
