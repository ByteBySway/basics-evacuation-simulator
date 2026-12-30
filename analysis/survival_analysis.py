#!/usr/bin/env python3
"""
BASICs Reproducibility Suite - Statistical & Survival Analysis
Reproduces RMST95, RMST100, Kaplan-Meier medians with complementary log-log
(cloglog) Greenwood 95% CIs, paired-seed bootstrap 95% CIs, exact McNemar
tests, exact sign tests, Wilcoxon signed-rank tests, continuity-corrected
paired event-order chi-square tests (1 df), Shapiro-Wilk checks, TOST
equivalence, Holm-Bonferroni corrections, and Tables IV & V.

Important censoring note:
  T95 values are administratively right-censored at tau = 280 ticks (140.0 s).
  Exact sign tests, Wilcoxon signed-rank tests, and paired event-order chi2
  applied to capped T95 evaluate the paired restricted/capped endpoint, NOT an
  independent censoring-aware survival test. A capped value of 280 is a
  censoring cap, not an observed evacuation completion time.
"""

from __future__ import annotations

import json
import math
from io import StringIO
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

TAU_TICKS = 280
TAU_SECONDS = 140.0
BOOTSTRAP_B = 5000
BOOTSTRAP_SEED = 42
TOST_MARGIN_PP = 0.5
Z_95 = float(stats.norm.ppf(0.975))

SCENARIO_ORDER = ["kv_school_campus", "odisha_flood_ward", "crowd_hall"]
SCENARIO_LABELS = {
    "kv_school_campus": "KV School (Fire, N=200)",
    "odisha_flood_ward": "Odisha Ward (Flood, N=200)",
    "crowd_hall": "Crowd Hall (Fire, N=300)",
}


def rmst(times: np.ndarray, tau: float = TAU_TICKS) -> tuple[float, float]:
    """Restricted Mean Time to Event (capped at tau) and sample SD."""
    capped = np.minimum(np.asarray(times, dtype=float), tau)
    return float(np.mean(capped)), float(np.std(capped, ddof=1))


def kaplan_meier_median_greenwood(
    times: np.ndarray, events: np.ndarray, alpha: float = 0.05
) -> dict[str, Any]:
    """
    Compute Kaplan-Meier survival curve and median time with a 100*(1-alpha)%
    confidence interval formed by inverting the pointwise complementary log-log
    (cloglog) transformed Greenwood band (matching R survival::survfit with
    conf.type='log-log'):
        cll(t) = log(-log(S(t)))
        se_cll(t) = sqrt(sum_{t_j <= t} d_j / (n_j * (n_j - d_j))) / |log(S(t))|
        [L(t), U(t)] = [exp(-exp(cll(t) + z * se_cll(t))),
                        exp(-exp(cll(t) - z * se_cll(t)))]
    Inversion follows the right-continuous step-function convention:
        median  = min{t : S(t) <= 0.5}
        ci_low  = min{t : L(t) is defined and L(t) <= 0.5}
        ci_high = min{t : U(t) is defined and U(t) <= 0.5}  (None if never reached)
    When S(t) reaches 0 (e.g., all subjects experience the event), the cloglog
    band is undefined (None/NA), NOT [0, 0], matching R survival::survfit
    behavior (lower = NA, upper = NA when surv == 0).
    Cross-checked against R 4.3.3 / survival 3.5-8 (conf.type='log-log') via
    analysis/crosscheck_r_survival.R and analysis/compare_r_crosscheck.py
    (results in supplementary/r_survival_crosscheck.json and
    supplementary/r_session_info.txt): across all 20 cases (8 boundary cases =
    33 event times + all 12 benchmark curves = 164 event times; 197 total),
    pointwise S(t), L(t), U(t) agree within 6.106e-16 with 0 NA/None mismatches,
    and all four estimable Table IV medians/CIs match identically. Two
    summary-table conventions intentionally differ from R's survfit table:
    (1) on an exact flat S(t) == 0.5 plateau, this function returns the left
        endpoint min{t : S(t) <= 0.5} whereas R returns the midpoint
        (t_j + t_{j+1}) / 2; CIs match identically;
    (2) when median is not reached (None), this function also returns
        ci_low=None, whereas R may still report a finite 0.95LCL.
    Returns dict with median, ci_low, ci_high, reached_pct, and ci_method.
    """
    t = np.asarray(times, dtype=float)
    e = np.asarray(events, dtype=bool)
    n = len(t)
    if n == 0:
        return {
            "median": None,
            "ci_low": None,
            "ci_high": None,
            "reached_pct": 0.0,
            "ci_method": "cloglog-greenwood",
        }

    reached_pct = float(np.mean(e) * 100.0)
    unique_event_times = np.sort(np.unique(t[e]))
    if len(unique_event_times) == 0:
        return {
            "median": None,
            "ci_low": None,
            "ci_high": None,
            "reached_pct": reached_pct,
            "ci_method": "cloglog-greenwood",
        }

    z = float(stats.norm.ppf(1.0 - alpha / 2.0))
    surv = 1.0
    greenwood_sum = 0.0
    curve: list[tuple[float, float, float | None, float | None]] = []

    for tj in unique_event_times:
        at_risk = int(np.sum(t >= tj))
        d_j = int(np.sum((t == tj) & e))
        if at_risk <= 0:
            continue
        surv *= 1.0 - d_j / at_risk
        if at_risk > d_j:
            greenwood_sum += d_j / (at_risk * (at_risk - d_j))

        if surv >= 1.0 - 1e-15:
            lo: float | None = 1.0
            hi: float | None = 1.0
        elif surv <= 1e-15:
            # cloglog transform log(-log(S(t))) and Greenwood SE for log(S(t))
            # are undefined when S(t) = 0; do NOT substitute [0.0, 0.0].
            lo = None
            hi = None
        else:
            log_s = math.log(surv)
            se_cll = math.sqrt(max(0.0, greenwood_sum)) / abs(log_s)
            cll = math.log(-log_s)
            arg_lo = cll + z * se_cll
            arg_hi = cll - z * se_cll
            lo = 0.0 if arg_lo > 700.0 else math.exp(-math.exp(arg_lo))
            hi = 1.0 if arg_hi < -700.0 else math.exp(-math.exp(arg_hi))
        curve.append((float(tj), float(surv), lo, hi))

    med = next((pt[0] for pt in curve if pt[1] <= 0.5 + 1e-12), None)
    if med is None:
        return {
            "median": None,
            "ci_low": None,
            "ci_high": None,
            "reached_pct": reached_pct,
            "ci_method": "cloglog-greenwood",
        }

    ci_low = next((pt[0] for pt in curve if pt[2] is not None and pt[2] <= 0.5 + 1e-12), None)
    ci_high = next((pt[0] for pt in curve if pt[3] is not None and pt[3] <= 0.5 + 1e-12), None)
    return {
        "median": float(med),
        "ci_low": float(ci_low) if ci_low is not None else None,
        "ci_high": float(ci_high) if ci_high is not None else None,
        "reached_pct": reached_pct,
        "ci_method": "cloglog-greenwood",
    }


def paired_bootstrap_ci(
    diffs: np.ndarray, B: int = BOOTSTRAP_B, seed: int = BOOTSTRAP_SEED
) -> tuple[float, float, float]:
    """Paired-seed percentile-bootstrap 95% CI on mean(diffs)."""
    d = np.asarray(diffs, dtype=float)
    n = len(d)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(B, n))
    boot_means = np.mean(d[idx], axis=1)
    lo, hi = np.percentile(boot_means, [2.5, 97.5])
    return float(np.mean(d)), float(lo), float(hi)


