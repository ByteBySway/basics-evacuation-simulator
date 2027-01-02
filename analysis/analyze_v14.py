#!/usr/bin/env python3
"""Portable v1.4.x analysis and figure generator (matched-seed effect sizes, 95% CIs, Weidmann RMSE/MAPE, JuPedSim RMST95)."""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

SC_LABELS = {
    "kv_school_campus": "KV School\n(Fire, S1)",
    "odisha_flood_ward": "Odisha Ward\n(Flood, S1)",
    "crowd_hall": "Crowd Hall\n(Fire, S1)",
    "phc_clinic_fire_test": "PHC Clinic\n(Fire, S2)",
    "hostel_corridor_fire_test": "Hostel Corr.\n(Fire, S2)",
    "coastal_bazaar_flood_test": "Coastal Bazaar\n(Flood, S2)",
}
ALL_POLS = [
    "legacy_static",
    "static_closure_aware",
    "replan_on_closure",
    "periodic_zero_weight",
    "dynamic",
]
S1_SCS = ["kv_school_campus", "odisha_flood_ward", "crowd_hall"]
S2_SCS = ["phc_clinic_fire_test", "hostel_corridor_fire_test", "coastal_bazaar_flood_test"]


def load_csv(path: Path) -> dict:
    by_sc_pol: dict = defaultdict(dict)
    with path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            seed = int(row["seed"])
            by_sc_pol[(row["scenario_id"], row["policy"])][seed] = {
                "safe": float(row["safe_evac_rate_pct"]),
                "t95": float(row["t95_ticks"]),
                "t95_s": float(row["t95_seconds"]),
                "r95": 1.0 if row["reached_95"] == "true" else 0.0,
                "r100": 1.0 if row["reached_100"] == "true" else 0.0,
                "cong": float(row["congested_agent_ticks_per_agent"]),
                "trap": float(row["trapped_count"]),
                "unres": float(row["unresolved_count"]),
                "s1": float(row["mean_stage1_ms"]),
                "s2": float(row["mean_stage2_ms"]),
                "s3": float(row["mean_stage3_ms"]),
                "pkd": float(row["peak_bottleneck_density_agents_m2"]),
            }
    return by_sc_pol


def paired_stats(a: list[float], b: list[float], seed_rng: int = 202701) -> dict:
    d = np.asarray(a, dtype=float) - np.asarray(b, dtype=float)
    n = len(d)
    mean = float(np.mean(d))
    sd = float(np.std(d, ddof=1)) if n > 1 else 0.0
    se = sd / math.sqrt(n) if n > 0 else 0.0
    ci_lo = mean - 1.9842 * se
    ci_hi = mean + 1.9842 * se
    dz = mean / sd if sd > 1e-12 else 0.0
    nz = d[np.abs(d) > 1e-12]
    if len(nz) == 0:
        rrb = 0.0
    else:
        abs_nz = np.abs(nz)
        order = np.argsort(abs_nz)
        ranks = np.empty_like(abs_nz)
        i = 0
        while i < len(abs_nz):
            j = i
            while j + 1 < len(abs_nz) and abs_nz[order[j + 1]] == abs_nz[order[i]]:
                j += 1
            ranks[order[i : j + 1]] = 0.5 * (i + j) + 1.0
            i = j + 1
        w_pos = float(np.sum(ranks[nz > 0]))
        w_neg = float(np.sum(ranks[nz < 0]))
        rrb = (w_pos - w_neg) / (w_pos + w_neg) if (w_pos + w_neg) > 0 else 0.0
    rng = np.random.default_rng(seed_rng)
    idx = rng.integers(0, n, size=(2000, n))
    b_meds = np.median(d[idx], axis=1)
    return {
        "n": n,
        "mean": round(mean, 4),
        "sd": round(sd, 4),
        "ci95": [round(ci_lo, 4), round(ci_hi, 4)],
        "cohens_dz": round(dz, 3),
        "rank_biserial": round(rrb, 3),
        "median": round(float(np.median(d)), 4),
        "med_boot_ci95": [
            round(float(np.percentile(b_meds, 2.5)), 4),
            round(float(np.percentile(b_meds, 97.5)), 4),
        ],
    }


