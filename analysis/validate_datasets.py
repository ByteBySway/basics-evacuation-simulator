#!/usr/bin/env python3
"""
BASICs Dataset Validator & Execution Accounting Auditor

Validates:
  1. All six primary/extended simulation CSV datasets (4,200 execution rows),
     schemas, finite numeric values, physical conservation laws, tick-second
     consistency, completion flags, JSON exit_group_counts, and experimental grids.
  2. Seed-set uniqueness and disjointness (S1 vs S2) plus sweep subsets.
  3. Cross-dataset determinism between benchmark_results.csv and ablation_5mode.csv.
  4. Effective-parameter configuration accounting (3,425 unique + 775 repeated).
  5. Synthetic verification datasets (val_cv_synthetic.csv, val_flood_ca_200ticks.csv),
     explicitly tagged as internal synthetic verification (not external validation).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

MAX_TICKS = 280
TICK_SECONDS = 0.5

EXPECTED_ROWS = {
    "app/benchmark_results.csv": 600,
    "data/ablation_5mode.csv": 1500,
    "data/sweep_reroute_k.csv": 360,
    "data/sweep_crowd_N.csv": 540,
    "data/sweep_lambda_mu.csv": 300,
    "data/val_holdout_seeds.csv": 900,
}

BASE_COLUMNS = [
    "scenario_id",
    "trial",
    "seed",
    "mode",
    "agents_total",
    "evacuated_count",
    "trapped_count",
    "safe_evac_rate_pct",
    "t95_ticks",
    "t95_seconds",
    "t100_ticks",
    "t100_seconds",
    "reached_95",
    "reached_100",
    "peak_bottleneck_density_agents_m2",
    "congested_agent_ticks_per_agent",
    "mean_stage1_ms",
    "mean_stage2_ms",
    "mean_stage3_ms",
]

EXTRA_COLUMNS: dict[str, list[str]] = {
    "app/benchmark_results.csv": [],
    "data/ablation_5mode.csv": ["exit_group_counts"],
    "data/sweep_reroute_k.csv": ["reroute_interval"],
    "data/sweep_crowd_N.csv": [],
    "data/sweep_lambda_mu.csv": ["lambda", "mu"],
    "data/val_holdout_seeds.csv": ["alpha", "beta", "lambda", "mu", "h_crit", "reroute_interval"],
}

NUMERIC_COLUMNS = [
    "trial",
    "seed",
    "agents_total",
    "evacuated_count",
    "trapped_count",
    "safe_evac_rate_pct",
    "t95_ticks",
    "t95_seconds",
    "t100_ticks",
    "t100_seconds",
    "peak_bottleneck_density_agents_m2",
    "congested_agent_ticks_per_agent",
    "mean_stage1_ms",
    "mean_stage2_ms",
    "mean_stage3_ms",
]

INT_COLUMNS = [
    "trial",
    "seed",
    "agents_total",
    "evacuated_count",
    "trapped_count",
    "t95_ticks",
    "t100_ticks",
]

VALID_SCENARIOS = {"kv_school_campus", "odisha_flood_ward", "crowd_hall"}
VALID_BOOLEANS = {"true", "false"}

EXPECTED_MODES: dict[str, set[str]] = {
    "app/benchmark_results.csv": {"static", "dynamic"},
    "data/ablation_5mode.csv": {"static_no_pef", "static_pef", "hazard_only", "crowd_only", "dynamic"},
    "data/sweep_reroute_k.csv": {"dynamic"},
    "data/sweep_crowd_N.csv": {"static", "dynamic"},
    "data/sweep_lambda_mu.csv": {"dynamic"},
    "data/val_holdout_seeds.csv": {"static_pef", "dynamic_tuned", "dynamic_universal"},
}

EXPECTED_K_VALUES = {1, 2, 5, 10, 20, 40}
EXPECTED_N_VALUES = {50, 100, 150, 200, 300, 400}
EXPECTED_LAMBDA_VALUES = {0.0, 5.0, 11.0, 22.0, 40.0}
EXPECTED_MU_VALUES = {0.0, 0.5, 1.5, 3.0}

# Synthetic verification dataset expectations
EXPECTED_CV_COLUMNS = [
    "condition",
    "method",
    "shadow_drop",
    "stroke_px",
    "bias_pct",
    "precision",
    "recall",
    "f1",
    "iou",
    "bfs_reachable_pct",
]

EXPECTED_CV_CONFIGS = {
    ("uniform_4px", "otsu", 0, 4, 14),
    ("uniform_4px", "adaptive", 0, 4, 14),
    ("shadow80_4px", "otsu", 80, 4, 14),
    ("shadow80_4px", "adaptive", 80, 4, 14),
    ("shadow175_4px", "otsu", 175, 4, 14),
    ("shadow175_4px", "adaptive", 175, 4, 14),
    ("shadow100_2px", "adaptive", 100, 2, 14),
    ("shadow100_1px", "adaptive", 100, 1, 14),
}

EXPECTED_CV_OPEN_DOORWAY_CONFIGS = {
    ("open_uniform_4px", "otsu", 0, 4, 14),
    ("open_uniform_4px", "adaptive", 0, 4, 14),
    ("open_shadow80_4px", "adaptive", 80, 4, 14),
    ("open_shadow175_4px", "adaptive", 175, 4, 14),
}

EXPECTED_FLOOD_COLUMNS = [
    "test_case",
    "tick",
    "total_mass_m",
    "rel_mass_error_pct",
    "head_std_m",
    "wall_seepage_m",
]

EXPECTED_FLOOD_CASES = {"flat_basin", "solid_barrier"}
EXPECTED_FLOOD_TICKS = [1, 20, 40, 60, 80, 100, 120, 140, 160, 180, 200]


def generate_seed_set(base_seed: int, count: int = 100) -> list[int]:
    return [((base_seed + 7919 * i) & 0xFFFFFFFF) for i in range(count)]


def validate_seed_sets(s1: list[int], s2: list[int], expected_count: int = 100) -> None:
    if len(s1) != expected_count or len(set(s1)) != expected_count:
        raise AssertionError(f"Primary seed set S1 must have {expected_count} distinct seeds.")
    if len(s2) != expected_count or len(set(s2)) != expected_count:
        raise AssertionError(f"Held-out seed set S2 must have {expected_count} distinct seeds.")
    overlap = set(s1).intersection(set(s2))
    if overlap:
        raise AssertionError(
            f"Primary S1 and held-out S2 seed sets must be disjoint; found {len(overlap)} overlapping seeds."
        )


def load_scenario_defaults(root: Path) -> dict[str, dict[str, Any]]:
    defaults: dict[str, dict[str, Any]] = {}
    for sc in VALID_SCENARIOS:
        sc_path = root / "app" / "src" / "scenarios" / f"{sc}.json"
        data = json.loads(sc_path.read_text(encoding="utf-8"))
        defaults[sc] = {
            "defaultAgents": int(data["defaultAgents"]),
            **data["defaultParams"],
        }
    return defaults


def _assert_integer_values(rel_path: str, col: str, vals: np.ndarray) -> None:
    if not np.all(np.isfinite(vals)):
        raise AssertionError(f"{rel_path}: non-finite values in integer column {col}")
    if not np.all(np.abs(vals - np.round(vals)) <= 1e-9):
        raise AssertionError(f"{rel_path}: non-integer values detected in column {col}")


def _validate_exit_group_counts(rel_path: str, df: pd.DataFrame) -> None:
    for idx, row in df.iterrows():
        raw = row["exit_group_counts"]
        if pd.isna(raw) or not isinstance(raw, str) or not raw.strip():
            raise AssertionError(f"{rel_path} row {idx}: missing or invalid exit_group_counts")
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise AssertionError(f"{rel_path} row {idx}: invalid JSON in exit_group_counts: {exc}") from exc
        if not isinstance(parsed, dict):
            raise AssertionError(f"{rel_path} row {idx}: exit_group_counts must be a JSON object")
        total = 0
        for key, val in parsed.items():
            if not isinstance(key, str) or not key:
                raise AssertionError(f"{rel_path} row {idx}: invalid exit group key {key!r}")
            if isinstance(val, bool) or not isinstance(val, int) or val < 0:
                raise AssertionError(
                    f"{rel_path} row {idx}: exit_group_counts[{key!r}] must be a non-negative int, got {val!r}"
                )
            total += val
        expected_evac = int(row["evacuated_count"])
        if total != expected_evac:
            raise AssertionError(
                f"{rel_path} row {idx}: sum(exit_group_counts)={total} != evacuated_count={expected_evac}"
            )


def validate_simulation_dataframe(rel_path: str, df: pd.DataFrame, expected_n: int | None = None) -> None:
    """Validate schema, numeric integrity, physical laws, flags, and experimental design for one simulation CSV."""
    if expected_n is not None and len(df) != expected_n:
        raise AssertionError(f"{rel_path}: expected {expected_n} rows, found {len(df)}")

    required_cols = BASE_COLUMNS + EXTRA_COLUMNS.get(rel_path, [])
    missing_cols = [c for c in required_cols if c not in df.columns]
    if missing_cols:
        raise AssertionError(f"{rel_path}: missing required columns {missing_cols}")

    if df[required_cols].isna().any().any():
        bad_cols = [c for c in required_cols if df[c].isna().any()]
        raise AssertionError(f"{rel_path}: contains missing/NaN values in columns {bad_cols}")

    numeric_cols = list(NUMERIC_COLUMNS)
    for col in EXTRA_COLUMNS.get(rel_path, []):
        if col != "exit_group_counts":
            numeric_cols.append(col)

    for col in numeric_cols:
        vals = pd.to_numeric(df[col], errors="raise").to_numpy(dtype=float)
        if not np.all(np.isfinite(vals)):
            raise AssertionError(f"{rel_path}: non-finite values in {col}")
        if col in INT_COLUMNS or col == "reroute_interval":
            _assert_integer_values(rel_path, col, vals)

    # Boolean columns
    for bcol in ("reached_95", "reached_100"):
        norm_b = df[bcol].astype(str).str.lower()
        if not norm_b.isin(VALID_BOOLEANS).all():
            raise AssertionError(f"{rel_path}: invalid boolean values in {bcol}")

    r95 = df["reached_95"].astype(str).str.lower() == "true"
    r100 = df["reached_100"].astype(str).str.lower() == "true"

    # Categorical domain checks
    bad_sc = set(df["scenario_id"].unique()) - VALID_SCENARIOS
    if bad_sc:
        raise AssertionError(f"{rel_path}: invalid scenario_ids {sorted(bad_sc)}")
    if rel_path in EXPECTED_MODES:
        observed_modes = set(df["mode"].unique())
        if observed_modes != EXPECTED_MODES[rel_path]:
            raise AssertionError(
                f"{rel_path}: mode set mismatch; expected {sorted(EXPECTED_MODES[rel_path])}, "
                f"found {sorted(observed_modes)}"
            )

    # Non-negativity & physical conservation
    n_ag = pd.to_numeric(df["agents_total"]).to_numpy(dtype=float)
    evac = pd.to_numeric(df["evacuated_count"]).to_numpy(dtype=float)
    trap = pd.to_numeric(df["trapped_count"]).to_numpy(dtype=float)
    if np.any(n_ag <= 0):
        raise AssertionError(f"{rel_path}: agents_total must be > 0")
    if np.any(evac < 0) or np.any(trap < 0):
        raise AssertionError(f"{rel_path}: evacuated_count and trapped_count must be >= 0")
    if np.any(evac + trap > n_ag):
        raise AssertionError(f"{rel_path}: conservation violation (evacuated_count + trapped_count > agents_total)")

    # Safe evacuation rate consistency (2-dp in benchmark_results.csv, 4-dp in data/*.csv)
    safe_rate = pd.to_numeric(df["safe_evac_rate_pct"]).to_numpy(dtype=float)
    expected_safe = 100.0 * evac / n_ag
    safe_tol = 0.0051 if rel_path == "app/benchmark_results.csv" else 0.00051
    max_safe_err = float(np.max(np.abs(safe_rate - expected_safe)))
    if max_safe_err > safe_tol:
        raise AssertionError(
            f"{rel_path}: safe_evac_rate_pct inconsistent with 100*E/N (max err={max_safe_err:.6f} > tol={safe_tol})"
        )

    # Tick-second consistency & horizon bounds
    t95 = pd.to_numeric(df["t95_ticks"]).to_numpy(dtype=float)
    t95s = pd.to_numeric(df["t95_seconds"]).to_numpy(dtype=float)
    t100 = pd.to_numeric(df["t100_ticks"]).to_numpy(dtype=float)
    t100s = pd.to_numeric(df["t100_seconds"]).to_numpy(dtype=float)

    if np.any(np.abs(t95s - TICK_SECONDS * t95) > 1e-6):
        raise AssertionError(f"{rel_path}: t95_seconds != 0.5 * t95_ticks")
    if np.any(np.abs(t100s - TICK_SECONDS * t100) > 1e-6):
        raise AssertionError(f"{rel_path}: t100_seconds != 0.5 * t100_ticks")
    if np.any((t95 < 0) | (t95 > MAX_TICKS)) or np.any((t100 < 0) | (t100 > MAX_TICKS)):
        raise AssertionError(f"{rel_path}: event ticks out of [0, {MAX_TICKS}] horizon")
    if np.any(t95 > t100):
        raise AssertionError(f"{rel_path}: t95_ticks > t100_ticks")

    # Completion flag consistency against 280-tick administrative horizon
    if np.any((~r95.to_numpy()) & (t95 != MAX_TICKS)):
        raise AssertionError(f"{rel_path}: reached_95=false must have t95_ticks == {MAX_TICKS}")
    if np.any((~r100.to_numpy()) & (t100 != MAX_TICKS)):
        raise AssertionError(f"{rel_path}: reached_100=false must have t100_ticks == {MAX_TICKS}")
    if np.any(r100.to_numpy() & (~r95.to_numpy())):
        raise AssertionError(f"{rel_path}: reached_100=true requires reached_95=true")
    if np.any(r95.to_numpy() & (expected_safe < 95.0 - 1e-9)):
        raise AssertionError(f"{rel_path}: reached_95=true but final evacuated rate < 95%")
    if np.any(r100.to_numpy() & (evac != n_ag)):
        raise AssertionError(f"{rel_path}: reached_100=true but evacuated_count != agents_total")

    # Non-negative continuous telemetry fields
    for col in (
        "peak_bottleneck_density_agents_m2",
        "congested_agent_ticks_per_agent",
        "mean_stage1_ms",
        "mean_stage2_ms",
        "mean_stage3_ms",
    ):
        if np.any(pd.to_numeric(df[col]).to_numpy(dtype=float) < 0.0):
            raise AssertionError(f"{rel_path}: negative values in {col}")

    # Dataset-specific parameter & design validations
    if rel_path == "data/ablation_5mode.csv":
        _validate_exit_group_counts(rel_path, df)
    elif rel_path == "data/sweep_reroute_k.csv":
        ks = set(int(v) for v in pd.to_numeric(df["reroute_interval"]).unique())
        if ks != EXPECTED_K_VALUES:
            raise AssertionError(
                f"{rel_path}: reroute_interval grid mismatch; expected {sorted(EXPECTED_K_VALUES)}, found {sorted(ks)}"
            )
    elif rel_path == "data/sweep_crowd_N.csv":
        ns = set(int(v) for v in pd.to_numeric(df["agents_total"]).unique())
        if ns != EXPECTED_N_VALUES:
            raise AssertionError(
                f"{rel_path}: agents_total grid mismatch; expected {sorted(EXPECTED_N_VALUES)}, found {sorted(ns)}"
            )
    elif rel_path == "data/sweep_lambda_mu.csv":
        if set(df["scenario_id"].unique()) != {"kv_school_campus"}:
            raise AssertionError(f"{rel_path}: expected scenario_id == kv_school_campus only")
        lams = set(round(float(v), 6) for v in pd.to_numeric(df["lambda"]).unique())
        mus = set(round(float(v), 6) for v in pd.to_numeric(df["mu"]).unique())
        if lams != EXPECTED_LAMBDA_VALUES or mus != EXPECTED_MU_VALUES:
            raise AssertionError(
                f"{rel_path}: (lambda, mu) grid mismatch; got lambdas={sorted(lams)}, mus={sorted(mus)}"
            )
    elif rel_path == "data/val_holdout_seeds.csv":
        for pcol in ("alpha", "beta", "lambda", "mu", "h_crit"):
            if np.any(pd.to_numeric(df[pcol]).to_numpy(dtype=float) < 0.0):
                raise AssertionError(f"{rel_path}: negative parameter values in {pcol}")
        if np.any(pd.to_numeric(df["reroute_interval"]).to_numpy(dtype=float) < 1.0):
            raise AssertionError(f"{rel_path}: reroute_interval must be >= 1")


def _validate_cv_dataframe(
    rel_path: str,
    df: pd.DataFrame,
    expected_rows: int,
    expected_configs: set[tuple[str, str, int, int, int]],
) -> None:
    if len(df) != expected_rows:
        raise AssertionError(f"{rel_path}: expected {expected_rows} rows, found {len(df)}")
    missing = [c for c in EXPECTED_CV_COLUMNS if c not in df.columns]
    if missing:
        raise AssertionError(f"{rel_path}: missing columns {missing}")
    if df[EXPECTED_CV_COLUMNS].isna().any().any():
        raise AssertionError(f"{rel_path}: contains NaN/missing values")

    configs = set()
    for idx, row in df.iterrows():
        cond = str(row["condition"])
        method = str(row["method"])
        drop = int(row["shadow_drop"])
        stroke = int(row["stroke_px"])
        bias = int(row["bias_pct"])
        configs.add((cond, method, drop, stroke, bias))

        if method not in {"otsu", "adaptive"}:
            raise AssertionError(f"{rel_path} row {idx}: invalid method {method!r}")
        if drop < 0 or stroke < 1 or bias < 0:
            raise AssertionError(f"{rel_path} row {idx}: invalid rendering/threshold parameters")

        p = float(row["precision"])
        r = float(row["recall"])
        f1 = float(row["f1"])
        iou = float(row["iou"])
        bfs = float(row["bfs_reachable_pct"])
        for name, val in (("precision", p), ("recall", r), ("f1", f1), ("iou", iou)):
            if not math.isfinite(val) or not (0.0 <= val <= 1.0):
                raise AssertionError(f"{rel_path} row {idx}: {name}={val} outside [0, 1]")
        if not math.isfinite(bfs) or not (0.0 <= bfs <= 100.0):
            raise AssertionError(f"{rel_path} row {idx}: bfs_reachable_pct={bfs} outside [0, 100]")

        expected_f1 = (2.0 * p * r / (p + r)) if (p + r) > 0 else 0.0
        if abs(f1 - expected_f1) > 2e-3:
            raise AssertionError(
                f"{rel_path} row {idx}: f1={f1:.4f} inconsistent with 2PR/(P+R)={expected_f1:.4f}"
            )
        denom_iou = p + r - p * r
        expected_iou = (p * r / denom_iou) if denom_iou > 0 else 0.0
        if abs(iou - expected_iou) > 2e-3:
            raise AssertionError(
                f"{rel_path} row {idx}: iou={iou:.4f} inconsistent with PR/(P+R-PR)={expected_iou:.4f}"
            )

    if configs != expected_configs:
        raise AssertionError(
            f"{rel_path}: configuration set mismatch; missing={sorted(expected_configs - configs)}, "
            f"extra={sorted(configs - expected_configs)}"
        )


def validate_synthetic_cv(root: Path, df: pd.DataFrame | None = None) -> dict[str, Any]:
    """Validate data/val_cv_synthetic.csv (internal synthetic verification, NOT real photos)."""
    rel_path = "data/val_cv_synthetic.csv"
    if df is None:
        full_path = root / rel_path
        if not full_path.exists():
            raise FileNotFoundError(f"Missing synthetic CV dataset: {rel_path}")
        df = pd.read_csv(full_path)

    _validate_cv_dataframe(rel_path, df, expected_rows=8, expected_configs=EXPECTED_CV_CONFIGS)

    return {
        "dataset": rel_path,
        "evidence_tier": "internal_synthetic_verification",
        "rows": int(len(df)),
        "columns": list(df.columns),
        "methods": sorted(df["method"].unique().tolist()),
        "shadow_drops": sorted(int(v) for v in df["shadow_drop"].unique()),
        "stroke_widths_px": sorted(int(v) for v in df["stroke_px"].unique()),
        "bfs_reachable_pct_min": float(df["bfs_reachable_pct"].min()),
        "bfs_reachable_pct_max": float(df["bfs_reachable_pct"].max()),
        "note": (
            "Synthetic 360x240->60x40 renders only (not real photographed floorplans). "
            "bfs_reachable_pct=0.0 reflects the closed-border synthetic fixture with no open outer doorway gap."
        ),
    }


def validate_synthetic_cv_open_doorway(root: Path, df: pd.DataFrame | None = None) -> dict[str, Any]:
    """Validate data/val_cv_open_doorway_synthetic.csv (positive BFS reachability synthetic check)."""
    rel_path = "data/val_cv_open_doorway_synthetic.csv"
    if df is None:
        full_path = root / rel_path
        if not full_path.exists():
            raise FileNotFoundError(f"Missing synthetic open-doorway CV dataset: {rel_path}")
        df = pd.read_csv(full_path)

    _validate_cv_dataframe(
        rel_path, df, expected_rows=4, expected_configs=EXPECTED_CV_OPEN_DOORWAY_CONFIGS
    )
    min_bfs = float(df["bfs_reachable_pct"].min())
    if min_bfs <= 0.0:
        raise AssertionError(
            f"{rel_path}: expected positive BFS reachability on open-doorway fixture, got min={min_bfs}"
        )

    return {
        "dataset": rel_path,
        "evidence_tier": "internal_synthetic_verification",
        "rows": int(len(df)),
        "columns": list(df.columns),
        "methods": sorted(df["method"].unique().tolist()),
        "shadow_drops": sorted(int(v) for v in df["shadow_drop"].unique()),
        "stroke_widths_px": sorted(int(v) for v in df["stroke_px"].unique()),
        "bfs_reachable_pct_min": min_bfs,
        "bfs_reachable_pct_max": float(df["bfs_reachable_pct"].max()),
        "note": (
            "Separate synthetic 360x240->60x40 renders with two 3-cell outer doorway openings "
            "exercising autoBorderDoors and positive BFS reachability (not real photographed floorplans)."
        ),
    }


def validate_synthetic_flood(root: Path, df: pd.DataFrame | None = None) -> dict[str, Any]:
    """Validate data/val_flood_ca_200ticks.csv (internal synthetic hydrostatic check)."""
    rel_path = "data/val_flood_ca_200ticks.csv"
    if df is None:
        full_path = root / rel_path
        if not full_path.exists():
            raise FileNotFoundError(f"Missing synthetic flood dataset: {rel_path}")
        df = pd.read_csv(full_path)

    if len(df) != 22:
        raise AssertionError(f"{rel_path}: expected 22 rows, found {len(df)}")
    missing = [c for c in EXPECTED_FLOOD_COLUMNS if c not in df.columns]
    if missing:
        raise AssertionError(f"{rel_path}: missing columns {missing}")
    if df[EXPECTED_FLOOD_COLUMNS].isna().any().any():
        raise AssertionError(f"{rel_path}: contains NaN/missing values")

    cases = set(df["test_case"].unique())
    if cases != EXPECTED_FLOOD_CASES:
        raise AssertionError(
            f"{rel_path}: test_case mismatch; expected {sorted(EXPECTED_FLOOD_CASES)}, found {sorted(cases)}"
        )

    for col in ("tick", "total_mass_m", "rel_mass_error_pct", "head_std_m", "wall_seepage_m"):
        vals = pd.to_numeric(df[col], errors="raise").to_numpy(dtype=float)
        if not np.all(np.isfinite(vals)):
            raise AssertionError(f"{rel_path}: non-finite values in {col}")
        if np.any(vals < 0.0):
            raise AssertionError(f"{rel_path}: negative values in {col}")

    for tc in sorted(EXPECTED_FLOOD_CASES):
        sub = df[df["test_case"] == tc]
        ticks = [int(v) for v in sub["tick"].tolist()]
        if ticks != EXPECTED_FLOOD_TICKS:
            raise AssertionError(
                f"{rel_path} ({tc}): tick sequence mismatch; expected {EXPECTED_FLOOD_TICKS}, found {ticks}"
            )
        max_rel_err = float(pd.to_numeric(sub["rel_mass_error_pct"]).max())
        max_seep = float(pd.to_numeric(sub["wall_seepage_m"]).max())
        if max_rel_err >= 1e-4:
            raise AssertionError(f"{rel_path} ({tc}): rel_mass_error_pct={max_rel_err} exceeds 1e-4% ceiling")
        if max_seep != 0.0:
            raise AssertionError(f"{rel_path} ({tc}): wall_seepage_m={max_seep} violates wall impermeability")

    return {
        "dataset": rel_path,
        "evidence_tier": "internal_synthetic_verification",
        "rows": int(len(df)),
        "columns": list(df.columns),
        "test_cases": sorted(cases),
        "ticks_checked": EXPECTED_FLOOD_TICKS,
        "max_rel_mass_error_pct": float(pd.to_numeric(df["rel_mass_error_pct"]).max()),
        "max_wall_seepage_m": float(pd.to_numeric(df["wall_seepage_m"]).max()),
        "note": (
            "Closed-boundary hydrostatic conservation check only (zero rain, zero exits). "
            "Does not constitute external shallow-water hydrodynamic solver validation."
        ),
    }


def effective_config_key(
    rel_path: str, row: pd.Series, sc_defaults: dict[str, dict[str, Any]]
) -> tuple[Any, ...]:
    """
    Compute the effective simulation parameter tuple:
    (scenario_id, seed, routing_mode, agent_count, alpha, beta, lambda, mu, hCrit, rerouteInterval)
    Static routing ignores dynamic weights (lambda, mu) and rerouteInterval.
    """
    sc = str(row["scenario_id"])
    d = sc_defaults[sc]
    seed = int(row["seed"])
    n_agents = int(row["agents_total"])
    mode = str(row["mode"])

    alpha = float(d["alpha"])
    beta = float(d["beta"])
    lam = float(d["lambda"])
    mu = float(d["mu"])
    h_crit = float(d["hCrit"])
    k = int(d["rerouteInterval"])
    routing_mode = "dynamic"

    if mode in ("static", "static_pef"):
        routing_mode = "static"
    elif mode == "static_no_pef":
        routing_mode = "static"
        alpha = 0.0
        beta = 0.0
    elif mode == "hazard_only":
        routing_mode = "dynamic"
        mu = 0.0
    elif mode == "crowd_only":
        routing_mode = "dynamic"
        lam = 0.0
    elif mode == "dynamic_tuned":
        routing_mode = "dynamic"
    elif mode == "dynamic_universal":
        routing_mode = "dynamic"
        alpha = float(row["alpha"])
        beta = float(row["beta"])
        lam = float(row["lambda"])
        mu = float(row["mu"])
        h_crit = float(row["h_crit"])
        k = int(row["reroute_interval"])

    if rel_path == "data/sweep_reroute_k.csv":
        k = int(row["reroute_interval"])
    elif rel_path == "data/sweep_lambda_mu.csv":
        lam = float(row["lambda"])
        mu = float(row["mu"])

    # Static routing computes Phi_exit once at t=0 with lambda=0, mu=0 and ignores rerouteInterval
    if routing_mode == "static":
        eff_lam = 0.0
        eff_mu = 0.0
        eff_k = 0
    else:
        eff_lam = round(lam, 6)
        eff_mu = round(mu, 6)
        eff_k = k

    return (
        sc,
        seed,
        routing_mode,
        n_agents,
        round(alpha, 6),
        round(beta, 6),
        eff_lam,
        eff_mu,
        round(h_crit, 6),
        eff_k,
    )


def validate_all(root: Path) -> dict[str, Any]:
    s1 = generate_seed_set(202627, 100)
    s2 = generate_seed_set(900001, 100)
    validate_seed_sets(s1, s2, expected_count=100)

    sc_defaults = load_scenario_defaults(root)
    dfs: dict[str, pd.DataFrame] = {}
    dataset_reports: dict[str, Any] = {}

    for rel_path, expected_n in EXPECTED_ROWS.items():
        full_path = root / rel_path
        if not full_path.exists():
            raise FileNotFoundError(f"Missing required dataset: {rel_path}")
        df = pd.read_csv(full_path)
        validate_simulation_dataframe(rel_path, df, expected_n=expected_n)

        dfs[rel_path] = df
        dataset_reports[rel_path] = {
            "rows": int(len(df)),
            "columns": list(df.columns),
            "scenarios": sorted(df["scenario_id"].unique().tolist()),
            "modes": sorted(df["mode"].unique().tolist()),
            "unique_seeds": int(df["seed"].nunique()),
        }

    # Verify exact seed assignments per dataset
    if set(dfs["app/benchmark_results.csv"]["seed"]) != set(s1):
        raise AssertionError("app/benchmark_results.csv seed set does not match S1[0..99]")
    if set(dfs["data/ablation_5mode.csv"]["seed"]) != set(s1):
        raise AssertionError("data/ablation_5mode.csv seed set does not match S1[0..99]")
    if set(dfs["data/sweep_reroute_k.csv"]["seed"]) != set(s1[:20]):
        raise AssertionError("data/sweep_reroute_k.csv seed set does not match S1[0..19]")
    if set(dfs["data/sweep_crowd_N.csv"]["seed"]) != set(s1[:15]):
        raise AssertionError("data/sweep_crowd_N.csv seed set does not match S1[0..14]")
    if set(dfs["data/sweep_lambda_mu.csv"]["seed"]) != set(s1[:15]):
        raise AssertionError("data/sweep_lambda_mu.csv seed set does not match S1[0..14]")
    if set(dfs["data/val_holdout_seeds.csv"]["seed"]) != set(s2):
        raise AssertionError("data/val_holdout_seeds.csv seed set does not match S2[0..99]")

    # Cross-dataset consistency: benchmark_results.csv vs ablation_5mode.csv (static_pef & dynamic)
    df_b = dfs["app/benchmark_results.csv"].copy()
    df_a = dfs["data/ablation_5mode.csv"].copy()
    df_a_sub = df_a[df_a["mode"].isin(["static_pef", "dynamic"])].copy()
    df_a_sub["mode_cmp"] = df_a_sub["mode"].replace({"static_pef": "static"})
    df_b["mode_cmp"] = df_b["mode"]

    merged = pd.merge(
        df_b,
        df_a_sub,
        on=["scenario_id", "seed", "mode_cmp"],
        suffixes=("_bench", "_abl"),
    )
    if len(merged) != 600:
        raise AssertionError(
            f"Expected 600 matched pairs between benchmark and ablation, got {len(merged)}"
        )

    for exact_col in [
        "evacuated_count",
        "trapped_count",
        "t95_ticks",
        "t100_ticks",
        "reached_95",
        "reached_100",
    ]:
        c_b = merged[f"{exact_col}_bench"].astype(str).str.lower()
        c_a = merged[f"{exact_col}_abl"].astype(str).str.lower()
        if not (c_b == c_a).all():
            raise AssertionError(f"Cross-dataset mismatch in {exact_col}")

    max_safe_diff = float(
        (merged["safe_evac_rate_pct_bench"] - merged["safe_evac_rate_pct_abl"]).abs().max()
    )
    if max_safe_diff > 0.0051:
        raise AssertionError(
            f"safe_evac_rate_pct diff exceeded 2-decimal rounding tolerance: {max_safe_diff}"
        )

    max_rho_diff = float(
        (
            merged["peak_bottleneck_density_agents_m2_bench"]
            - merged["peak_bottleneck_density_agents_m2_abl"]
        )
        .abs()
        .max()
    )
    max_cong_diff = float(
        (
            merged["congested_agent_ticks_per_agent_bench"]
            - merged["congested_agent_ticks_per_agent_abl"]
        )
        .abs()
        .max()
    )
    if max_rho_diff > 1e-4 or max_cong_diff > 1e-4:
        raise AssertionError(
            f"Cross-dataset density/congestion mismatch: rho={max_rho_diff}, cong={max_cong_diff}"
        )

    # Effective configuration accounting
    seen_configs: set[tuple[Any, ...]] = set()
    accounting_breakdown: list[dict[str, Any]] = []
    total_exec = 0

    for rel_path in EXPECTED_ROWS:
        df = dfs[rel_path]
        keys = [effective_config_key(rel_path, row, sc_defaults) for _, row in df.iterrows()]
        if len(set(keys)) != len(keys):
            raise AssertionError(f"{rel_path}: duplicate effective configurations within file!")
        new_unique = sum(1 for k in keys if k not in seen_configs)
        reused = len(keys) - new_unique
        seen_configs.update(keys)
        total_exec += len(keys)
        accounting_breakdown.append(
            {
                "dataset": rel_path,
                "executed_rows": len(keys),
                "new_unique_configs": new_unique,
                "reused_configs": reused,
            }
        )

    # Synthetic verification datasets (internal computational checks)
    cv_audit = validate_synthetic_cv(root)
    cv_open_audit = validate_synthetic_cv_open_doorway(root)
    flood_audit = validate_synthetic_flood(root)
    v13_audit = validate_v13_datasets(root)

    audit = {
        "total_executed_rows": total_exec,
        "unique_configurations": len(seen_configs),
        "repeated_executions": total_exec - len(seen_configs),
        "accounting_breakdown": accounting_breakdown,
        "seed_sets": {
            "S1_count": len(s1),
            "S1_range": [s1[0], s1[-1]],
            "S2_count": len(s2),
            "S2_range": [s2[0], s2[-1]],
            "disjoint": True,
        },
        "cross_dataset_consistency": {
            "matched_pairs": int(len(merged)),
            "exact_integer_and_tick_match": True,
            "max_safe_evac_rate_pct_rounding_diff": round(max_safe_diff, 6),
            "max_peak_rho_diff": round(max_rho_diff, 6),
            "max_congested_ticks_diff": round(max_cong_diff, 6),
        },
        "datasets": dataset_reports,
        "synthetic_verification": {
            "cv_synthetic": cv_audit,
            "cv_open_doorway_synthetic": cv_open_audit,
            "flood_ca_200ticks": flood_audit,
        },
        "v13_extensions": v13_audit,
    }
    return audit


V13_POLICY_SET = {
    "legacy_static",
    "static_closure_aware",
    "replan_on_closure",
    "periodic_zero_weight",
    "dynamic",
}


def _validate_v13_sim_csv(rel_path: str, df: pd.DataFrame, expected_rows: int, scenarios: set[str], policies: set[str], kernels: set[str], expected_seeds: set[int]) -> dict[str, Any]:
    if len(df) != expected_rows:
        raise AssertionError(f"{rel_path}: expected {expected_rows} rows, found {len(df)}")
    req = [
        "scenario_id", "trial", "seed", "policy", "density_kernel",
        "agents_total", "evacuated_count", "trapped_count", "unresolved_count", "unresolved_pct",
        "safe_evac_rate_pct", "t95_ticks", "t95_seconds", "t100_ticks", "t100_seconds",
        "reached_95", "reached_100", "peak_bottleneck_density_agents_m2",
        "congested_agent_ticks_per_agent", "reroute_events",
        "mean_stage1_ms", "mean_stage2_ms", "mean_stage3_ms",
    ]
    missing = [c for c in req if c not in df.columns]
    if missing:
        raise AssertionError(f"{rel_path}: missing columns {missing}")
    if df[req].isna().any().any():
        raise AssertionError(f"{rel_path}: contains NaN values")
    if set(df["scenario_id"].unique()) != scenarios:
        raise AssertionError(f"{rel_path}: scenario mismatch {set(df['scenario_id'].unique())} != {scenarios}")
    if set(df["policy"].unique()) != policies:
        raise AssertionError(f"{rel_path}: policy mismatch {set(df['policy'].unique())} != {policies}")
    if set(df["density_kernel"].unique()) != kernels:
        raise AssertionError(f"{rel_path}: density_kernel mismatch {set(df['density_kernel'].unique())} != {kernels}")
    if set(df["seed"].astype(int).unique()) != expected_seeds:
        raise AssertionError(f"{rel_path}: seed set mismatch")
    evac = df["evacuated_count"].to_numpy(dtype=int)
    trap = df["trapped_count"].to_numpy(dtype=int)
    unres = df["unresolved_count"].to_numpy(dtype=int)
    tot = df["agents_total"].to_numpy(dtype=int)
    if not np.all(evac + trap + unres == tot):
        raise AssertionError(f"{rel_path}: E + T + U != agents_total conservation failure")
    if not np.all((evac >= 0) & (trap >= 0) & (unres >= 0)):
        raise AssertionError(f"{rel_path}: negative counts found")
    return {
        "rows": int(len(df)),
        "scenarios": sorted(scenarios),
        "policies": sorted(policies),
        "kernels": sorted(kernels),
        "max_unresolved_mean": round(float(unres.mean()), 4),
    }


def validate_v13_datasets(root: Path) -> dict[str, Any]:
    """Validate optional v1.3.0 extension CSVs when present on disk."""
    s1 = set(generate_seed_set(202627, 100))
    s2 = set(generate_seed_set(900001, 100))
    out: dict[str, Any] = {}

    fb = root / "data" / "v13_fair_baselines.csv"
    if fb.exists():
        out["v13_fair_baselines"] = _validate_v13_sim_csv(
            "data/v13_fair_baselines.csv",
            pd.read_csv(fb),
            1500,
            VALID_SCENARIOS,
            V13_POLICY_SET,
            {"walkable_only"},
            s1,
        )

    ul = root / "data" / "v13_unseen_layouts.csv"
    if ul.exists():
        out["v13_unseen_layouts"] = _validate_v13_sim_csv(
            "data/v13_unseen_layouts.csv",
            pd.read_csv(ul),
            1500,
            {"phc_clinic_fire_test", "hostel_corridor_fire_test", "coastal_bazaar_flood_test"},
            V13_POLICY_SET,
            {"walkable_only"},
            s2,
        )

    da = root / "data" / "v13_density_ab.csv"
    if da.exists():
        out["v13_density_ab"] = _validate_v13_sim_csv(
            "data/v13_density_ab.csv",
            pd.read_csv(da),
            1200,
            VALID_SCENARIOS,
            {"static_closure_aware", "dynamic"},
            {"fixed_3x3", "walkable_only"},
            s1,
        )

    vs = root / "data" / "v13_verification_standards.csv"
    if vs.exists():
        dvs = pd.read_csv(vs)
        if len(dvs) != 9 or dvs.isna().any().any():
            raise AssertionError("data/v13_verification_standards.csv invalid")
        out["v13_verification_standards"] = {
            "rows": int(len(dvs)),
            "passed": int((dvs["passed"].astype(str).str.lower() == "true").sum()),
        }

    fd = root / "data" / "v13_flow_density.csv"
    if fd.exists():
        dfd = pd.read_csv(fd, keep_default_na=False)
        if len(dfd) != 13:
            raise AssertionError("data/v13_flow_density.csv expected 13 rows")
        out["v13_flow_density"] = {"rows": int(len(dfd))}

    jps = root / "data" / "v13_jupedsim_comparison.csv"
    bas = root / "data" / "v13_basics_zero_hazard.csv"
    if jps.exists() and bas.exists():
        dj = pd.read_csv(jps)
        db = pd.read_csv(bas)
        if len(dj) != 10 or len(db) != 10 or set(dj["seed"]) != set(db["seed"]):
            raise AssertionError("JuPedSim vs BASICs paired comparison seed/row mismatch")
        out["v13_jupedsim_comparison"] = {"rows": 10}

    return out


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    audit = validate_all(root)
    out_path = root / "analysis" / "dataset_audit.json"
    out_path.write_text(json.dumps(audit, indent=2, allow_nan=False) + "\n", encoding="utf-8")

    print("Dataset Validation: PASS")
    print(f"Total executed rows : {audit['total_executed_rows']}")
    print(f"Unique configs      : {audit['unique_configurations']}")
    print(f"Repeated executions : {audit['repeated_executions']}")
    for row in audit["accounting_breakdown"]:
        print(
            f"  - {row['dataset']:30s} | exec={row['executed_rows']:4d} | "
            f"new={row['new_unique_configs']:4d} | reused={row['reused_configs']:3d}"
        )
    cv = audit["synthetic_verification"]["cv_synthetic"]
    cvo = audit["synthetic_verification"]["cv_open_doorway_synthetic"]
    fl = audit["synthetic_verification"]["flood_ca_200ticks"]
    print(f"Synthetic CV check  : PASS ({cv['rows']} rows, bfs_reachable_pct=[{cv['bfs_reachable_pct_min']}, {cv['bfs_reachable_pct_max']}])")
    print(f"Open-doorway CV chk : PASS ({cvo['rows']} rows, bfs_reachable_pct=[{cvo['bfs_reachable_pct_min']}, {cvo['bfs_reachable_pct_max']}])")
    print(f"Synthetic Flood chk : PASS ({fl['rows']} rows, max_rel_err={fl['max_rel_mass_error_pct']:.4e}%, max_seep={fl['max_wall_seepage_m']})")
    print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