def exact_mcnemar(stat_reached: np.ndarray, dyn_reached: np.ndarray) -> dict[str, Any]:
    """Exact two-sided McNemar test on paired binary completion indicators."""
    s = np.asarray(stat_reached, dtype=bool)
    d = np.asarray(dyn_reached, dtype=bool)
    n10 = int(np.sum(s & (~d)))  # static reached, dynamic did not
    n01 = int(np.sum((~s) & d))  # dynamic reached, static did not
    n_disc = n10 + n01
    p = float(stats.binomtest(min(n10, n01), n_disc, 0.5, alternative="two-sided").pvalue) if n_disc > 0 else 1.0
    return {"stat_only": n10, "dyn_only": n01, "p": p}


def exact_sign_test(stat_t: np.ndarray, dyn_t: np.ndarray) -> dict[str, Any]:
    """
    Exact two-sided sign test on paired restricted/capped times (wins = dyn < stat).
    Applied to capped T95 (tau = 280 ticks), this tests the paired restricted endpoint
    rather than an independent censoring-aware survival distribution.
    """
    s = np.asarray(stat_t, dtype=float)
    d = np.asarray(dyn_t, dtype=float)
    wins = int(np.sum(d < s))
    ties = int(np.sum(d == s))
    losses = int(np.sum(d > s))
    double_censored_ties = int(np.sum((s >= TAU_TICKS) & (d >= TAU_TICKS)))
    n_non_tie = wins + losses
    p = float(stats.binomtest(min(wins, losses), n_non_tie, 0.5, alternative="two-sided").pvalue) if n_non_tie > 0 else 1.0
    return {
        "wins": wins,
        "ties": ties,
        "losses": losses,
        "double_censored_ties": double_censored_ties,
        "p": p,
        "endpoint_scope": "paired restricted/capped endpoint (tau=280 ticks)",
    }


def wilcoxon_paired(xs: np.ndarray, ys: np.ndarray) -> tuple[float, float]:
    """
    Two-sided Wilcoxon signed-rank test returning (statistic, p_value).
    Drops exact zero differences (abs(diff) <= 1e-12). When applied to capped
    T95, it tests the paired restricted/capped endpoint.
    """
    diffs = np.asarray(xs, dtype=float) - np.asarray(ys, dtype=float)
    nz = diffs[np.abs(diffs) > 1e-12]
    if len(nz) == 0:
        return 0.0, 1.0
    res = stats.wilcoxon(nz, alternative="two-sided")
    return float(res.statistic), float(res.pvalue)


def paired_event_order_chi2(stat_t: np.ndarray, dyn_t: np.ndarray) -> dict[str, Any]:
    """
    Continuity-corrected McNemar-type chi-square test (1 df) on paired T95 event order.
    Compares discordant pairs where dynamic finishes strictly before static (W)
    versus static strictly before dynamic (L):
        chi2 = (max(0, |W - L| - 1)^2) / (W + L)
    This is the asymptotic chi-square counterpart to the exact paired sign test
    on the paired restricted/capped endpoint (tau = 280 ticks).
    """
    s = np.asarray(stat_t, dtype=float)
    d = np.asarray(dyn_t, dtype=float)
    dyn_first = int(np.sum(d < s))
    stat_first = int(np.sum(s < d))
    ties = int(np.sum(d == s))
    n_disc = dyn_first + stat_first
    if n_disc == 0:
        return {
            "chi2": None,
            "p": None,
            "df": 1,
            "dyn_first": 0,
            "stat_first": 0,
            "ties": ties,
            "continuity_corrected": True,
            "formula": "(max(0, |W - L| - 1)^2) / (W + L)",
            "assumptions": "Discordant paired comparisons under H0: P(W) = P(L) = 0.5; asymptotic chi2(df=1) approximation.",
            "note": "Undefined: zero discordant pairs (all pairs tied).",
        }
    obs = float(dyn_first)
    exp = 0.5 * n_disc
    var = 0.25 * n_disc
    chi2 = (max(0.0, abs(obs - exp) - 0.5) ** 2) / var
    p = float(stats.chi2.sf(chi2, df=1))
    return {
        "chi2": float(chi2),
        "p": p,
        "df": 1,
        "dyn_first": dyn_first,
        "stat_first": stat_first,
        "ties": ties,
        "continuity_corrected": True,
        "formula": "(max(0, |W - L| - 1)^2) / (W + L)",
        "method": "continuity-corrected paired event-order chi2 (1 df)",
        "endpoint_scope": "paired restricted/capped endpoint (tau=280 ticks)",
        "assumptions": "Independent seed pairs; H0: P(dyn < stat) = P(stat < dyn); ties excluded from denominator.",
    }


def cohens_dz(xs: np.ndarray, ys: np.ndarray) -> float:
    d = np.asarray(xs, dtype=float) - np.asarray(ys, dtype=float)
    sd = float(np.std(d, ddof=1))
    return float(np.mean(d) / sd) if sd > 1e-12 else 0.0


def _rank_biserial_point(d: np.ndarray) -> float:
    nz = d[np.abs(d) > 1e-12]
    if len(nz) == 0:
        return 0.0
    ranks = stats.rankdata(np.abs(nz), method="average")
    w_pos = float(np.sum(ranks[nz > 0]))
    w_neg = float(np.sum(ranks[nz < 0]))
    total = w_pos + w_neg
    return float((w_pos - w_neg) / total) if total > 0.0 else 0.0


def rank_biserial_paired(
    xs: np.ndarray, ys: np.ndarray, B: int = 2000, seed: int = BOOTSTRAP_SEED
) -> tuple[float, float, float]:
    """
    Matched-pairs rank-biserial correlation r = (W+ - W-) / (W+ + W-) for (xs - ys),
    together with a paired percentile-bootstrap 95% CI across run-level pairs.
    """
    d = np.asarray(xs, dtype=float) - np.asarray(ys, dtype=float)
    point = _rank_biserial_point(d)
    n = len(d)
    if n == 0 or float(np.max(np.abs(d))) <= 1e-12:
        return point, point, point
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(B, n))
    boot = np.empty(B, dtype=float)
    for b in range(B):
        boot[b] = _rank_biserial_point(d[idx[b]])
    lo, hi = np.percentile(boot, [2.5, 97.5])
    return point, float(lo), float(hi)


def tost_equivalence(
    xs: np.ndarray, ys: np.ndarray, margin: float = TOST_MARGIN_PP
) -> dict[str, float]:
    """Parametric and Wilcoxon TOST equivalence tests on (xs - ys) within [-margin, +margin]."""
    d = np.asarray(xs, dtype=float) - np.asarray(ys, dtype=float)
    n = len(d)
    mean_d = float(np.mean(d))
    se = float(np.std(d, ddof=1) / math.sqrt(n))
    if se <= 1e-12:
        p_tost = 0.0 if abs(mean_d) < margin else 1.0
        ci90_lo, ci90_hi = mean_d, mean_d
    else:
        t1 = (mean_d - (-margin)) / se
        t2 = (margin - mean_d) / se
        p1 = float(stats.t.sf(t1, df=n - 1))
        p2 = float(stats.t.sf(t2, df=n - 1))
        p_tost = max(p1, p2)
        t_crit = float(stats.t.ppf(0.95, df=n - 1))
        ci90_lo = mean_d - t_crit * se
        ci90_hi = mean_d + t_crit * se

    # Wilcoxon TOST
    w1 = stats.wilcoxon(d + margin, alternative="greater").pvalue if np.any(np.abs(d + margin) > 1e-12) else 1.0
    w2 = stats.wilcoxon(d - margin, alternative="less").pvalue if np.any(np.abs(d - margin) > 1e-12) else 1.0
    p_wtost = float(max(w1, w2))
    return {
        "mean_diff": mean_d,
        "ci90_low": float(ci90_lo),
        "ci90_high": float(ci90_hi),
        "p_tost": float(p_tost),
        "p_wtost": p_wtost,
    }