def policy_summary(rows_dict: dict) -> dict:
    vals = list(rows_dict.values())
    n = len(vals)
    return {
        "n": n,
        "r95_pct": round(100.0 * sum(v["r95"] for v in vals) / n, 1),
        "r100_pct": round(100.0 * sum(v["r100"] for v in vals) / n, 1),
        "rmst95_ticks": round(float(np.mean([min(v["t95"], 280.0) for v in vals])), 2),
        "rmst95_s": round(float(np.mean([min(v["t95_s"], 140.0) for v in vals])), 2),
        "safe_pct": round(float(np.mean([v["safe"] for v in vals])), 2),
        "trap_mean": round(float(np.mean([v["trap"] for v in vals])), 2),
        "unres_mean": round(float(np.mean([v["unres"] for v in vals])), 2),
        "cong_mean": round(float(np.mean([v["cong"] for v in vals])), 2),
        "pkd_mean": round(float(np.mean([v["pkd"] for v in vals])), 2),
        "total_ms": round(float(np.mean([v["s1"] + v["s2"] + v["s3"] for v in vals])), 4),
        "s1_ms": round(float(np.mean([v["s1"] for v in vals])), 4),
        "s2_ms": round(float(np.mean([v["s2"] for v in vals])), 4),
        "s3_ms": round(float(np.mean([v["s3"] for v in vals])), 4),
    }


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=root / "data" / "v14")
    ap.add_argument("--jupedsim-csv", type=Path, default=root / "data" / "v13_jupedsim_comparison.csv")
    ap.add_argument("--out-stats", type=Path, default=root / "analysis" / "v14_summary_stats.json")
    ap.add_argument("--fig-dir", type=Path, default=root / "analysis" / "figures")
    args = ap.parse_args()

    args.out_stats.parent.mkdir(parents=True, exist_ok=True)
    args.fig_dir.mkdir(parents=True, exist_ok=True)

    summary: dict = {}
    for tag in ("cap0", "cap13"):
        merged: dict = {}
        merged.update(load_csv(args.data_dir / f"v14_fair_baselines_{tag}.csv"))
        merged.update(load_csv(args.data_dir / f"v14_unseen_layouts_{tag}.csv"))
        tag_res: dict = {"policies": {}, "dyn_vs_pzw": {}, "dyn_vs_leg": {}}
        for sc in S1_SCS + S2_SCS:
            tag_res["policies"][sc] = {
                pol: policy_summary(merged[(sc, pol)]) for pol in ALL_POLS
            }
            seeds = sorted(merged[(sc, "dynamic")].keys())
            dyn_safe = [merged[(sc, "dynamic")][s]["safe"] for s in seeds]
            pzw_safe = [merged[(sc, "periodic_zero_weight")][s]["safe"] for s in seeds]
            leg_safe = [merged[(sc, "legacy_static")][s]["safe"] for s in seeds]
            dyn_t95s = [min(merged[(sc, "dynamic")][s]["t95_s"], 140.0) for s in seeds]
            pzw_t95s = [min(merged[(sc, "periodic_zero_weight")][s]["t95_s"], 140.0) for s in seeds]
            leg_t95s = [min(merged[(sc, "legacy_static")][s]["t95_s"], 140.0) for s in seeds]
            dyn_r95 = [merged[(sc, "dynamic")][s]["r95"] * 100.0 for s in seeds]
            pzw_r95 = [merged[(sc, "periodic_zero_weight")][s]["r95"] * 100.0 for s in seeds]
            dyn_cong = [merged[(sc, "dynamic")][s]["cong"] for s in seeds]
            pzw_cong = [merged[(sc, "periodic_zero_weight")][s]["cong"] for s in seeds]
            tag_res["dyn_vs_pzw"][sc] = {
                "delta_safe_pp": paired_stats(dyn_safe, pzw_safe),
                "delta_rmst95_s": paired_stats(dyn_t95s, pzw_t95s),
                "delta_r95_pp": paired_stats(dyn_r95, pzw_r95),
                "delta_cong": paired_stats(dyn_cong, pzw_cong),
            }
            tag_res["dyn_vs_leg"][sc] = {
                "delta_safe_pp": paired_stats(dyn_safe, leg_safe),
                "delta_rmst95_s": paired_stats(dyn_t95s, leg_t95s),
            }
        summary[tag] = tag_res

    std = json.loads((args.data_dir / "v14_standards_and_flow.json").read_text(encoding="utf-8"))
    with args.jupedsim_csv.open(encoding="utf-8") as jf:
        jps_rows = list(csv.DictReader(jf))
    jps_t95_rmst = [min(float(r["t95_seconds"]), 140.0) for r in jps_rows]
    jps_uncens = sorted(float(r["t95_seconds"]) for r in jps_rows if r["reached_95"] == "true")
    jps_mean = float(np.mean(jps_t95_rmst))
    jps_cens = sum(1 for r in jps_rows if r["reached_95"] != "true")
    jps_med_uncens = float(np.median(jps_uncens)) if jps_uncens else 0.0

    def compute_weidmann_pair(fd_rows: list[dict], v_key: str, vw_key: str) -> dict:
        errs = [p[v_key] - p[vw_key] for p in fd_rows]
        rmse = math.sqrt(sum(e * e for e in errs) / len(errs))
        mape = 100.0 * sum(abs(e) / p[vw_key] for e, p in zip(errs, fd_rows)) / len(errs)
        rats = [p[v_key] / p[vw_key] for p in fd_rows]
        return {
            "rmse_m_s": round(rmse, 4),
            "mape_pct": round(mape, 2),
            "ratio_min": round(min(rats), 3),
            "ratio_max": round(max(rats), 3),
        }

    weidmann_metrics: dict = {}
    for tag in ("cap0", "cap13"):
        fd_rows = std[tag]["corridor_fd"]
        weidmann_metrics[tag] = {
            "denominator": "active_before_and_after_agent_ticks",
            "total_samples": sum(p["samples_total"] for p in fd_rows),
            "total_exited_during_step": sum(p["samples_exited_during_step"] for p in fd_rows),
            "total_neg_dx": sum(p["samples_neg_dx"] for p in fd_rows),
            "total_nonzero_dy": sum(p["samples_nonzero_dy"] for p in fd_rows),
            "v_2d_vs_rho_local": compute_weidmann_pair(fd_rows, "v_obs", "v_weidmann"),
            "v_2d_incl_exit_vs_rho_local": compute_weidmann_pair(fd_rows, "v_obs_incl_exit", "v_weidmann"),
            "v_fwd_vs_rho_local": compute_weidmann_pair(fd_rows, "v_fwd", "v_weidmann"),
            "v_2d_vs_rho_macro": compute_weidmann_pair(fd_rows, "v_obs", "v_weidmann_macro"),
            "v_fwd_vs_rho_macro": compute_weidmann_pair(fd_rows, "v_fwd", "v_weidmann_macro"),
        }

    summary["weidmann_metrics"] = weidmann_metrics
    summary["jupedsim_summary"] = {
        "n_trials": len(jps_rows),
        "censored_at_tau": jps_cens,
        "tau_s": 140.0,
        "rmst95_s": round(jps_mean, 3),
        "uncensored_median_t95_s": round(jps_med_uncens, 3),
    }

    args.out_stats.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 8.5,
        "axes.spines.top": False,
        "axes.spines.right": False,
    })

    scs = S1_SCS + S2_SCS
    x = np.arange(len(scs))
    w = 0.36
    fig, axes = plt.subplots(1, 2, figsize=(10.2, 3.8), dpi=300)
    for idx, (metric_key, title, ylabel) in enumerate([
        ("delta_safe_pp", "(a) True λ/μ Safety Gain: Dynamic - Periodic (λ=μ=0)", "Δ Safe Evacuated (percentage points)"),
        ("delta_rmst95_s", "(b) True λ/μ Time Trade-off: Dynamic - Periodic (λ=μ=0)", "Δ RMST₉₅ (seconds; negative = faster)"),
    ]):
        ax = axes[idx]
        for j, (tag, col, lbl) in enumerate([
            ("cap0", "#1b4f72", "Unthrottled (cap = 0)"),
            ("cap13", "#d35400", "SFPE cap = 1.3 p/s/m"),
        ]):
            means = [summary[tag]["dyn_vs_pzw"][sc][metric_key]["mean"] for sc in scs]
            los = [m - summary[tag]["dyn_vs_pzw"][sc][metric_key]["ci95"][0] for m, sc in zip(means, scs)]
            his = [summary[tag]["dyn_vs_pzw"][sc][metric_key]["ci95"][1] - m for m, sc in zip(means, scs)]
            ax.bar(x + (-0.5 + j) * w, means, width=w * 0.92, color=col, alpha=0.90, label=lbl, zorder=3)
            ax.errorbar(x + (-0.5 + j) * w, means, yerr=[los, his], fmt="none", ecolor="#111111", elinewidth=1.0, capsize=2.8, zorder=4)
        ax.axhline(0, color="#333333", linewidth=0.9, zorder=2)
        if metric_key == "delta_safe_pp":
            ax.axhspan(-2.0, 2.0, color="#e8f4f8", alpha=0.8, zorder=1, label="±2 pp equiv. band")
            ax.set_ylim(-2.3, 4.55)
            ax.text(1.0, 4.38, "S1 Tuning", ha="center", va="top", fontsize=7.5, color="#555555", fontweight="bold")
            ax.text(4.0, 4.38, "S2 Unseen (post-fix)", ha="center", va="top", fontsize=7.5, color="#555555", fontweight="bold")
        else:
            ax.set_ylim(-26.5, 9.2)
            ax.text(1.0, 8.6, "S1 Tuning", ha="center", va="top", fontsize=7.5, color="#555555", fontweight="bold")
            ax.text(4.0, 8.6, "S2 Unseen (post-fix)", ha="center", va="top", fontsize=7.5, color="#555555", fontweight="bold")
        ax.axvline(2.5, color="#888888", linestyle="--", linewidth=0.8, zorder=2)
        ax.set_xticks(x)
        ax.set_xticklabels([SC_LABELS[sc] for sc in scs], fontsize=7.2)
        ax.set_ylabel(ylabel, fontsize=8.2)
        ax.set_title(title, fontsize=8.8, fontweight="bold", pad=8)
        ax.grid(axis="y", color="#e6e6e6", linewidth=0.6, zorder=0)
        ax.legend(fontsize=6.9, frameon=True, facecolor="white", edgecolor="#dddddd", loc="lower left")
    plt.tight_layout(w_pad=2.2)
    fig.savefig(args.fig_dir / "fig_v14_fair_comparison.png", bbox_inches="tight", dpi=300)
    plt.close(fig)

    fig, axes = plt.subplots(1, 3, figsize=(10.2, 3.1), dpi=300)
    ax = axes[0]
    labels4 = ["Unthrottled\n(cap = 0)", "SFPE Cap\n(1.3 p/s/m)"]
    x4 = np.arange(2)
    w4 = 0.34
    packed_vals = [std["cap0"]["test4_1m_door_flow_ps"], std["cap13"]["test4_1m_door_flow_ps"]]
    full_vals = [
        std["cap0"]["test4_fullroom_2_5_pm2"]["mean_flow_ps"],
        std["cap13"]["test4_fullroom_2_5_pm2"]["mean_flow_ps"],
    ]
    b_pk = ax.bar(x4 - w4 / 2, packed_vals, width=w4, color=["#c0392b", "#27ae60"], alpha=0.88, label="Packed 4.0 p/m² (25 m²)", zorder=3)
    b_fl = ax.bar(x4 + w4 / 2, full_vals, width=w4, color=["#7b241c", "#145a32"], alpha=0.95, label="Full-room 2.5 p/m² (40 m²)", zorder=3)
    ax.axhline(1.33, color="#222222", linestyle="--", linewidth=1.1, label="IMO/NIST limit (1.33 p/s)", zorder=4)
    for bars_grp in (b_pk, b_fl):
        for b in bars_grp:
            v = b.get_height()
            ax.text(b.get_x() + b.get_width() / 2, v + 0.16, f"{v:.2f}", ha="center", va="bottom", fontsize=6.6, fontweight="bold")
    ax.set_xticks(x4)
    ax.set_xticklabels(labels4, fontsize=7.6)
    ax.set_ylim(0, 9.1)
    ax.set_ylabel("Whole-Period Mean Flow (p/s)", fontsize=7.8)
    ax.set_title("(a) Test 4: Packed vs. Full-Room\n(1.0 m door, 100 agents; peak 1 s = 2 p/s)", fontsize=7.8, fontweight="bold")
    ax.grid(axis="y", color="#e6e6e6", linewidth=0.6, zorder=0)
    ax.legend(fontsize=6.0, frameon=True, facecolor="white", loc="upper right")

    ax = axes[1]
    ax.axhspan(1.6, 2.4, color="#d4efdf", alpha=0.75, zorder=1, label="Target band (1.6-2.4×)")
    r0, r1 = std["cap0"]["test9_ratios"], std["cap13"]["test9_ratios"]
    bp = ax.boxplot([r0, r1], tick_labels=["Unthrottled\n(cap = 0)", "SFPE Cap\n(1.3 p/s/m)"], patch_artist=True, widths=0.42, zorder=3)
    for patch, col in zip(bp["boxes"], ["#d98880", "#f0b27a"]):
        patch.set_facecolor(col)
    for i, (arr, m) in enumerate([(r0, std["cap0"]["test9_10seed_mean"]), (r1, std["cap13"]["test9_10seed_mean"])], 1):
        ax.text(i, max(arr) + 0.08, f"mean {m:.2f}×", ha="center", va="bottom", fontsize=7.6, fontweight="bold")
    ax.set_ylim(0.95, 2.6)
    ax.set_ylabel("T₂ doors / T₄ doors", fontsize=8.0)
    ax.set_title("(b) IMO Test 9 Exit Halving\n(10 seeds, 300 agents)", fontsize=8.3, fontweight="bold")
    ax.grid(axis="y", color="#e6e6e6", linewidth=0.6, zorder=0)
    ax.legend(fontsize=6.8, frameon=True, facecolor="white", loc="upper left")

    ax = axes[2]
    vals3 = [std["cap0"]["zero_hazard_crowd_hall_t95_mean"], std["cap13"]["zero_hazard_crowd_hall_t95_mean"], jps_mean]
    bars3 = ax.bar(["BASICs\n(cap = 0)", "BASICs\n(1.3 p/s/m)", "JuPedSim\n1.4.3"], vals3, color=["#1b4f72", "#d35400", "#5d6d7e"], width=0.58, zorder=3)
    for b, v in zip(bars3, vals3):
        ax.text(b.get_x() + b.get_width() / 2, v + 3.0, f"{v:.1f} s", ha="center", va="bottom", fontsize=7.6, fontweight="bold")
    ax.set_ylim(0, 150)
    ax.set_ylabel("RMST₉₅ at τ = 140 s (seconds)", fontsize=7.8)
    ax.set_title("(c) Zero-Hazard Crowd Hall\nvs. JuPedSim 1.4.3 (RMST₉₅, CSV)", fontsize=7.9, fontweight="bold")
    ax.grid(axis="y", color="#e6e6e6", linewidth=0.6, zorder=0)
    plt.tight_layout(w_pad=1.8)
    fig.savefig(args.fig_dir / "fig_v14_standards_and_cap.png", bbox_inches="tight", dpi=300)
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(9.6, 3.2), dpi=300)
    ax = axes[0]
    fd0, fd1 = std["cap0"]["corridor_fd"], std["cap13"]["corridor_fd"]
    rho_grid = np.linspace(0.05, 5.2, 200)
    ax.plot(rho_grid, 1.34 * (1 - np.exp(-1.913 * (1.0 / rho_grid - 1.0 / 5.4))), color="#222222", linewidth=1.6, label="Weidmann (1993) Kladek", zorder=2)
    ax.scatter([p["rho"] for p in fd0], [p["v_obs"] for p in fd0], color="#1b4f72", s=32, label="v₂D vs. ρ_local (cap=0)", zorder=4)
    ax.scatter([p["rho_macro"] for p in fd0], [p["v_obs"] for p in fd0], facecolors="none", edgecolors="#1b4f72", marker="D", s=32, linewidths=1.1, label="v₂D vs. ρ_macro (cap=0)", zorder=4)
    ax.scatter([p["rho"] for p in fd1], [p["v_obs"] for p in fd1], color="#d35400", marker="^", s=32, label="v₂D vs. ρ_local (cap=1.3)", zorder=5)
    ax.scatter([p["rho"] for p in fd0], [p["v_fwd"] for p in fd0], color="#7f8c8d", marker="x", s=26, linewidths=1.0, label="v_fwd signed (cap=0)", zorder=3)
    ax.set_xlabel("Corridor Density ρ (agents/m²)", fontsize=8.1)
    ax.set_ylabel("Unfiltered Speed v (m/s)", fontsize=8.1)
    ax.set_title("(a) Unfiltered Corridor Speed-Density vs. Weidmann (1993)", fontsize=8.1, fontweight="bold")
    ax.set_xlim(0, 4.0)
    ax.set_ylim(0, 1.48)
    ax.grid(color="#e6e6e6", linewidth=0.6, zorder=0)
    ax.legend(fontsize=6.0, frameon=True, facecolor="white", loc="upper right")

    ax = axes[1]
    bn0, bn1 = std["cap0"]["bottleneck_sweep"], std["cap13"]["bottleneck_sweep"]
    ws = [b["width_m"] for b in bn0]
    ax.plot(ws, [b["seyfried_19w"] for b in bn0], color="#222222", linestyle="--", linewidth=1.4, label="Seyfried (2009) 1.9·w")
    ax.plot(ws, [1.3 * w for w in ws], color="#1e8449", linestyle=":", linewidth=1.5, label="SFPE Handbook 1.3·w")
    ax.plot(ws, [b["flow_p_s"] for b in bn0], "o-", color="#1b4f72", linewidth=1.4, markersize=5, label="BASICs (cap = 0)")
    ax.plot(ws, [b["flow_p_s"] for b in bn1], "^-", color="#d35400", linewidth=1.4, markersize=5, label="BASICs (1.3 p/s/m)")
    ax.set_xlabel("Doorway Width w (m)", fontsize=8.1)
    ax.set_ylabel("Throughput Flow J (p/s)", fontsize=8.1)
    ax.set_title("(b) Bottleneck Flow vs. Doorway Width", fontsize=8.5, fontweight="bold")
    ax.grid(color="#e6e6e6", linewidth=0.6, zorder=0)
    ax.legend(fontsize=7.0, frameon=True, facecolor="white")
    plt.tight_layout(w_pad=2.0)
    fig.savefig(args.fig_dir / "fig_v14_weidmann_bottleneck.png", bbox_inches="tight", dpi=300)
    plt.close(fig)
    print(f"Wrote {args.out_stats} and 3 v1.4.x figures -> {args.fig_dir}")


if __name__ == "__main__":
    main()
