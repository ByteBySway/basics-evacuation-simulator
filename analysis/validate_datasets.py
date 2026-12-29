#!/usr/bin/env python3
"""
BASICs Dataset Validator & Execution Accounting Auditor

Validates all six experimental CSV datasets, seed-set disjointness (S1 vs S2),
cross-dataset determinism between benchmark_results.csv and ablation_5mode.csv,
and computes exact effective-parameter configuration accounting across all 4,200 rows.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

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

VALID_SCENARIOS = {"kv_school_campus", "odisha_flood_ward", "crowd_hall"}
VALID_BOOLEANS = {"true", "false"}


def generate_seed_set(base_seed: int, count: int = 100) -> list[int]:
    return [((base_seed + 7919 * i) & 0xFFFFFFFF) for i in range(count)]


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
    assert len(set(s1)) == 100 and len(set(s2)) == 100
    assert set(s1).isdisjoint(set(s2)), "Primary S1 and held-out S2 seed sets must be disjoint!"

    sc_defaults = load_scenario_defaults(root)
    dfs: dict[str, pd.DataFrame] = {}
    dataset_reports: dict[str, Any] = {}

    for rel_path, expected_n in EXPECTED_ROWS.items():
        full_path = root / rel_path
        if not full_path.exists():
            raise FileNotFoundError(f"Missing required dataset: {rel_path}")
        df = pd.read_csv(full_path)
        if len(df) != expected_n:
            raise AssertionError(f"{rel_path}: expected {expected_n} rows, found {len(df)}")

        missing_cols = [c for c in BASE_COLUMNS if c not in df.columns]
        if missing_cols:
            raise AssertionError(f"{rel_path}: missing columns {missing_cols}")

        if df[BASE_COLUMNS].isna().any().any():
            raise AssertionError(f"{rel_path}: contains missing/NaN values in base columns")

        for col in NUMERIC_COLUMNS:
            vals = pd.to_numeric(df[col], errors="raise").to_numpy(dtype=float)
            if not np.all(np.isfinite(vals)):
                raise AssertionError(f"{rel_path}: non-finite values in {col}")

        for bcol in ("reached_95", "reached_100"):
            norm_b = df[bcol].astype(str).str.lower()
            if not norm_b.isin(VALID_BOOLEANS).all():
                raise AssertionError(f"{rel_path}: invalid boolean values in {bcol}")

        bad_sc = set(df["scenario_id"].unique()) - VALID_SCENARIOS
        if bad_sc:
            raise AssertionError(f"{rel_path}: invalid scenario_ids {bad_sc}")

        # Conservation check: evacuated + trapped <= agents_total (at t=280 some agents may still be active if uncensored? Wait: active+evac+trap == total)
        if (df["evacuated_count"] + df["trapped_count"] > df["agents_total"]).any():
            raise AssertionError(f"{rel_path}: evacuated + trapped > agents_total")

        dfs[rel_path] = df
        dataset_reports[rel_path] = {
            "rows": int(len(df)),
            "scenarios": sorted(df["scenario_id"].unique().tolist()),
            "modes": sorted(df["mode"].unique().tolist()),
            "unique_seeds": int(df["seed"].nunique()),
        }

    # Verify seed assignments per dataset
    assert set(dfs["app/benchmark_results.csv"]["seed"]) == set(s1)
    assert set(dfs["data/ablation_5mode.csv"]["seed"]) == set(s1)
    assert set(dfs["data/sweep_reroute_k.csv"]["seed"]) == set(s1[:20])
    assert set(dfs["data/sweep_crowd_N.csv"]["seed"]) == set(s1[:15])
    assert set(dfs["data/sweep_lambda_mu.csv"]["seed"]) == set(s1[:15])
    assert set(dfs["data/val_holdout_seeds.csv"]["seed"]) == set(s2)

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
        raise AssertionError(f"Expected 600 matched pairs between benchmark and ablation, got {len(merged)}")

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

    max_safe_diff = float((merged["safe_evac_rate_pct_bench"] - merged["safe_evac_rate_pct_abl"]).abs().max())
    if max_safe_diff > 0.0051:
        raise AssertionError(f"safe_evac_rate_pct diff exceeded 2-decimal rounding tolerance: {max_safe_diff}")

    max_rho_diff = float((merged["peak_bottleneck_density_agents_m2_bench"] - merged["peak_bottleneck_density_agents_m2_abl"]).abs().max())
    max_cong_diff = float((merged["congested_agent_ticks_per_agent_bench"] - merged["congested_agent_ticks_per_agent_abl"]).abs().max())
    if max_rho_diff > 1e-4 or max_cong_diff > 1e-4:
        raise AssertionError(f"Density/congestion mismatch: rho={max_rho_diff}, cong={max_cong_diff}")

    # Effective configuration accounting
    seen_configs: set[tuple[Any, ...]] = set()
    accounting_breakdown: list[dict[str, Any]] = []
    total_exec = 0

    for rel_path in EXPECTED_ROWS:
        df = dfs[rel_path]
        keys = [effective_config_key(rel_path, row, sc_defaults) for _, row in df.iterrows()]
        # Check intra-file uniqueness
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
    }
    return audit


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
        print(f"  - {row['dataset']:30s} | exec={row['executed_rows']:4d} | new={row['new_unique_configs']:4d} | reused={row['reused_configs']:3d}")
    print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