def holm_bonferroni(p_values: list[float]) -> list[float]:
    """Holm-Bonferroni step-down adjusted p-values."""
    m = len(p_values)
    order = sorted(range(m), key=lambda i: p_values[i])
    adjusted = [0.0] * m
    running_max = 0.0
    for rank, idx in enumerate(order):
        val = min(1.0, p_values[idx] * (m - rank))
        running_max = max(running_max, val)
        adjusted[idx] = running_max
    return adjusted


def parse_bool_series(s: pd.Series) -> np.ndarray:
    return s.astype(str).str.lower().isin(["true", "1", "yes"]).to_numpy()


def analyze_table_iv(df: pd.DataFrame) -> tuple[dict[str, Any], pd.DataFrame]:
    """Compute all statistics for Table IV from benchmark_results.csv."""
    out: dict[str, Any] = {}
    rows_for_csv: list[dict[str, Any]] = []

    for sc in SCENARIO_ORDER:
        sub = df[df["scenario_id"] == sc]
        stat = sub[sub["mode"] == "static"].sort_values("seed")
        dyn = sub[sub["mode"] == "dynamic"].sort_values("seed")
        assert np.array_equal(stat["seed"].to_numpy(), dyn["seed"].to_numpy()), f"Seed mismatch in {sc}"

        s_t95 = stat["t95_ticks"].to_numpy(dtype=float)
        d_t95 = dyn["t95_ticks"].to_numpy(dtype=float)
        s_t100 = stat["t100_ticks"].to_numpy(dtype=float)
        d_t100 = dyn["t100_ticks"].to_numpy(dtype=float)
        s_r95 = parse_bool_series(stat["reached_95"])
        d_r95 = parse_bool_series(dyn["reached_95"])
        s_r100 = parse_bool_series(stat["reached_100"])
        d_r100 = parse_bool_series(dyn["reached_100"])

        s_rmst95, s_rmst95_sd = rmst(s_t95)
        d_rmst95, d_rmst95_sd = rmst(d_t95)
        s_rmst100, _ = rmst(s_t100)
        d_rmst100, _ = rmst(d_t100)

        delta_rmst, ci_lo, ci_hi = paired_bootstrap_ci(s_t95 - d_t95)
        mcn95 = exact_mcnemar(s_r95, d_r95)
        mcn100 = exact_mcnemar(s_r100, d_r100)
        sign95 = exact_sign_test(s_t95, d_t95)
        _, pw_t95 = wilcoxon_paired(s_t95, d_t95)
        eo_chi2 = paired_event_order_chi2(s_t95, d_t95)
        sw_w, sw_p = stats.shapiro(s_t95 - d_t95)

        km_s95 = kaplan_meier_median_greenwood(s_t95, s_r95)
        km_d95 = kaplan_meier_median_greenwood(d_t95, d_r95)
        km_d100 = kaplan_meier_median_greenwood(d_t100, d_r100)

        s_safe = stat["safe_evac_rate_pct"].to_numpy(dtype=float)
        d_safe = dyn["safe_evac_rate_pct"].to_numpy(dtype=float)
        s_trap = stat["trapped_count"].to_numpy(dtype=float)
        d_trap = dyn["trapped_count"].to_numpy(dtype=float)
        s_tot = stat["agents_total"].to_numpy(dtype=float)
        d_tot = dyn["agents_total"].to_numpy(dtype=float)
        s_evac = stat["evacuated_count"].to_numpy(dtype=float)
        d_evac = dyn["evacuated_count"].to_numpy(dtype=float)
        s_unres = np.maximum(0.0, s_tot - s_evac - s_trap)
        d_unres = np.maximum(0.0, d_tot - d_evac - d_trap)
        s_unres_pct = 100.0 * s_unres / s_tot
        d_unres_pct = 100.0 * d_unres / d_tot
        s_cong = stat["congested_agent_ticks_per_agent"].to_numpy(dtype=float)
        d_cong = dyn["congested_agent_ticks_per_agent"].to_numpy(dtype=float)
        s_rho = stat["peak_bottleneck_density_agents_m2"].to_numpy(dtype=float)
        d_rho = dyn["peak_bottleneck_density_agents_m2"].to_numpy(dtype=float)

        _, pw_safe = wilcoxon_paired(d_safe, s_safe)
        _, pw_trap = wilcoxon_paired(s_trap, d_trap)
        _, pw_cong = wilcoxon_paired(s_cong, d_cong)
        delta_r95_pp, dr95_lo, dr95_hi = paired_bootstrap_ci(100.0 * (d_r95.astype(float) - s_r95.astype(float)))
        delta_safe_pp, dsafe_lo, dsafe_hi = paired_bootstrap_ci(d_safe - s_safe)
        delta_trap_m, dtrap_lo, dtrap_hi = paired_bootstrap_ci(s_trap - d_trap)
        delta_unres_m, dunres_lo, dunres_hi = paired_bootstrap_ci(s_unres - d_unres)
        rb_t95, rb_t95_lo, rb_t95_hi = rank_biserial_paired(s_t95, d_t95)
        rb_safe, rb_safe_lo, rb_safe_hi = rank_biserial_paired(d_safe, s_safe)
        rb_trap, rb_trap_lo, rb_trap_hi = rank_biserial_paired(s_trap, d_trap)
        rho_diff = s_rho - d_rho
        if float(np.std(rho_diff, ddof=1)) <= 1e-12:
            pt_rho: float | None = None
            pt_rho_note: str | None = (
                "Undefined: zero paired difference variance (all paired PeakRho differences equal 0.0)."
            )
        else:
            _, pt_rho_val = stats.ttest_rel(s_rho, d_rho)
            pt_rho = float(pt_rho_val) if math.isfinite(float(pt_rho_val)) else None
            pt_rho_note = None if pt_rho is not None else "Undefined: non-finite t-test result."

        out[sc] = {
            "n": len(stat),
            "analysis_tier": "exploratory_tuned_original_3_scenarios",
            "analysis_unit": "simulation_run (paired Mulberry32 seeds; M=100)",
            "static": {
                "censored_95": int(np.sum(~s_r95)),
                "r95_pct": float(np.mean(s_r95) * 100.0),
                "r100_pct": float(np.mean(s_r100) * 100.0),
                "rmst95_ticks": s_rmst95,
                "rmst95_sec": s_rmst95 * 0.5,
                "rmst100_ticks": s_rmst100,
                "km_median_95": km_s95,
                "safe_mean": float(np.mean(s_safe)),
                "safe_sd": float(np.std(s_safe, ddof=1)),
                "trap_mean": float(np.mean(s_trap)),
                "trap_sd": float(np.std(s_trap, ddof=1)),
                "unresolved_mean": float(np.mean(s_unres)),
                "unresolved_sd": float(np.std(s_unres, ddof=1)),
                "unresolved_pct_mean": float(np.mean(s_unres_pct)),
                "cong_mean": float(np.mean(s_cong)),
                "peak_rho_mean": float(np.mean(s_rho)),
            },
            "dynamic": {
                "censored_95": int(np.sum(~d_r95)),
                "r95_pct": float(np.mean(d_r95) * 100.0),
                "r100_pct": float(np.mean(d_r100) * 100.0),
                "rmst95_ticks": d_rmst95,
                "rmst95_sec": d_rmst95 * 0.5,
                "rmst100_ticks": d_rmst100,
                "km_median_95": km_d95,
                "km_median_100": km_d100,
                "safe_mean": float(np.mean(d_safe)),
                "safe_sd": float(np.std(d_safe, ddof=1)),
                "trap_mean": float(np.mean(d_trap)),
                "trap_sd": float(np.std(d_trap, ddof=1)),
                "unresolved_mean": float(np.mean(d_unres)),
                "unresolved_sd": float(np.std(d_unres, ddof=1)),
                "unresolved_pct_mean": float(np.mean(d_unres_pct)),
                "cong_mean": float(np.mean(d_cong)),
                "peak_rho_mean": float(np.mean(d_rho)),
            },
            "tests": {
                "mcnemar_r95": mcn95,
                "mcnemar_r100": mcn100,
                "delta_r95_pp": delta_r95_pp,
                "delta_r95_ci95": [dr95_lo, dr95_hi],
                "delta_rmst95_ticks": delta_rmst,
                "delta_rmst95_ci95": [ci_lo, ci_hi],
                "rank_biserial_t95": rb_t95,
                "rank_biserial_t95_ci95": [rb_t95_lo, rb_t95_hi],
                "sign_test_t95": sign95,
                "wilcoxon_p_t95": pw_t95,
                "wilcoxon_p_t95_scope": "paired restricted/capped endpoint (tau=280 ticks)",
                "paired_event_order_chi2": eo_chi2,
                "shapiro_w": float(sw_w),
                "shapiro_p": float(sw_p),
                "delta_safe_pp": delta_safe_pp,
                "delta_safe_ci95": [dsafe_lo, dsafe_hi],
                "wilcoxon_p_safe": pw_safe,
                "dz_safe": cohens_dz(d_safe, s_safe),
                "rank_biserial_safe": rb_safe,
                "rank_biserial_safe_ci95": [rb_safe_lo, rb_safe_hi],
                "delta_trap": delta_trap_m,
                "delta_trap_ci95": [dtrap_lo, dtrap_hi],
                "wilcoxon_p_trap": pw_trap,
                "dz_trap": cohens_dz(s_trap, d_trap),
                "rank_biserial_trap": rb_trap,
                "rank_biserial_trap_ci95": [rb_trap_lo, rb_trap_hi],
                "delta_unresolved": delta_unres_m,
                "delta_unresolved_ci95": [dunres_lo, dunres_hi],
                "delta_cong": float(np.mean(s_cong - d_cong)),
                "wilcoxon_p_cong": pw_cong,
                "dz_cong": cohens_dz(s_cong, d_cong),
                "t_test_p_rho": pt_rho,
                "t_test_p_rho_note": pt_rho_note,
            },
        }

        for mode_key in ("static", "dynamic"):
            m = out[sc][mode_key]
            km = m["km_median_95"]
            if km["median"] is None:
                km_label = "NR"
            else:
                lo_s = "NA" if km["ci_low"] is None else f"{km['ci_low']:.0f}"
                hi_s = "NR" if km["ci_high"] is None else f"{km['ci_high']:.0f}"
                km_label = f"{km['median']:.1f} [{lo_s},{hi_s}]"
            rows_for_csv.append(
                {
                    "scenario_id": sc,
                    "mode": mode_key,
                    "analysis_tier": "exploratory",
                    "censored_95": f"{m['censored_95']}/100",
                    "r95_pct": round(m["r95_pct"], 1),
                    "r100_pct": round(m["r100_pct"], 1),
                    "rmst95_ticks": round(m["rmst95_ticks"], 1),
                    "rmst95_sec": round(m["rmst95_sec"], 1),
                    "rmst100_ticks": round(m["rmst100_ticks"], 1),
                    "km_median_95": km_label,
                    "safe_evac_pct": f"{m['safe_mean']:.2f} +/- {m['safe_sd']:.2f}",
                    "trapped": f"{m['trap_mean']:.2f} +/- {m['trap_sd']:.2f}",
                    "unresolved": f"{m['unresolved_mean']:.2f} +/- {m['unresolved_sd']:.2f}",
                    "unresolved_pct": round(m["unresolved_pct_mean"], 2),
                    "cong_per_ag": round(m["cong_mean"], 2),
                }
            )

    return out, pd.DataFrame(rows_for_csv)


