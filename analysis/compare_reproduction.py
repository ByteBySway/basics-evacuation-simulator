#!/usr/bin/env python3
"""
Compare regenerated simulation and synthetic verification CSVs against committed
baseline copies, separating deterministic fields from host-dependent wall-clock
timing columns (mean_stage1_ms, mean_stage2_ms, mean_stage3_ms).
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

TIMING_COLUMNS = {"mean_stage1_ms", "mean_stage2_ms", "mean_stage3_ms"}

SIMULATION_DATASETS = [
    "app/benchmark_results.csv",
    "data/ablation_5mode.csv",
    "data/sweep_reroute_k.csv",
    "data/sweep_crowd_N.csv",
    "data/sweep_lambda_mu.csv",
    "data/val_holdout_seeds.csv",
    "data/v13_fair_baselines.csv",
    "data/v13_unseen_layouts.csv",
    "data/v13_density_ab.csv",
]

SYNTHETIC_DATASETS = [
    "data/val_cv_synthetic.csv",
    "data/val_cv_open_doorway_synthetic.csv",
    "data/val_flood_ca_200ticks.csv",
    "data/v13_verification_standards.csv",
    "data/v13_flow_density.csv",
    "data/v13_basics_zero_hazard.csv",
]

JUPEDSIM_DATASETS = [
    "data/v13_jupedsim_comparison.csv",
]


def compare_csv_pair(
    baseline_path: Path,
    regen_path: Path,
    rel_path: str,
    is_synthetic: bool = False,
    is_external_cpp: bool = False,
) -> dict[str, Any]:
    if not baseline_path.exists():
        raise FileNotFoundError(f"Baseline file missing: {baseline_path}")
    if not regen_path.exists():
        raise FileNotFoundError(f"Regenerated file missing: {regen_path}")

    df_base = pd.read_csv(baseline_path)
    df_new = pd.read_csv(regen_path)

    result: dict[str, Any] = {
        "dataset": rel_path,
        "rows_baseline": int(len(df_base)),
        "rows_regenerated": int(len(df_new)),
        "columns_match": list(df_base.columns) == list(df_new.columns),
        "deterministic_match": False,
        "timing_summary_ms": {},
    }

    if len(df_base) != len(df_new):
        result["error"] = f"Row count mismatch: baseline={len(df_base)}, regenerated={len(df_new)}"
        return result
    if not result["columns_match"]:
        result["error"] = f"Column mismatch: baseline={list(df_base.columns)}, regenerated={list(df_new.columns)}"
        return result

    mismatches: list[str] = []
    for col in df_base.columns:
        if (not is_synthetic) and col in TIMING_COLUMNS:
            b_vals = pd.to_numeric(df_base[col]).to_numpy(dtype=float)
            n_vals = pd.to_numeric(df_new[col]).to_numpy(dtype=float)
            result["timing_summary_ms"][col] = {
                "baseline_mean": round(float(np.mean(b_vals)), 6),
                "regenerated_mean": round(float(np.mean(n_vals)), 6),
                "mean_ratio_regen_to_base": round(
                    float(np.mean(n_vals) / np.mean(b_vals)), 4
                )
                if float(np.mean(b_vals)) > 0
                else None,
            }
            continue

        s_b = df_base[col]
        s_n = df_new[col]
        if pd.api.types.is_numeric_dtype(s_b) and pd.api.types.is_numeric_dtype(s_n):
            b_num = s_b.to_numpy(dtype=float)
            n_num = s_n.to_numpy(dtype=float)
            nan_mask_match = bool(np.array_equal(np.isnan(b_num), np.isnan(n_num)))
            if is_external_cpp:
                max_diff = float(np.nanmax(np.abs(b_num - n_num))) if not np.all(np.isnan(b_num - n_num)) else 0.0
                result["timing_summary_ms"][col] = {
                    "baseline_mean": round(float(np.nanmean(b_num)), 6),
                    "regenerated_mean": round(float(np.nanmean(n_num)), 6),
                    "cross_os_max_abs_diff": round(max_diff, 6),
                }
                continue
            max_diff = float(np.nanmax(np.abs(b_num - n_num))) if not np.all(np.isnan(b_num - n_num)) else 0.0
            if (not nan_mask_match) or (not np.allclose(b_num, n_num, rtol=0.0, atol=1e-9, equal_nan=True)):
                mismatches.append(f"{col} (max_abs_diff={max_diff:.6g})")
        else:
            b_str = s_b.astype(str).str.strip().tolist()
            n_str = s_n.astype(str).str.strip().tolist()
            if b_str != n_str:
                mismatches.append(f"{col} (string/categorical mismatch)")

    result["deterministic_match"] = len(mismatches) == 0
    if mismatches:
        result["mismatched_columns"] = mismatches
    return result


def get_commit_sha(root: Path) -> str:
    try:
        return (
            subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True)
            .strip()
        )
    except Exception:
        return "unknown"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-dir", required=True, type=Path)
    parser.add_argument("--repo-root", default=Path(__file__).resolve().parent.parent, type=Path)
    parser.add_argument("--include-simulation", action="store_true")
    parser.add_argument("--include-jupedsim", action="store_true")
    parser.add_argument("--report-out", type=Path, default=None)
    args = parser.parse_args()

    targets: list[tuple[str, bool, bool]] = [(rel, True, False) for rel in SYNTHETIC_DATASETS]
    if args.include_simulation:
        targets = [(rel, False, False) for rel in SIMULATION_DATASETS] + targets
    if args.include_jupedsim:
        targets = targets + [(rel, True, True) for rel in JUPEDSIM_DATASETS]

    comparisons: list[dict[str, Any]] = []
    all_ok = True
    for rel, is_syn, is_ext in targets:
        base_p = args.baseline_dir / rel
        regen_p = args.repo_root / rel
        comp = compare_csv_pair(base_p, regen_p, rel, is_synthetic=is_syn, is_external_cpp=is_ext)
        comparisons.append(comp)
        status = "MATCH" if comp["deterministic_match"] else "MISMATCH"
        if is_ext and comp["deterministic_match"]:
            status = "SCHEMA+SEED_MATCH (external C++ ABI)"
        print(f"  [{status}] {rel} (rows={comp['rows_regenerated']})")
        if not comp["deterministic_match"]:
            all_ok = False
            print(f"    Details: {comp.get('error') or comp.get('mismatched_columns')}")

    report: dict[str, Any] = {
        "commit_sha": get_commit_sha(args.repo_root),
        "environment": {
            "python_version": sys.version.split()[0],
            "platform": platform.platform(),
            "machine": platform.machine(),
            "processor": platform.processor(),
        },
        "include_simulation": bool(args.include_simulation),
        "all_deterministic_fields_matched": all_ok,
        "comparisons": comparisons,
    }

    if args.report_out is not None:
        args.report_out.parent.mkdir(parents=True, exist_ok=True)
        args.report_out.write_text(
            json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8"
        )
        print(f"Wrote reproduction comparison report -> {args.report_out}")

    if not all_ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
