#!/usr/bin/env python3
"""
BASICs Reproducibility Suite — Figure Generation (Figures 3-6)
Reproduces Figures 3, 4, 5, and 6 directly from app/benchmark_results.csv
and data/*.csv into analysis/figures/.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

SCENARIO_ORDER = ["kv_school_campus", "odisha_flood_ward", "crowd_hall"]
SCENARIO_SHORT = {
    "kv_school_campus": "KV School",
    "odisha_flood_ward": "Odisha Ward",
    "crowd_hall": "Crowd Hall",
}
SCENARIO_COLORS = {
    "kv_school_campus": "#1f77b4",
    "odisha_flood_ward": "#2ca02c",
    "crowd_hall": "#d62728",
}

plt.rcParams.update(
    {
        "font.size": 9,
        "axes.titlesize": 10,
        "axes.titleweight": "bold",
        "figure.dpi": 200,
    }
)


def bootstrap_mean_ci(vals: np.ndarray, B: int = 2000, seed: int = 42) -> tuple[float, float, float]:
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(vals), size=(B, len(vals)))
    means = np.mean(vals[idx], axis=1)
    lo, hi = np.percentile(means, [2.5, 97.5])
    return float(np.mean(vals)), float(lo), float(hi)


def plot_fig3(df_bench: pd.DataFrame, out_dir: Path) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(13.5, 4.0))

    # (a) Paired T95 boxplots
    ax = axes[0]
    positions = []
    data = []
    colors = []
    pos = 1
    for sc in SCENARIO_ORDER:
        for mode, col in [("static", "#9aa0a6"), ("dynamic", "#0b8043")]:
            vals = df_bench[(df_bench["scenario_id"] == sc) & (df_bench["mode"] == mode)]["t95_seconds"].to_numpy()
            positions.append(pos)
            data.append(vals)
            colors.append(col)
            pos += 1
        pos += 0.6
    bp = ax.boxplot(data, positions=positions, widths=0.65, patch_artist=True, showfliers=False)
    for patch, c in zip(bp["boxes"], colors):
        patch.set_facecolor(c)
        patch.set_alpha(0.65)
    rng = np.random.default_rng(42)
    for p_x, vals in zip(positions, data):
        jitter = rng.uniform(-0.18, 0.18, size=len(vals))
        ax.scatter(p_x + jitter, vals, s=6, alpha=0.35, color="#222222")
    ax.axhline(140.0, linestyle="--", color="#444444", linewidth=1.0, label="140 s right-censor cap (did not reach 95%)")
    ax.set_xticks([1.5, 4.1, 6.7])
    ax.set_xticklabels([SCENARIO_SHORT[s] for s in SCENARIO_ORDER])
    ax.set_ylabel(r"Capped $T_{95}$ (s; 140 s = right-censored)")
    ax.set_title(r"(a) Paired $T_{95}$ ($M=100$, $\tau=140$ s)")
    ax.legend(fontsize=7, loc="center right")
    ax.grid(axis="y", alpha=0.3)

    # (b) Empirical CDF of R95
    ax = axes[1]
    t_grid = np.linspace(0, 140, 281)
    for sc in SCENARIO_ORDER:
        c = SCENARIO_COLORS[sc]
        for mode, ls, lbl_suffix in [("dynamic", "-", "Dyn"), ("static", "--", "Stat")]:
            sub = df_bench[(df_bench["scenario_id"] == sc) & (df_bench["mode"] == mode)]
            reached = sub["reached_95"].astype(str).str.lower().eq("true").to_numpy()
            times = sub["t95_seconds"].to_numpy()
            cdf = [np.mean(reached & (times <= t)) * 100.0 for t in t_grid]
            ax.plot(t_grid, cdf, linestyle=ls, color=c, linewidth=1.6, label=f"{lbl_suffix}: {SCENARIO_SHORT[sc]}")
    ax.set_xlabel("Elapsed Time (s)")
    ax.set_ylabel("Trials Reaching 95% (%)")
    ax.set_title("(b) Completion CDF ($R_{95}$)")
    ax.set_ylim(-2, 104)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7, loc="lower right")

    # (c) Mean trapped occupants with 95% bootstrap CI
    ax = axes[2]
    x = np.arange(len(SCENARIO_ORDER))
    w = 0.35
    for idx_m, (mode, lbl, col) in enumerate([("static", "Static", "#9aa0a6"), ("dynamic", "Dynamic", "#0b8043")]):
        means, err_lo, err_hi = [], [], []
        for sc in SCENARIO_ORDER:
            vals = df_bench[(df_bench["scenario_id"] == sc) & (df_bench["mode"] == mode)]["trapped_count"].to_numpy()
            m, lo, hi = bootstrap_mean_ci(vals)
            means.append(m)
            err_lo.append(m - lo)
            err_hi.append(hi - m)
        ax.bar(x + (idx_m - 0.5) * w, means, width=w, yerr=[err_lo, err_hi], capsize=3, color=col, alpha=0.85, label=lbl)
    ax.set_xticks(x)
    ax.set_xticklabels([SCENARIO_SHORT[s] for s in SCENARIO_ORDER])
    ax.set_ylabel("Mean Trapped (95% CI)")
    ax.set_title("(c) Trapped Agents")
    ax.grid(axis="y", alpha=0.3)
    ax.legend(fontsize=8)

    fig.tight_layout()
    fig.savefig(out_dir / "fig3_primary_benchmark.png")
    plt.close(fig)


def plot_fig4(df_abl: pd.DataFrame, out_dir: Path) -> None:
    modes = ["static_no_pef", "static_pef", "hazard_only", "crowd_only", "dynamic"]
    mode_labels = ["No-PEF Stat", "PEF Stat", "Haz Only", "Crowd Only", "Full Dyn"]
    mode_colors = ["#7f7f7f", "#bcbd22", "#d62728", "#ff7f0e", "#0b8043"]

    fig, axes = plt.subplots(2, 2, figsize=(11.5, 7.2))
    x = np.arange(len(SCENARIO_ORDER))
    w = 0.15

    # (a) RMST95 (s)
    ax = axes[0, 0]
    for i, (m, lbl, col) in enumerate(zip(modes, mode_labels, mode_colors)):
        vals = [df_abl[(df_abl["scenario_id"] == sc) & (df_abl["mode"] == m)]["t95_seconds"].mean() for sc in SCENARIO_ORDER]
        ax.bar(x + (i - 2) * w, vals, width=w, color=col, label=lbl)
    ax.set_xticks(x)
    ax.set_xticklabels([SCENARIO_SHORT[s] for s in SCENARIO_ORDER])
    ax.set_ylabel(r"Mean $\mathrm{RMST}_{95}$ (s)")
    ax.set_title(r"(a) Evacuation Time ($\mathrm{RMST}_{95}$, $\tau=140$ s)")
    ax.grid(axis="y", alpha=0.3)

    # (b) Safe Evacuation Rate (%)
    ax = axes[0, 1]
    for i, (m, lbl, col) in enumerate(zip(modes, mode_labels, mode_colors)):
        vals = [df_abl[(df_abl["scenario_id"] == sc) & (df_abl["mode"] == m)]["safe_evac_rate_pct"].mean() for sc in SCENARIO_ORDER]
        ax.bar(x + (i - 2) * w, vals, width=w, color=col, label=lbl)
    ax.axhline(95.0, linestyle="--", color="#333333", linewidth=1.0)
    ax.set_xticks(x)
    ax.set_xticklabels([SCENARIO_SHORT[s] for s in SCENARIO_ORDER])
    ax.set_ylim(75, 102)
    ax.set_ylabel("Safe Evacuated (%)")
    ax.set_title("(b) Safe Evacuation Rate (%)")
    ax.grid(axis="y", alpha=0.3)
    ax.legend(fontsize=7, ncol=2)

    # (c) Congestion Burden
    ax = axes[1, 0]
    for i, (m, lbl, col) in enumerate(zip(modes, mode_labels, mode_colors)):
        vals = [df_abl[(df_abl["scenario_id"] == sc) & (df_abl["mode"] == m)]["congested_agent_ticks_per_agent"].mean() for sc in SCENARIO_ORDER]
        ax.bar(x + (i - 2) * w, vals, width=w, color=col, label=lbl)
    ax.set_xticks(x)
    ax.set_xticklabels([SCENARIO_SHORT[s] for s in SCENARIO_ORDER])
    ax.set_ylabel("Congested Agent-Ticks / Agent")
    ax.set_title("(c) Congestion Burden")
    ax.grid(axis="y", alpha=0.3)

    # (d) KV School Exit Redistribution
    ax = axes[1, 1]
    kv = df_abl[df_abl["scenario_id"] == "kv_school_campus"]
    # Identify the 3 exit group IDs sorted by aggregate count
    group_totals: dict[str, int] = {}
    for raw in kv["exit_group_counts"].dropna():
        for k, v in json.loads(raw).items():
            group_totals[k] = group_totals.get(k, 0) + int(v)
    groups = sorted(group_totals.keys())
    bottoms = np.zeros(len(modes))
    xm = np.arange(len(modes))
    g_colors = ["#1f77b4", "#ff7f0e", "#2ca02c", "#9467bd"]
    for gi, g in enumerate(groups):
        shares = []
        for m in modes:
            sub = kv[kv["mode"] == m]
            tot = 0
            g_sum = 0
            for raw in sub["exit_group_counts"].dropna():
                d = json.loads(raw)
                tot += sum(d.values())
                g_sum += d.get(g, 0)
            shares.append((g_sum / tot * 100.0) if tot > 0 else 0.0)
        shares_arr = np.array(shares)
        ax.bar(xm, shares_arr, bottom=bottoms, width=0.55, color=g_colors[gi % len(g_colors)], label=f"Exit {g}")
        bottoms += shares_arr
    ax.set_xticks(xm)
    ax.set_xticklabels(mode_labels, rotation=15)
    ax.set_ylabel("Share of Evacuees (%)")
    ax.set_title("(d) KV School Exit Redistribution")
    ax.set_ylim(0, 105)
    ax.legend(fontsize=7, loc="upper right")
    ax.grid(axis="y", alpha=0.3)

    fig.tight_layout()
    fig.savefig(out_dir / "fig4_ablation_and_exits.png")
    plt.close(fig)


def plot_fig5(df_k: pd.DataFrame, df_lm: pd.DataFrame, out_dir: Path) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(11.5, 7.2))
    ks = sorted(df_k["reroute_interval"].unique())

    # (a) Safe % vs k
    ax = axes[0, 0]
    for sc in SCENARIO_ORDER:
        vals = [df_k[(df_k["scenario_id"] == sc) & (df_k["reroute_interval"] == k)]["safe_evac_rate_pct"].mean() for k in ks]
        ax.plot(range(len(ks)), vals, marker="o", color=SCENARIO_COLORS[sc], label=SCENARIO_SHORT[sc])
    ax.set_xticks(range(len(ks)))
    ax.set_xticklabels([str(k) for k in ks])
    ax.set_xlabel("Reroute Interval $k$ (ticks)")
    ax.set_ylabel("Mean Safe Evac (%)")
    ax.set_title("(a) Survival vs. Reroute Interval $k$")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)

    # (b) Stage 3 Dijkstra ms/tick vs k
    ax = axes[0, 1]
    for sc in SCENARIO_ORDER:
        vals = [df_k[(df_k["scenario_id"] == sc) & (df_k["reroute_interval"] == k)]["mean_stage3_ms"].mean() for k in ks]
        ax.plot(range(len(ks)), vals, marker="s", color=SCENARIO_COLORS[sc], label=SCENARIO_SHORT[sc])
    ax.set_xticks(range(len(ks)))
    ax.set_xticklabels([str(k) for k in ks])
    ax.set_xlabel("Reroute Interval $k$ (ticks)")
    ax.set_ylabel("Stage 3 Time (ms/tick)")
    ax.set_title("(b) Dijkstra Latency vs. Interval $k$")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)

    # (c) & (d) (lambda, mu) heatmaps
    lambdas = sorted(df_lm["lambda"].unique())
    mus = sorted(df_lm["mu"].unique(), reverse=True)
    safe_grid = np.zeros((len(mus), len(lambdas)))
    cong_grid = np.zeros((len(mus), len(lambdas)))
    for r_i, mu in enumerate(mus):
        for c_i, lam in enumerate(lambdas):
            sub = df_lm[(df_lm["lambda"] == lam) & (df_lm["mu"] == mu)]
            safe_grid[r_i, c_i] = sub["safe_evac_rate_pct"].mean()
            cong_grid[r_i, c_i] = sub["congested_agent_ticks_per_agent"].mean()

    for ax, grid, title, cmap, fmt in [
        (axes[1, 0], safe_grid, r"(c) KV School Safe % ($\lambda \times \mu$)", "YlGn", "{:.1f}"),
        (axes[1, 1], cong_grid, r"(d) KV School CongTicks/Ag ($\lambda \times \mu$)", "YlOrRd", "{:.1f}"),
    ]:
        im = ax.imshow(grid, cmap=cmap, aspect="auto")
        fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
        ax.set_xticks(range(len(lambdas)))
        ax.set_xticklabels([str(int(l)) for l in lambdas])
        ax.set_yticks(range(len(mus)))
        ax.set_yticklabels([str(m) for m in mus])
        ax.set_xlabel(r"Dijkstra Hazard Weight $\lambda$")
        ax.set_ylabel(r"Crowd Weight $\mu$")
        ax.set_title(title)
        for r_i in range(len(mus)):
            for c_i in range(len(lambdas)):
                ax.text(c_i, r_i, fmt.format(grid[r_i, c_i]), ha="center", va="center", color="black", fontsize=8)

    fig.tight_layout()
    fig.savefig(out_dir / "fig5_sensitivity.png")
    plt.close(fig)


def plot_fig6(df_n: pd.DataFrame, out_dir: Path) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(13.5, 4.0))
    ns = sorted(df_n["agents_total"].unique())

    metrics = [
        ("congested_agent_ticks_per_agent", "CongTicks / Agent", "(a) Congestion"),
        ("safe_evac_rate_pct", "Safe Evacuated (%)", "(b) Survival"),
        ("t95_seconds", r"Mean $\mathrm{RMST}_{95}$ (s)", r"(c) $T_{95}$ ($\tau=140$ s)"),
    ]
    for ax, (col_name, ylabel, title) in zip(axes, metrics):
        for sc in SCENARIO_ORDER:
            c = SCENARIO_COLORS[sc]
            for mode, ls, lbl_p in [("dynamic", "-", "Dyn"), ("static", "--", "Stat")]:
                vals = [
                    df_n[(df_n["scenario_id"] == sc) & (df_n["mode"] == mode) & (df_n["agents_total"] == n)][col_name].mean()
                    for n in ns
                ]
                ax.plot(ns, vals, linestyle=ls, marker="o", markersize=4, color=c, label=f"{lbl_p}: {SCENARIO_SHORT[sc]}")
        ax.set_xlabel("Occupant Count $N$")
        ax.set_ylabel(ylabel)
        ax.set_title(title)
        ax.grid(alpha=0.3)
    axes[0].legend(fontsize=7, loc="upper left")

    fig.tight_layout()
    fig.savefig(out_dir / "fig6_scalability.png")
    plt.close(fig)


def plot_fig7(
    df_fair: pd.DataFrame,
    df_unseen: pd.DataFrame,
    df_fd: pd.DataFrame,
    df_jps: pd.DataFrame,
    df_bas: pd.DataFrame,
    out_dir: Path,
) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(12.5, 8.0))
    policies = [
        "legacy_static",
        "static_closure_aware",
        "replan_on_closure",
        "periodic_zero_weight",
        "dynamic",
    ]
    pol_labels = ["Legacy Stat", "Clos-Aware Stat", "Replan-Clos", "Per. (λ=μ=0)", "Dynamic"]
    pol_colors = ["#9aa0a6", "#5f6368", "#1f77b4", "#ff7f0e", "#0b8043"]

    # (a) Original 3 scenarios: fair baselines Safe %
    ax = axes[0, 0]
    x = np.arange(len(SCENARIO_ORDER))
    w = 0.15
    for i, (pol, lbl, col) in enumerate(zip(policies, pol_labels, pol_colors)):
        vals = [
            df_fair[(df_fair["scenario_id"] == sc) & (df_fair["policy"] == pol)]["safe_evac_rate_pct"].mean()
            for sc in SCENARIO_ORDER
        ]
        ax.bar(x + (i - 2) * w, vals, width=w, color=col, label=lbl)
    ax.set_xticks(x)
    ax.set_xticklabels([SCENARIO_SHORT[s] for s in SCENARIO_ORDER])
    ax.set_ylim(80, 102)
    ax.set_ylabel("Mean Safe Evacuated (%)")
    ax.set_title("(a) Fair Baselines on Original 3 Scenarios")
    ax.grid(axis="y", alpha=0.3)
    ax.legend(fontsize=7, loc="lower right")

    # (b) Unseen confirmatory test scenarios: Safe %
    unseen_order = ["phc_clinic_fire_test", "hostel_corridor_fire_test", "coastal_bazaar_flood_test"]
    unseen_short = {
        "phc_clinic_fire_test": "PHC Clinic\n(Closure+Fire)",
        "hostel_corridor_fire_test": "Hostel\n(Closure+Fire)",
        "coastal_bazaar_flood_test": "Coastal Bazaar\n(Flood)",
    }
    ax = axes[0, 1]
    xu = np.arange(len(unseen_order))
    for i, (pol, lbl, col) in enumerate(zip(policies, pol_labels, pol_colors)):
        vals = [
            df_unseen[(df_unseen["scenario_id"] == sc) & (df_unseen["policy"] == pol)]["safe_evac_rate_pct"].mean()
            for sc in unseen_order
        ]
        ax.bar(xu + (i - 2) * w, vals, width=w, color=col, label=lbl)
    ax.set_xticks(xu)
    ax.set_xticklabels([unseen_short[s] for s in unseen_order])
    ax.set_ylim(60, 103)
    ax.set_ylabel("Mean Safe Evacuated (%)")
    ax.set_title("(b) Confirmatory Pre-Registered Unseen Layouts (S2)")
    ax.grid(axis="y", alpha=0.3)

    # (c) Flow-Density vs Weidmann & Seyfried
    ax = axes[1, 0]
    cor = df_fd[df_fd["experiment_type"] == "corridor_fd"].sort_values("measured_density_agents_m2")
    ax.plot(
        cor["measured_density_agents_m2"],
        cor["measured_specific_flow_p_per_s_m"],
        "o-",
        color="#d62728",
        label="BASICs Corridor Js (unthrottled)",
    )
    ax.plot(
        cor["measured_density_agents_m2"],
        cor["weidmann_specific_flow_p_per_s_m"],
        "s--",
        color="#1f77b4",
        label="Weidmann (1993) Reference Js",
    )
    ax.set_xlabel(r"Measured Density $\rho$ (agents/m$^2$)")
    ax.set_ylabel("Specific Flow $J_s$ (p/s/m)")
    ax.set_title("(c) Fundamental Flow-Density vs. Weidmann (1993)")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)

    # (d) Head-to-head Zero-Hazard Crowd Hall: BASICs vs JuPedSim 1.4.3
    ax = axes[1, 1]
    paired = pd.merge(df_bas, df_jps, on="seed", suffixes=("_bas", "_jps")).sort_values("trial_bas")
    trials = np.arange(1, len(paired) + 1)
    ax.plot(trials, paired["t95_seconds_bas"], "o-", color="#0b8043", label="BASICs v1.3.0 (mean 40.9 s)")
    ax.plot(trials, paired["t95_seconds_jps"], "s-", color="#6a1b9a", label="JuPedSim 1.4.3 CFS (mean 126.2 s)")
    ax.axhline(140.0, linestyle=":", color="#555555", label="Horizon cap (140 s)")
    ax.set_xlabel("Matched Seed Index")
    ax.set_ylabel(r"$T_{95}$ Clearance Time (s)")
    ax.set_title(r"(d) Crowd Hall Zero-Hazard: BASICs vs. JuPedSim")
    ax.set_ylim(0, 150)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8, loc="center right")

    fig.tight_layout()
    fig.savefig(out_dir / "fig7_v13_fair_validation.png")
    plt.close(fig)


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    out_dir = root / "analysis" / "figures"
    out_dir.mkdir(parents=True, exist_ok=True)

    df_bench = pd.read_csv(root / "app" / "benchmark_results.csv")
    plot_fig3(df_bench, out_dir)

    abl_path = root / "data" / "ablation_5mode.csv"
    if abl_path.exists():
        plot_fig4(pd.read_csv(abl_path), out_dir)

    k_path = root / "data" / "sweep_reroute_k.csv"
    lm_path = root / "data" / "sweep_lambda_mu.csv"
    if k_path.exists() and lm_path.exists():
        plot_fig5(pd.read_csv(k_path), pd.read_csv(lm_path), out_dir)

    n_path = root / "data" / "sweep_crowd_N.csv"
    if n_path.exists():
        plot_fig6(pd.read_csv(n_path), out_dir)

    fair_p = root / "data" / "v13_fair_baselines.csv"
    unseen_p = root / "data" / "v13_unseen_layouts.csv"
    fd_p = root / "data" / "v13_flow_density.csv"
    jps_p = root / "data" / "v13_jupedsim_comparison.csv"
    bas_p = root / "data" / "v13_basics_zero_hazard.csv"
    if all(p.exists() for p in (fair_p, unseen_p, fd_p, jps_p, bas_p)):
        plot_fig7(
            pd.read_csv(fair_p),
            pd.read_csv(unseen_p),
            pd.read_csv(fd_p),
            pd.read_csv(jps_p),
            pd.read_csv(bas_p),
            out_dir,
        )

    print(f"Generated figures in {out_dir}")


if __name__ == "__main__":
    main()