def analyze_table_v(df_abl: pd.DataFrame) -> tuple[dict[str, Any], pd.DataFrame]:
    """Compute all statistics for Table V from data/ablation_5mode.csv."""
    modes = ["static_no_pef", "static_pef", "hazard_only", "crowd_only", "dynamic"]
    out: dict[str, Any] = {}
    rows_for_csv: list[dict[str, Any]] = []

    raw_p_cong_hc: list[float] = []
    raw_p_safe_dc: list[float] = []
    raw_p_pef_trap: list[float] = []
    raw_p_dyn_vs_haz_cong: list[float] = []

    for sc in SCENARIO_ORDER:
        sub = df_abl[df_abl["scenario_id"] == sc]
        by_mode = {m: sub[sub["mode"] == m].sort_values("seed") for m in modes}
        out[sc] = {}
        for m in modes:
            d = by_mode[m]
            t95 = d["t95_ticks"].to_numpy(dtype=float)
            r95 = parse_bool_series(d["reached_95"])
            r100 = parse_bool_series(d["reached_100"])
            rm95, rm95_sd = rmst(t95)
            km = kaplan_meier_median_greenwood(t95, r95)
            safe = d["safe_evac_rate_pct"].to_numpy(dtype=float)
            trap = d["trapped_count"].to_numpy(dtype=float)
            rho = d["peak_bottleneck_density_agents_m2"].to_numpy(dtype=float)
            cong = d["congested_agent_ticks_per_agent"].to_numpy(dtype=float)
            out[sc][m] = {
                "r95_pct": float(np.mean(r95) * 100.0),
                "r100_pct": float(np.mean(r100) * 100.0),
                "rmst95_ticks": rm95,
                "rmst95_sd": rm95_sd,
                "km_median_95": km,
                "safe_mean": float(np.mean(safe)),
                "trap_mean": float(np.mean(trap)),
                "peak_rho_mean": float(np.mean(rho)),
                "cong_mean": float(np.mean(cong)),
            }
            rows_for_csv.append(
                {
                    "scenario_id": sc,
                    "mode": m,
                    "r95_pct": round(out[sc][m]["r95_pct"], 0),
                    "r100_pct": round(out[sc][m]["r100_pct"], 0),
                    "rmst95_ticks": f"{rm95:.1f} +/- {rm95_sd:.1f}",
                    "km_median_95": ">280" if km["median"] is None else f"{km['median']:.1f}",
                    "safe_pct": round(out[sc][m]["safe_mean"], 2),
                    "trap": round(out[sc][m]["trap_mean"], 2),
                    "peak_rho": round(out[sc][m]["peak_rho_mean"], 3),
                    "cong_per_ag": round(out[sc][m]["cong_mean"], 2),
                }
            )

        _, p_hc = wilcoxon_paired(by_mode["hazard_only"]["congested_agent_ticks_per_agent"], by_mode["crowd_only"]["congested_agent_ticks_per_agent"])
        _, p_dc = wilcoxon_paired(by_mode["dynamic"]["safe_evac_rate_pct"], by_mode["crowd_only"]["safe_evac_rate_pct"])
        _, p_pt = wilcoxon_paired(by_mode["static_no_pef"]["trapped_count"], by_mode["static_pef"]["trapped_count"])
        _, p_dh = wilcoxon_paired(by_mode["hazard_only"]["congested_agent_ticks_per_agent"], by_mode["dynamic"]["congested_agent_ticks_per_agent"])
        raw_p_cong_hc.append(p_hc)
        raw_p_safe_dc.append(p_dc)
        raw_p_pef_trap.append(p_pt)
        raw_p_dyn_vs_haz_cong.append(p_dh)

        out[sc]["tost_dyn_vs_hazard_safe"] = tost_equivalence(
            by_mode["dynamic"]["safe_evac_rate_pct"].to_numpy(dtype=float),
            by_mode["hazard_only"]["safe_evac_rate_pct"].to_numpy(dtype=float),
        )

    holm_hc = holm_bonferroni(raw_p_cong_hc)
    holm_dc = holm_bonferroni(raw_p_safe_dc)
    holm_pt = holm_bonferroni(raw_p_pef_trap)
    holm_dh = holm_bonferroni(raw_p_dyn_vs_haz_cong)
    for idx, sc in enumerate(SCENARIO_ORDER):
        out[sc]["holm_p_hazard_vs_crowd_cong"] = holm_hc[idx]
        out[sc]["holm_p_dyn_vs_crowd_safe"] = holm_dc[idx]
        out[sc]["holm_p_no_pef_vs_pef_trap"] = holm_pt[idx]
        out[sc]["holm_p_dyn_vs_hazard_cong"] = holm_dh[idx]

    return out, pd.DataFrame(rows_for_csv)


