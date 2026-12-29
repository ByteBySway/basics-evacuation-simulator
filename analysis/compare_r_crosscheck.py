#!/usr/bin/env python3
"""
Execute analysis/crosscheck_r_survival.R and compare every summary and pointwise
survival estimate / cloglog Greenwood 95% CI against analysis/survival_analysis.py.

Writes:
  - supplementary/r_survival_crosscheck.json  (strict JSON, allow_nan=False)
  - supplementary/r_session_info.txt          (verbatim R sessionInfo())

Run from repository root:
  python analysis/compare_r_crosscheck.py
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ANALYSIS_DIR = Path(__file__).resolve().parent
REPO_ROOT = ANALYSIS_DIR.parent
if str(ANALYSIS_DIR) not in sys.path:
    sys.path.insert(0, str(ANALYSIS_DIR))

import survival_analysis as sa  # noqa: E402

TOL = 1e-12

BOUNDARY_CASES: dict[str, tuple[list[float], list[bool]]] = {
    "below_50pct": ([50, 60, 280, 280, 280], [True, True, False, False, False]),
    "heavily_censored_past_median": (
        [10, 20, 30, 40, 50, 280, 280, 280, 280],
        [True, True, True, True, True, False, False, False, False],
    ),
    "all_events_ties": ([10, 10, 20, 30, 40, 50], [True] * 6),
    "single_tie_zero_gw": ([10, 10, 10], [True] * 3),
    "all_events_12": ([float(x) for x in range(10, 130, 10)], [True] * 12),
    "tied_events_and_censoring": ([10, 10, 20, 20, 30, 40], [True, False, True, False, True, True]),
    "all_censored": ([10, 20, 30], [False, False, False]),
    "exact_half_4": ([10, 20, 30, 40], [True] * 4),
}

FIVE_DYNAMIC_WITH_EVENTS = {
    "kv_school_campus__dynamic__t95_ticks",
    "kv_school_campus__dynamic__t100_ticks",
    "odisha_flood_ward__dynamic__t95_ticks",
    "crowd_hall__dynamic__t95_ticks",
    "crowd_hall__dynamic__t100_ticks",
}


def python_km_curve(times: np.ndarray, events: np.ndarray, alpha: float = 0.05) -> list[tuple[float, float, float | None, float | None]]:
    """Return pointwise (t, S, L, U) matching kaplan_meier_median_greenwood()."""
    t = np.asarray(times, dtype=float)
    e = np.asarray(events, dtype=bool)
    z = float(sa.stats.norm.ppf(1.0 - alpha / 2.0))
    surv = 1.0
    gw = 0.0
    pts: list[tuple[float, float, float | None, float | None]] = []
    for tj in np.sort(np.unique(t[e])):
        at_risk = int(np.sum(t >= tj))
        d_j = int(np.sum((t == tj) & e))
        if at_risk <= 0:
            continue
        surv *= 1.0 - d_j / at_risk
        if at_risk > d_j:
            gw += d_j / (at_risk * (at_risk - d_j))
        if surv >= 1.0 - 1e-15:
            lo: float | None = 1.0
            hi: float | None = 1.0
        elif surv <= 1e-15:
            lo = None
            hi = None
        else:
            log_s = math.log(surv)
            se_cll = math.sqrt(max(0.0, gw)) / abs(log_s)
            cll = math.log(-log_s)
            arg_lo = cll + z * se_cll
            arg_hi = cll - z * se_cll
            lo = 0.0 if arg_lo > 700.0 else math.exp(-math.exp(arg_lo))
            hi = 1.0 if arg_hi < -700.0 else math.exp(-math.exp(arg_hi))
        pts.append((float(tj), float(surv), lo, hi))
    return pts


def parse_opt_float(token: str) -> float | None:
    return None if token == "NA" else float(token)


def classify_summary_diff(name: str, py_tup: tuple[Any, ...], r_tup: tuple[Any, ...]) -> str:
    if py_tup == r_tup:
        return "exact_match"
    py_med, py_lo, py_hi = py_tup
    r_med, r_lo, r_hi = r_tup
    if py_med is None and r_med is None and py_hi is None and r_hi is None and py_lo is None and r_lo is not None:
        return "documented_convention_lcl_when_median_nr"
    if py_med is not None and r_med is not None and py_lo == r_lo and py_hi == r_hi and py_med < r_med:
        return "documented_convention_exact_half_plateau_midpoint"
    return f"unexpected_mismatch({name})"


def assert_numerical_tolerance(
    max_s: float, max_l: float, max_u: float, tol: float = TOL
) -> None:
    """Fail if any pointwise R-vs-Python maximum absolute difference is non-finite or exceeds tol."""
    for label, value in {
        "survival": max_s,
        "lower CI": max_l,
        "upper CI": max_u,
    }.items():
        if not math.isfinite(value) or value > tol:
            raise AssertionError(
                f"{label} comparison exceeded tolerance ({tol}): {value}"
            )


def compare_against_baseline(
    regen: dict[str, Any], baseline: dict[str, Any], diff_tol: float = 1e-14
) -> None:
    """
    Fail if regenerated R cross-check results drift from the committed baseline JSON.
    Ignores only patch-level Python version differences (recorded in logs).
    """
    for key in (
        "r_version",
        "survival_package_version",
        "scope_summary",
        "intentional_convention_differences",
    ):
        if regen.get(key) != baseline.get(key):
            raise AssertionError(
                f"R cross-check baseline mismatch in {key!r}: "
                f"regenerated={regen.get(key)!r} != baseline={baseline.get(key)!r}"
            )

    g_new = regen["global_pointwise_agreement"]
    g_old = baseline["global_pointwise_agreement"]
    for key in ("tolerance", "na_none_mismatches", "unexpected_summary_mismatches"):
        if g_new.get(key) != g_old.get(key):
            raise AssertionError(
                f"R cross-check global mismatch in {key!r}: {g_new.get(key)!r} != {g_old.get(key)!r}"
            )
    for key in ("max_abs_diff_surv", "max_abs_diff_lower", "max_abs_diff_upper"):
        vn, vo = float(g_new[key]), float(g_old[key])
        if not (math.isfinite(vn) and math.isfinite(vo)) or abs(vn - vo) > diff_tol:
            raise AssertionError(
                f"R cross-check global diff drifted in {key!r}: regen={vn} vs baseline={vo} (tol={diff_tol})"
            )

    c_new = regen["cases"]
    c_old = baseline["cases"]
    if len(c_new) != len(c_old):
        raise AssertionError(f"R cross-check case count mismatch: regen={len(c_new)} vs baseline={len(c_old)}")

    for rn, ro in zip(c_new, c_old):
        cname = ro.get("case")
        for key in (
            "case",
            "group",
            "n",
            "events",
            "event_time_points",
            "ends_at_zero_survival",
            "python",
            "r_survfit",
            "summary_comparison",
        ):
            if rn.get(key) != ro.get(key):
                raise AssertionError(
                    f"R cross-check mismatch in case {cname!r} field {key!r}: "
                    f"regen={rn.get(key)!r} != baseline={ro.get(key)!r}"
                )
        for dkey in ("surv", "lower", "upper"):
            vn = float(rn["pointwise_max_abs_diff"][dkey])
            vo = float(ro["pointwise_max_abs_diff"][dkey])
            if not (math.isfinite(vn) and math.isfinite(vo)) or abs(vn - vo) > diff_tol:
                raise AssertionError(
                    f"R cross-check pointwise diff drifted in case {cname!r} ({dkey}): "
                    f"regen={vn} vs baseline={vo} (tol={diff_tol})"
                )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=REPO_ROOT / "supplementary",
        help="Directory to write r_survival_crosscheck.json and r_session_info.txt",
    )
    parser.add_argument(
        "--compare-against",
        type=Path,
        default=None,
        help="Optional committed baseline r_survival_crosscheck.json to compare against",
    )
    args = parser.parse_args()
    r_script = ANALYSIS_DIR / "crosscheck_r_survival.R"
    raw = subprocess.check_output(["Rscript", str(r_script)], cwd=REPO_ROOT, text=True)

    meta: dict[str, str] = {}
    r_summaries: dict[str, dict[str, Any]] = {}
    r_points: dict[str, list[tuple[float, float, float | None, float | None]]] = {}
    session_lines: list[str] = []
    in_session = False

    for line in raw.splitlines():
        if line == "SESSION_INFO_BEGIN":
            in_session = True
            continue
        if line == "SESSION_INFO_END":
            in_session = False
            continue
        if in_session:
            session_lines.append(line)
            continue
        if line.startswith("META|"):
            for kv in line.split("|")[1:]:
                k, v = kv.split("=", 1)
                meta[k] = v
        elif line.startswith("SUMMARY|"):
            _, name, n_s, ev_s, med, lcl, ucl = line.split("|")
            r_summaries[name] = {
                "n": int(n_s),
                "events": int(ev_s),
                "median": parse_opt_float(med),
                "ci_low": parse_opt_float(lcl),
                "ci_high": parse_opt_float(ucl),
            }
        elif line.startswith("POINT|"):
            _, name, tv, sv, lv, uv = line.split("|")
            r_points.setdefault(name, []).append(
                (float(tv), float(sv), parse_opt_float(lv), parse_opt_float(uv))
            )

    # Assemble all 20 cases (8 boundary + 12 benchmark)
    all_inputs: list[tuple[str, str, np.ndarray, np.ndarray]] = []
    for name, (ts, es) in BOUNDARY_CASES.items():
        all_inputs.append((name, "boundary", np.array(ts, float), np.array(es, bool)))

    df = pd.read_csv(REPO_ROOT / "app" / "benchmark_results.csv")
    for sc in sa.SCENARIO_ORDER:
        for mode in ("static", "dynamic"):
            sub = df[(df["scenario_id"] == sc) & (df["mode"] == mode)]
            for col_t, col_e in (("t95_ticks", "reached_95"), ("t100_ticks", "reached_100")):
                all_inputs.append(
                    (
                        f"{sc}__{mode}__{col_t}",
                        "benchmark",
                        sub[col_t].astype(float).to_numpy(),
                        sub[col_e].astype(bool).to_numpy(),
                    )
                )

    case_reports: list[dict[str, Any]] = []
    total_pts_all = 0
    total_pts_boundary = 0
    total_pts_bench_all12 = 0
    total_pts_bench_5dyn = 0
    na_mismatches = 0
    global_max_s = global_max_l = global_max_u = 0.0
    unexpected = 0

    for name, group, t, e in all_inputs:
        py_res = sa.kaplan_meier_median_greenwood(t, e)
        r_res = r_summaries[name]
        py_tup = (py_res["median"], py_res["ci_low"], py_res["ci_high"])
        r_tup = (r_res["median"], r_res["ci_low"], r_res["ci_high"])
        status = classify_summary_diff(name, py_tup, r_tup)
        if status.startswith("unexpected_mismatch"):
            unexpected += 1

        py_pts = python_km_curve(t, e)
        r_pts = r_points.get(name, [])
        if len(py_pts) != len(r_pts):
            raise AssertionError(f"Point count mismatch for {name}: py={len(py_pts)}, r={len(r_pts)}")

        max_s = max_l = max_u = 0.0
        for (pt, ps, pl, pu), (rt, rs, rl, ru) in zip(py_pts, r_pts):
            if abs(pt - rt) > 1e-12:
                raise AssertionError(f"Time mismatch for {name}: py={pt}, r={rt}")
            max_s = max(max_s, abs(ps - rs))
            if (pl is None) != (rl is None) or (pu is None) != (ru is None):
                na_mismatches += 1
            else:
                if pl is not None and rl is not None:
                    max_l = max(max_l, abs(pl - rl))
                if pu is not None and ru is not None:
                    max_u = max(max_u, abs(pu - ru))

        global_max_s = max(global_max_s, max_s)
        global_max_l = max(global_max_l, max_l)
        global_max_u = max(global_max_u, max_u)
        total_pts_all += len(py_pts)
        if group == "boundary":
            total_pts_boundary += len(py_pts)
        else:
            total_pts_bench_all12 += len(py_pts)
            if name in FIVE_DYNAMIC_WITH_EVENTS:
                total_pts_bench_5dyn += len(py_pts)

        case_reports.append(
            {
                "case": name,
                "group": group,
                "n": int(len(t)),
                "events": int(np.sum(e)),
                "event_time_points": int(len(py_pts)),
                "ends_at_zero_survival": bool(py_pts and py_pts[-1][1] <= 1e-15),
                "python": {
                    "median": py_res["median"],
                    "ci_low": py_res["ci_low"],
                    "ci_high": py_res["ci_high"],
                },
                "r_survfit": {
                    "median": r_res["median"],
                    "ci_low": r_res["ci_low"],
                    "ci_high": r_res["ci_high"],
                },
                "summary_comparison": status,
                "pointwise_max_abs_diff": {
                    "surv": max_s,
                    "lower": max_l,
                    "upper": max_u,
                },
            }
        )

    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    session_path = out_dir / "r_session_info.txt"
    session_path.write_text("\n".join(session_lines).strip() + "\n", encoding="utf-8")

    report = {
        "r_version": meta.get("r_version", "unknown"),
        "survival_package_version": meta.get("survival_version", "unknown"),
        "python_version": sys.version.split()[0],
        "r_script": "analysis/crosscheck_r_survival.R",
        "r_session_info_file": "supplementary/r_session_info.txt",
        "scope_summary": {
            "total_cases": len(all_inputs),
            "boundary_cases": len(BOUNDARY_CASES),
            "benchmark_curves": 12,
            "benchmark_curves_with_events": sum(
                1 for c in case_reports if c["group"] == "benchmark" and c["event_time_points"] > 0
            ),
            "benchmark_curves_zero_events": sum(
                1 for c in case_reports if c["group"] == "benchmark" and c["event_time_points"] == 0
            ),
            "pointwise_event_times_total_all_20_cases": total_pts_all,
            "pointwise_event_times_boundary_8_cases": total_pts_boundary,
            "pointwise_event_times_benchmark_all_12_curves": total_pts_bench_all12,
            "pointwise_event_times_5_dynamic_curves": total_pts_bench_5dyn,
        },
        "global_pointwise_agreement": {
            "tolerance": TOL,
            "na_none_mismatches": na_mismatches,
            "max_abs_diff_surv": global_max_s,
            "max_abs_diff_lower": global_max_l,
            "max_abs_diff_upper": global_max_u,
            "unexpected_summary_mismatches": unexpected,
        },
        "intentional_convention_differences": {
            "exact_half_plateau_midpoint": (
                "When S(t_j) equals exactly 0.5 across a flat plateau before t_{j+1}, "
                "kaplan_meier_median_greenwood() returns the right-continuous infimum "
                "min{t : S(t) <= 0.5}, whereas R survival::survfit's print table reports "
                "the plateau midpoint (t_j + t_{j+1}) / 2. Confidence limits match identically. "
                "None of the four estimable Table IV benchmark curves hit an exact S = 0.5 plateau."
            ),
            "lcl_when_median_not_reached": (
                "When S(t) never drops to 0.5 (median = NR / None), "
                "kaplan_meier_median_greenwood() returns ci_low = None, whereas R survival::survfit "
                "may still report a finite 0.95LCL (the first time L(t) <= 0.5)."
            ),
        },
        "cases": case_reports,
    }

    json_path = out_dir / "r_survival_crosscheck.json"
    json_path.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Wrote {session_path}")
    print(f"Wrote {json_path}")
    print(json.dumps(report["scope_summary"], indent=2))
    print(json.dumps(report["global_pointwise_agreement"], indent=2))

    assert_numerical_tolerance(global_max_s, global_max_l, global_max_u, tol=TOL)
    if na_mismatches > 0 or unexpected > 0:
        raise SystemExit(1)

    if args.compare_against is not None:
        baseline = json.loads(args.compare_against.read_text(encoding="utf-8"))
        compare_against_baseline(report, baseline)
        print(f"[MATCH] Regenerated R cross-check matches committed baseline: {args.compare_against}")


if __name__ == "__main__":
    main()