UNSEEN_SCENARIO_ORDER = [
    "phc_clinic_fire_test",
    "hostel_corridor_fire_test",
    "coastal_bazaar_flood_test",
]

FAIR_POLICY_ORDER = [
    "legacy_static",
    "static_closure_aware",
    "replan_on_closure",
    "periodic_zero_weight",
    "dynamic",
]


def _paired_comparison_block(cand: pd.DataFrame, ref: pd.DataFrame) -> dict[str, Any]:
    """Run-level paired effect sizes, 95% bootstrap CIs, and non-parametric tests (cand vs ref)."""
    c_t95 = cand["t95_ticks"].to_numpy(dtype=float)
    r_t95 = ref["t95_ticks"].to_numpy(dtype=float)
    c_r95 = parse_bool_series(cand["reached_95"])
    r_r95 = parse_bool_series(ref["reached_95"])
    c_safe = cand["safe_evac_rate_pct"].to_numpy(dtype=float)
    r_safe = ref["safe_evac_rate_pct"].to_numpy(dtype=float)
    c_trap = cand["trapped_count"].to_numpy(dtype=float)
    r_trap = ref["trapped_count"].to_numpy(dtype=float)
    c_unres = cand["unresolved_count"].to_numpy(dtype=float)
    r_unres = ref["unresolved_count"].to_numpy(dtype=float)
    c_cong = cand["congested_agent_ticks_per_agent"].to_numpy(dtype=float)
    r_cong = ref["congested_agent_ticks_per_agent"].to_numpy(dtype=float)

    d_rmst, d_rmst_lo, d_rmst_hi = paired_bootstrap_ci(r_t95 - c_t95)
    d_r95, d_r95_lo, d_r95_hi = paired_bootstrap_ci(100.0 * (c_r95.astype(float) - r_r95.astype(float)))
    d_safe, d_safe_lo, d_safe_hi = paired_bootstrap_ci(c_safe - r_safe)
    d_trap, d_trap_lo, d_trap_hi = paired_bootstrap_ci(r_trap - c_trap)
    d_unres, d_unres_lo, d_unres_hi = paired_bootstrap_ci(r_unres - c_unres)
    d_cong, d_cong_lo, d_cong_hi = paired_bootstrap_ci(r_cong - c_cong)

    rb_t95, rb_t95_lo, rb_t95_hi = rank_biserial_paired(r_t95, c_t95)
    rb_safe, rb_safe_lo, rb_safe_hi = rank_biserial_paired(c_safe, r_safe)
    rb_trap, rb_trap_lo, rb_trap_hi = rank_biserial_paired(r_trap, c_trap)

    _, p_t95 = wilcoxon_paired(r_t95, c_t95)
    _, p_safe = wilcoxon_paired(c_safe, r_safe)
    _, p_trap = wilcoxon_paired(r_trap, c_trap)
    _, p_cong = wilcoxon_paired(r_cong, c_cong)
    mcn = exact_mcnemar(r_r95, c_r95)

    return {
        "n_pairs": int(len(cand)),
        "delta_rmst95_ticks_ref_minus_cand": d_rmst,
        "delta_rmst95_ci95": [d_rmst_lo, d_rmst_hi],
        "delta_r95_pp_cand_minus_ref": d_r95,
        "delta_r95_ci95": [d_r95_lo, d_r95_hi],
        "delta_safe_pp_cand_minus_ref": d_safe,
        "delta_safe_ci95": [d_safe_lo, d_safe_hi],
        "delta_trap_ref_minus_cand": d_trap,
        "delta_trap_ci95": [d_trap_lo, d_trap_hi],
        "delta_unresolved_ref_minus_cand": d_unres,
        "delta_unresolved_ci95": [d_unres_lo, d_unres_hi],
        "delta_cong_ref_minus_cand": d_cong,
        "delta_cong_ci95": [d_cong_lo, d_cong_hi],
        "dz_t95": cohens_dz(r_t95, c_t95),
        "dz_safe": cohens_dz(c_safe, r_safe),
        "dz_trap": cohens_dz(r_trap, c_trap),
        "rank_biserial_t95": rb_t95,
        "rank_biserial_t95_ci95": [rb_t95_lo, rb_t95_hi],
        "rank_biserial_safe": rb_safe,
        "rank_biserial_safe_ci95": [rb_safe_lo, rb_safe_hi],
        "rank_biserial_trap": rb_trap,
        "rank_biserial_trap_ci95": [rb_trap_lo, rb_trap_hi],
        "wilcoxon_p_t95": p_t95,
        "wilcoxon_p_safe": p_safe,
        "wilcoxon_p_trap": p_trap,
        "wilcoxon_p_cong": p_cong,
        "mcnemar_r95": mcn,
    }


def analyze_policy_suite(
    df: pd.DataFrame,
    scenario_order: list[str],
    analysis_tier: str,
    holm_primary: bool = False,
) -> tuple[dict[str, Any], pd.DataFrame]:
    """Summarize 5 routing policies on paired seeds and compute run-level effect sizes vs fair baselines."""
    out: dict[str, Any] = {}
    rows: list[dict[str, Any]] = []

    raw_p_dyn_vs_sca_safe: list[float] = []
    raw_p_dyn_vs_sca_t95: list[float] = []
    raw_p_dyn_vs_pzw_safe: list[float] = []
    raw_p_dyn_vs_pzw_t95: list[float] = []

    for sc in scenario_order:
        sub = df[df["scenario_id"] == sc]
        by_pol = {pol: sub[sub["policy"] == pol].sort_values("seed") for pol in FAIR_POLICY_ORDER}
        ref_sca = by_pol["static_closure_aware"]
        for pol in FAIR_POLICY_ORDER:
            assert np.array_equal(by_pol[pol]["seed"].to_numpy(), ref_sca["seed"].to_numpy()), (
                f"Seed mismatch for {sc}/{pol}"
            )

        sc_rec: dict[str, Any] = {
            "analysis_tier": analysis_tier,
            "analysis_unit": f"simulation_run (paired Mulberry32 seeds; M={len(ref_sca)})",
            "policies": {},
            "vs_static_closure_aware": {},
        }
        for pol in FAIR_POLICY_ORDER:
            d = by_pol[pol]
            t95 = d["t95_ticks"].to_numpy(dtype=float)
            t100 = d["t100_ticks"].to_numpy(dtype=float)
            r95 = parse_bool_series(d["reached_95"])
            r100 = parse_bool_series(d["reached_100"])
            safe = d["safe_evac_rate_pct"].to_numpy(dtype=float)
            trap = d["trapped_count"].to_numpy(dtype=float)
            unres = d["unresolved_count"].to_numpy(dtype=float)
            unres_pct = d["unresolved_pct"].to_numpy(dtype=float)
            cong = d["congested_agent_ticks_per_agent"].to_numpy(dtype=float)
            rer = d["reroute_events"].to_numpy(dtype=float)
            rm95, rm95_sd = rmst(t95)
            rm100, _ = rmst(t100)
            km95 = kaplan_meier_median_greenwood(t95, r95)

            sc_rec["policies"][pol] = {
                "n": int(len(d)),
                "censored_95": int(np.sum(~r95)),
                "r95_pct": float(np.mean(r95) * 100.0),
                "r100_pct": float(np.mean(r100) * 100.0),
                "rmst95_ticks": rm95,
                "rmst95_sd": rm95_sd,
                "rmst95_sec": rm95 * 0.5,
                "rmst100_ticks": rm100,
                "km_median_95": km95,
                "safe_mean": float(np.mean(safe)),
                "safe_sd": float(np.std(safe, ddof=1)),
                "trap_mean": float(np.mean(trap)),
                "trap_sd": float(np.std(trap, ddof=1)),
                "unresolved_mean": float(np.mean(unres)),
                "unresolved_sd": float(np.std(unres, ddof=1)),
                "unresolved_pct_mean": float(np.mean(unres_pct)),
                "cong_mean": float(np.mean(cong)),
                "reroute_events_mean": float(np.mean(rer)),
            }

            if km95["median"] is None:
                km_lbl = "NR"
            else:
                lo_s = "NA" if km95["ci_low"] is None else f"{km95['ci_low']:.0f}"
                hi_s = "NR" if km95["ci_high"] is None else f"{km95['ci_high']:.0f}"
                km_lbl = f"{km95['median']:.1f} [{lo_s},{hi_s}]"

            rows.append(
                {
                    "scenario_id": sc,
                    "policy": pol,
                    "analysis_tier": analysis_tier,
                    "n": int(len(d)),
                    "censored_95": f"{int(np.sum(~r95))}/{len(d)}",
                    "r95_pct": round(float(np.mean(r95) * 100.0), 1),
                    "r100_pct": round(float(np.mean(r100) * 100.0), 1),
                    "rmst95_ticks": round(rm95, 2),
                    "rmst95_sec": round(rm95 * 0.5, 2),
                    "km_median_95": km_lbl,
                    "safe_evac_pct": f"{float(np.mean(safe)):.2f} +/- {float(np.std(safe, ddof=1)):.2f}",
                    "trapped": f"{float(np.mean(trap)):.2f} +/- {float(np.std(trap, ddof=1)):.2f}",
                    "unresolved": f"{float(np.mean(unres)):.2f} +/- {float(np.std(unres, ddof=1)):.2f}",
                    "unresolved_pct": round(float(np.mean(unres_pct)), 2),
                    "cong_per_ag": round(float(np.mean(cong)), 2),
                    "reroute_events": round(float(np.mean(rer)), 2),
                }
            )

            if pol != "static_closure_aware":
                sc_rec["vs_static_closure_aware"][pol] = _paired_comparison_block(by_pol[pol], ref_sca)

        sc_rec["dynamic_vs_periodic_zero_weight"] = _paired_comparison_block(
            by_pol["dynamic"], by_pol["periodic_zero_weight"]
        )
        sc_rec["dynamic_vs_replan_on_closure"] = _paired_comparison_block(
            by_pol["dynamic"], by_pol["replan_on_closure"]
        )

        raw_p_dyn_vs_sca_safe.append(sc_rec["vs_static_closure_aware"]["dynamic"]["wilcoxon_p_safe"])
        raw_p_dyn_vs_sca_t95.append(sc_rec["vs_static_closure_aware"]["dynamic"]["wilcoxon_p_t95"])
        raw_p_dyn_vs_pzw_safe.append(sc_rec["dynamic_vs_periodic_zero_weight"]["wilcoxon_p_safe"])
        raw_p_dyn_vs_pzw_t95.append(sc_rec["dynamic_vs_periodic_zero_weight"]["wilcoxon_p_t95"])
        out[sc] = sc_rec

    if holm_primary:
        h_sca_safe = holm_bonferroni(raw_p_dyn_vs_sca_safe)
        h_sca_t95 = holm_bonferroni(raw_p_dyn_vs_sca_t95)
        h_pzw_safe = holm_bonferroni(raw_p_dyn_vs_pzw_safe)
        h_pzw_t95 = holm_bonferroni(raw_p_dyn_vs_pzw_t95)
        for idx, sc in enumerate(scenario_order):
            out[sc]["holm_primary_unseen"] = {
                "holm_p_dynamic_vs_static_closure_aware_safe": h_sca_safe[idx],
                "holm_p_dynamic_vs_static_closure_aware_t95": h_sca_t95[idx],
                "holm_p_dynamic_vs_periodic_zero_weight_safe": h_pzw_safe[idx],
                "holm_p_dynamic_vs_periodic_zero_weight_t95": h_pzw_t95[idx],
            }

    return out, pd.DataFrame(rows)


def analyze_density_ab(df: pd.DataFrame) -> tuple[dict[str, Any], pd.DataFrame]:
    """Compare fixed_3x3 vs walkable_only density kernel normalization across paired seeds."""
    out: dict[str, Any] = {}
    rows: list[dict[str, Any]] = []
    for sc in SCENARIO_ORDER:
        out[sc] = {}
        for pol in ("static_closure_aware", "dynamic"):
            f3 = df[(df["scenario_id"] == sc) & (df["policy"] == pol) & (df["density_kernel"] == "fixed_3x3")].sort_values("seed")
            wk = df[(df["scenario_id"] == sc) & (df["policy"] == pol) & (df["density_kernel"] == "walkable_only")].sort_values("seed")
            assert np.array_equal(f3["seed"].to_numpy(), wk["seed"].to_numpy()), f"Density AB seed mismatch {sc}/{pol}"

            d_t95, t95_lo, t95_hi = paired_bootstrap_ci(
                wk["t95_ticks"].to_numpy(dtype=float) - f3["t95_ticks"].to_numpy(dtype=float)
            )
            d_safe, s_lo, s_hi = paired_bootstrap_ci(
                wk["safe_evac_rate_pct"].to_numpy(dtype=float) - f3["safe_evac_rate_pct"].to_numpy(dtype=float)
            )
            d_rho, r_lo, r_hi = paired_bootstrap_ci(
                wk["peak_bottleneck_density_agents_m2"].to_numpy(dtype=float)
                - f3["peak_bottleneck_density_agents_m2"].to_numpy(dtype=float)
            )
            d_cong, c_lo, c_hi = paired_bootstrap_ci(
                wk["congested_agent_ticks_per_agent"].to_numpy(dtype=float)
                - f3["congested_agent_ticks_per_agent"].to_numpy(dtype=float)
            )
            _, p_t95 = wilcoxon_paired(wk["t95_ticks"], f3["t95_ticks"])
            _, p_safe = wilcoxon_paired(wk["safe_evac_rate_pct"], f3["safe_evac_rate_pct"])
            _, p_cong = wilcoxon_paired(wk["congested_agent_ticks_per_agent"], f3["congested_agent_ticks_per_agent"])

            out[sc][pol] = {
                "fixed_3x3": {
                    "rmst95_ticks": float(f3["t95_ticks"].mean()),
                    "safe_mean": float(f3["safe_evac_rate_pct"].mean()),
                    "peak_rho_mean": float(f3["peak_bottleneck_density_agents_m2"].mean()),
                    "cong_mean": float(f3["congested_agent_ticks_per_agent"].mean()),
                },
                "walkable_only": {
                    "rmst95_ticks": float(wk["t95_ticks"].mean()),
                    "safe_mean": float(wk["safe_evac_rate_pct"].mean()),
                    "peak_rho_mean": float(wk["peak_bottleneck_density_agents_m2"].mean()),
                    "cong_mean": float(wk["congested_agent_ticks_per_agent"].mean()),
                },
                "delta_walkable_minus_fixed": {
                    "delta_rmst95_ticks": d_t95,
                    "delta_rmst95_ci95": [t95_lo, t95_hi],
                    "delta_safe_pp": d_safe,
                    "delta_safe_ci95": [s_lo, s_hi],
                    "delta_peak_rho": d_rho,
                    "delta_peak_rho_ci95": [r_lo, r_hi],
                    "delta_cong": d_cong,
                    "delta_cong_ci95": [c_lo, c_hi],
                    "wilcoxon_p_t95": p_t95,
                    "wilcoxon_p_safe": p_safe,
                    "wilcoxon_p_cong": p_cong,
                },
            }
            rows.append(
                {
                    "scenario_id": sc,
                    "policy": pol,
                    "fixed_rmst95": round(float(f3["t95_ticks"].mean()), 2),
                    "walkable_rmst95": round(float(wk["t95_ticks"].mean()), 2),
                    "delta_rmst95": round(d_t95, 2),
                    "fixed_safe_pct": round(float(f3["safe_evac_rate_pct"].mean()), 3),
                    "walkable_safe_pct": round(float(wk["safe_evac_rate_pct"].mean()), 3),
                    "delta_safe_pp": round(d_safe, 3),
                    "fixed_peak_rho": round(float(f3["peak_bottleneck_density_agents_m2"].mean()), 3),
                    "walkable_peak_rho": round(float(wk["peak_bottleneck_density_agents_m2"].mean()), 3),
                    "fixed_cong": round(float(f3["congested_agent_ticks_per_agent"].mean()), 2),
                    "walkable_cong": round(float(wk["congested_agent_ticks_per_agent"].mean()), 2),
                    "delta_cong": round(d_cong, 2),
                }
            )
    return out, pd.DataFrame(rows)


def analyze_v13_external(root: Path) -> dict[str, Any]:
    """Summarize NIST/IMO verification checks, Weidmann/Seyfried flow-density comparison, and JuPedSim comparison."""
    res: dict[str, Any] = {}
    ver_p = root / "data" / "v13_verification_standards.csv"
    if ver_p.exists():
        dv = pd.read_csv(ver_p)
        passed = dv["passed"].astype(str).str.lower() == "true"
        by_distinct = dv.assign(_passed=passed).groupby("distinct_test_id", sort=False)["_passed"].all()
        res["verification_standards"] = {
            "rows_total": int(len(dv)),
            "distinct_tests_total": int(len(by_distinct)),
            "distinct_tests_passed": int(by_distinct.sum()),
            "distinct_tests_failed": int((~by_distinct).sum()),
            "distinct_test_pass_map": {str(k): bool(v) for k, v in by_distinct.items()},
            "tests": dv.to_dict(orient="records"),
        }

    fd_p = root / "data" / "v13_flow_density.csv"
    if fd_p.exists():
        dfd = pd.read_csv(fd_p)
        cor = dfd[dfd["experiment_type"] == "corridor_fd"]
        bn = dfd[dfd["experiment_type"] == "bottleneck_width"]
        res["flow_density_comparison"] = {
            "corridor_rows": int(len(cor)),
            "corridor_basics_speed_range_m_s": [
                float(cor["measured_speed_m_per_s"].min()),
                float(cor["measured_speed_m_per_s"].max()),
            ],
            "corridor_weidmann_speed_range_m_s": [
                float(cor["weidmann_speed_m_per_s"].min()),
                float(cor["weidmann_speed_m_per_s"].max()),
            ],
            "corridor_basics_js_range_p_s_m": [
                float(cor["measured_specific_flow_p_per_s_m"].min()),
                float(cor["measured_specific_flow_p_per_s_m"].max()),
            ],
            "corridor_weidmann_js_range_p_s_m": [
                float(cor["weidmann_specific_flow_p_per_s_m"].min()),
                float(cor["weidmann_specific_flow_p_per_s_m"].max()),
            ],
            "bottleneck_rows": int(len(bn)),
            "bottleneck_basics_flow_range_p_s": [
                float(bn["measured_flow_p_per_s"].min()),
                float(bn["measured_flow_p_per_s"].max()),
            ],
            "bottleneck_seyfried_19w_range_p_s": [
                float(bn["seyfried_linear_19w_p_per_s"].min()),
                float(bn["seyfried_linear_19w_p_per_s"].max()),
            ],
        }

    jps_p = root / "data" / "v13_jupedsim_comparison.csv"
    bas_p = root / "data" / "v13_basics_zero_hazard.csv"
    if jps_p.exists() and bas_p.exists():
        dj = pd.read_csv(jps_p).sort_values("seed")
        db = pd.read_csv(bas_p).sort_values("seed")
        if np.array_equal(dj["seed"].to_numpy(), db["seed"].to_numpy()):
            d_t95, t95_lo, t95_hi = paired_bootstrap_ci(
                dj["t95_seconds"].to_numpy(dtype=float) - db["t95_seconds"].to_numpy(dtype=float)
            )
            res["jupedsim_zero_hazard_comparison"] = {
                "scenario": "crowd_hall_zero_hazard (300 agents, 140 s horizon)",
                "n_pairs": int(len(dj)),
                "basics": {
                    "mean_t95_s": float(db["t95_seconds"].mean()),
                    "mean_t100_s": float(db["t100_seconds"].mean()),
                    "mean_safe_pct": float(db["safe_evac_rate_pct"].mean()),
                    "min_safe_pct": float(db["safe_evac_rate_pct"].min()),
                },
                "jupedsim_1_4_3": {
                    "mean_t95_s": float(dj["t95_seconds"].mean()),
                    "mean_t100_s": float(dj["t100_seconds"].mean()),
                    "mean_safe_pct": float(dj["safe_evac_rate_pct"].mean()),
                    "min_safe_pct": float(dj["safe_evac_rate_pct"].min()),
                },
                "delta_t95_jps_minus_basics_s": d_t95,
                "delta_t95_ci95_s": [t95_lo, t95_hi],
                "t95_ratio_jps_over_basics": float(dj["t95_seconds"].mean() / db["t95_seconds"].mean()),
            }
    return res


# Exact frozen snapshot from tag v1.2.0 (commit addcffd64117d25382d4475f8731b5ef1411d4aa)
V120_TABLE_IV_CSV = """scenario_id,mode,censored_95,r95_pct,r100_pct,rmst95_ticks,rmst95_sec,rmst100_ticks,km_median_95,safe_evac_pct,trapped,cong_per_ag
kv_school_campus,static,68/100,32.0,0.0,215.6,107.8,280.0,NR,89.07 +/- 6.93,21.82 +/- 13.81,23.04
kv_school_campus,dynamic,12/100,88.0,40.0,102.8,51.4,203.7,"78.0 [76,82]",97.81 +/- 2.98,4.39 +/- 5.96,15.73
odisha_flood_ward,static,93/100,7.0,0.0,272.1,136.1,280.0,NR,89.66 +/- 4.09,12.92 +/- 5.70,16.82
odisha_flood_ward,dynamic,0/100,100.0,39.0,94.0,47.0,212.6,"94.0 [93,95]",99.54 +/- 0.45,0.92 +/- 0.91,10.15
crowd_hall,static,67/100,33.0,0.0,216.1,108.0,280.0,NR,94.43 +/- 1.76,16.70 +/- 5.29,15.61
crowd_hall,dynamic,0/100,100.0,93.0,83.5,41.7,107.9,"83.0 [83,84]",99.95 +/- 0.25,0.14 +/- 0.75,13.65
"""


def compare_v12_vs_v13_table_iv(root: Path, df_new_t4: pd.DataFrame) -> tuple[list[dict[str, Any]], pd.DataFrame]:
    """Compare frozen v1.2.0 (commit addcffd, fixed_3x3) Table IV baseline against v1.3.0 (walkable_only)."""
    df_old = pd.read_csv(StringIO(V120_TABLE_IV_CSV))
    merged = pd.merge(df_old, df_new_t4, on=["scenario_id", "mode"], suffixes=("_v120", "_v130"))
    rows: list[dict[str, Any]] = []
    for _, r in merged.iterrows():
        s_old = float(str(r["safe_evac_pct_v120"]).split(" ")[0])
        s_new = float(str(r["safe_evac_pct_v130"]).split(" ")[0])
        t_old = float(str(r["trapped_v120"]).split(" ")[0])
        t_new = float(str(r["trapped_v130"]).split(" ")[0])
        rows.append(
            {
                "scenario_id": r["scenario_id"],
                "mode": r["mode"],
                "r95_v120": float(r["r95_pct_v120"]),
                "r95_v130": float(r["r95_pct_v130"]),
                "delta_r95_pp": round(float(r["r95_pct_v130"]) - float(r["r95_pct_v120"]), 1),
                "rmst95_v120": float(r["rmst95_ticks_v120"]),
                "rmst95_v130": float(r["rmst95_ticks_v130"]),
                "delta_rmst95_ticks": round(float(r["rmst95_ticks_v130"]) - float(r["rmst95_ticks_v120"]), 1),
                "safe_pct_v120": s_old,
                "safe_pct_v130": s_new,
                "delta_safe_pp": round(s_new - s_old, 2),
                "trapped_v120": t_old,
                "trapped_v130": t_new,
                "delta_trapped": round(t_new - t_old, 2),
                "cong_v120": float(r["cong_per_ag_v120"]),
                "cong_v130": float(r["cong_per_ag_v130"]),
                "delta_cong": round(float(r["cong_per_ag_v130"]) - float(r["cong_per_ag_v120"]), 2),
            }
        )
    return rows, pd.DataFrame(rows)


def _canonicalize_json_floats(obj: Any) -> Any:
    """Normalize IEEE-754 15th/16th-digit BLAS/libm ULP variance across OSes to 12 sig figs."""
    if isinstance(obj, float):
        if obj == 0.0:
            return 0.0
        return float(f"{obj:.12g}")
    if isinstance(obj, dict):
        return {k: _canonicalize_json_floats(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_canonicalize_json_floats(v) for v in obj]
    return obj


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    bench_path = root / "app" / "benchmark_results.csv"
    ablation_path = root / "data" / "ablation_5mode.csv"

    df_bench = pd.read_csv(bench_path)
    table_iv_stats, table_iv_df = analyze_table_iv(df_bench)

    summary: dict[str, Any] = {
        "unit_of_analysis": "simulation_run (paired Mulberry32 seeds; no agent-level pooling)",
        "table_iv": table_iv_stats,
    }
    print("=== TABLE IV: Primary Paired-Seed Benchmark (Exploratory / Tuned-3, M=100, tau=280t=140s) ===")
    print(table_iv_df.to_string(index=False))
    table_iv_df.to_csv(root / "analysis" / "table_iv.csv", index=False)

    if ablation_path.exists():
        df_abl = pd.read_csv(ablation_path)
        table_v_stats, table_v_df = analyze_table_v(df_abl)
        summary["table_v"] = table_v_stats
        print("\n=== TABLE V: Five-Mode Paired Component Ablation (M=100, 1,500 runs) ===")
        print(table_v_df.to_string(index=False))
        table_v_df.to_csv(root / "analysis" / "table_v.csv", index=False)

    holdout_path = root / "data" / "val_holdout_seeds.csv"
    if holdout_path.exists():
        df_hold = pd.read_csv(holdout_path)
        hold_summary: dict[str, Any] = {}
        for sc in SCENARIO_ORDER:
            sub = df_hold[df_hold["scenario_id"] == sc]
            sp = sub[sub["mode"] == "static_pef"].sort_values("seed")
            dt = sub[sub["mode"] == "dynamic_tuned"].sort_values("seed")
            du = sub[sub["mode"] == "dynamic_universal"].sort_values("seed")
            mcn = exact_mcnemar(parse_bool_series(sp["reached_95"]), parse_bool_series(dt["reached_95"]))
            hold_summary[sc] = {
                "analysis_tier": "exploratory_heldout_seeds_on_original_3_layouts",
                "static_pef_r95": float(np.mean(parse_bool_series(sp["reached_95"])) * 100),
                "dynamic_tuned_r95": float(np.mean(parse_bool_series(dt["reached_95"])) * 100),
                "dynamic_universal_r95": float(np.mean(parse_bool_series(du["reached_95"])) * 100),
                "static_pef_safe": float(sp["safe_evac_rate_pct"].mean()),
                "dynamic_tuned_safe": float(dt["safe_evac_rate_pct"].mean()),
                "dynamic_universal_safe": float(du["safe_evac_rate_pct"].mean()),
                "mcnemar_r95_static_vs_tuned": mcn,
            }
        summary["holdout_s2"] = hold_summary

    fair_path = root / "data" / "v13_fair_baselines.csv"
    if fair_path.exists():
        df_fair = pd.read_csv(fair_path)
        fair_stats, fair_df = analyze_policy_suite(
            df_fair, SCENARIO_ORDER, analysis_tier="exploratory_fair_baselines_original_3"
        )
        summary["v13_fair_baselines"] = fair_stats
        fair_df.to_csv(root / "analysis" / "table_v13_fair_baselines.csv", index=False)
        print("\n=== v1.3.0 FAIR BASELINES (Original 3 Scenarios + Scheduled Closures, M=100) ===")
        print(fair_df.to_string(index=False))

    unseen_path = root / "data" / "v13_unseen_layouts.csv"
    if unseen_path.exists():
        df_unseen = pd.read_csv(unseen_path)
        unseen_stats, unseen_df = analyze_policy_suite(
            df_unseen,
            UNSEEN_SCENARIO_ORDER,
            analysis_tier="post_fix_rerun_unseen_3_after_cardinal_step_fix",
            holm_primary=True,
        )
        summary["v13_unseen_layouts"] = unseen_stats
        unseen_df.to_csv(root / "analysis" / "table_v13_unseen_layouts.csv", index=False)
        print("\n=== v1.3.0 POST-FIX UNSEEN TEST LAYOUTS (Rerun After Cardinal-Step Fix, S2, M=100) ===")
        print(unseen_df.to_string(index=False))

    dens_path = root / "data" / "v13_density_ab.csv"
    if dens_path.exists():
        df_dens = pd.read_csv(dens_path)
        dens_stats, dens_df = analyze_density_ab(df_dens)
        summary["v13_density_ab"] = dens_stats
        dens_df.to_csv(root / "analysis" / "table_v13_density_ab.csv", index=False)
        print("\n=== v1.3.0 DENSITY KERNEL A/B (fixed_3x3 vs walkable_only, M=100) ===")
        print(dens_df.to_string(index=False))

    ext_stats = analyze_v13_external(root)
    if ext_stats:
        summary["v13_external_and_standards"] = ext_stats

    v12_diff = compare_v12_vs_v13_table_iv(root, table_iv_df)
    if v12_diff is not None:
        diff_rows, diff_df = v12_diff
        summary["v12_vs_v13_table_iv_diff"] = diff_rows
        diff_df.to_csv(root / "analysis" / "table_v12_vs_v13_diff.csv", index=False)
        print("\n=== OLD (v1.2.0 fixed_3x3) vs NEW (v1.3.0 walkable_only) TABLE IV DELTAS ===")
        print(diff_df.to_string(index=False))

    summary = _canonicalize_json_floats(summary)
    out_json = root / "analysis" / "survival_stats.json"
    out_json.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"\nSaved full statistical summary -> {out_json}")


if __name__ == "__main__":
    main()
