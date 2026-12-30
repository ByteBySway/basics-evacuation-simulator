#!/usr/bin/env python3
"""
Independent unit & regression tests for BASICs statistical analysis,
dataset validation, synthetic verification checks, and SHA-256 manifest integrity.
Run with: python -m unittest discover -s analysis -p "test_*.py" -v
"""

from __future__ import annotations

import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ANALYSIS_DIR = Path(__file__).resolve().parent
REPO_ROOT = ANALYSIS_DIR.parent
if str(ANALYSIS_DIR) not in sys.path:
    sys.path.insert(0, str(ANALYSIS_DIR))

import compare_r_crosscheck as crc  # noqa: E402
import survival_analysis as sa  # noqa: E402
import validate_datasets as vd  # noqa: E402
import verify_checksums as vc  # noqa: E402


class TestStatisticalMethods(unittest.TestCase):
    def test_rmst_censoring(self) -> None:
        times = np.array([100.0, 200.0, 350.0, 280.0])
        mean, sd = sa.rmst(times, tau=280.0)
        self.assertAlmostEqual(mean, 215.0, places=6)
        self.assertAlmostEqual(sd, float(np.std([100.0, 200.0, 280.0, 280.0], ddof=1)), places=6)

    def test_kaplan_meier_cloglog_greenwood_analytical(self) -> None:
        # < 50% reached -> median is None (NR)
        t1 = np.array([50.0, 60.0, 280.0, 280.0, 280.0])
        e1 = np.array([True, True, False, False, False])
        km1 = sa.kaplan_meier_median_greenwood(t1, e1)
        self.assertIsNone(km1["median"])
        self.assertIsNone(km1["ci_low"])
        self.assertIsNone(km1["ci_high"])
        self.assertEqual(km1["ci_method"], "cloglog-greenwood")
        self.assertAlmostEqual(km1["reached_pct"], 40.0)

        # Heavily censored just past median -> median defined, upper CI NR (None)
        t_heavy = np.array([10.0, 20.0, 30.0, 40.0, 50.0, 280.0, 280.0, 280.0, 280.0])
        e_heavy = np.array([True, True, True, True, True, False, False, False, False])
        km_h = sa.kaplan_meier_median_greenwood(t_heavy, e_heavy)
        self.assertEqual(km_h["median"], 50.0)
        self.assertIsNotNone(km_h["ci_low"])
        self.assertIsNone(km_h["ci_high"])

        # Event-time ties & analytical cloglog check on small all-events dataset:
        # times = [10, 10, 20, 30, 40, 50], all events (matches R survival::survfit conf.type='log-log')
        # At t=10: n=6, d=2 -> S=4/6=0.6667, gw=2/(6*4)=1/12, L=0.1946 <= 0.5, U=0.9044
        # At t=20: n=4, d=1 -> S=3/6=0.5000, gw=1/6,         L=0.1109,        U=0.8037
        # At t=30: n=3, d=1 -> S=2/6=0.3333, gw=1/3,         L=0.0461,        U=0.6756
        # At t=40: n=2, d=1 -> S=1/6=0.1667, gw=5/6,         L=0.0077,        U=0.5168 (> 0.5)
        # At t=50: n=1, d=1 -> S=0.0000, prior gw=5/6 > 0 -> cloglog band is undefined (NA / None)
        t_tie = np.array([10.0, 10.0, 20.0, 30.0, 40.0, 50.0])
        e_tie = np.array([True, True, True, True, True, True])
        km_tie = sa.kaplan_meier_median_greenwood(t_tie, e_tie)
        self.assertEqual(km_tie["median"], 20.0)
        z = float(sa.stats.norm.ppf(0.975))
        s10, gw10 = 4.0 / 6.0, 1.0 / 12.0
        lo10 = math.exp(-math.exp(math.log(-math.log(s10)) + z * math.sqrt(gw10) / abs(math.log(s10))))
        s40, gw40 = 1.0 / 6.0, 5.0 / 6.0
        hi40 = math.exp(-math.exp(math.log(-math.log(s40)) - z * math.sqrt(gw40) / abs(math.log(s40))))
        self.assertLessEqual(lo10, 0.5)
        self.assertGreater(hi40, 0.5)
        self.assertEqual(km_tie["ci_low"], 10.0)
        self.assertIsNone(km_tie["ci_high"])

        # Zero survival with zero Greenwood variance (all events tied at one time)
        km_single_tie = sa.kaplan_meier_median_greenwood(
            np.array([10.0, 10.0, 10.0]), np.array([True, True, True])
        )
        self.assertEqual(km_single_tie["median"], 10.0)
        self.assertIsNone(km_single_tie["ci_low"])
        self.assertIsNone(km_single_tie["ci_high"])

        # All-events larger sample where U(t) crosses 0.5 strictly before S(t)=0
        t_12 = np.arange(10.0, 130.0, 10.0)
        e_12 = np.ones(12, dtype=bool)
        km_12 = sa.kaplan_meier_median_greenwood(t_12, e_12)
        self.assertEqual(km_12["median"], 60.0)
        self.assertEqual(km_12["ci_low"], 20.0)
        self.assertEqual(km_12["ci_high"], 100.0)

        # Tied events and censoring at the same timestamp (censoring after events in risk set):
        # t=[10,10,20,20,30,40], e=[T,F,T,F,T,T]
        # t=10: n=6, d=1 -> S=5/6 (0.8333)
        # t=20: n=4, d=1 -> S=5/6 * 3/4 = 5/8 (0.6250)
        # t=30: n=2, d=1 -> S=5/8 * 1/2 = 5/16 (0.3125 <= 0.5 -> median=30)
        # t=40: n=1, d=1 -> S=0 (band undefined -> None)
        km_tc = sa.kaplan_meier_median_greenwood(
            np.array([10.0, 10.0, 20.0, 20.0, 30.0, 40.0]),
            np.array([True, False, True, False, True, True]),
        )
        self.assertEqual(km_tc["median"], 30.0)
        self.assertEqual(km_tc["ci_low"], 10.0)
        self.assertIsNone(km_tc["ci_high"])

        # All-censored input
        km_cens = sa.kaplan_meier_median_greenwood(
            np.array([10.0, 20.0, 30.0]), np.array([False, False, False])
        )
        self.assertIsNone(km_cens["median"])
        self.assertIsNone(km_cens["ci_low"])
        self.assertIsNone(km_cens["ci_high"])
        self.assertEqual(km_cens["reached_pct"], 0.0)

        # Empty input safety
        km_empty = sa.kaplan_meier_median_greenwood(np.array([]), np.array([], dtype=bool))
        self.assertIsNone(km_empty["median"])
        self.assertEqual(km_empty["reached_pct"], 0.0)

    def test_paired_bootstrap_ci_constant_and_determinism(self) -> None:
        diffs = np.array([1.0, 5.0, 9.0, 12.5, 20.0, 3.0, 7.0])
        r1 = sa.paired_bootstrap_ci(diffs, B=1000, seed=42)
        r2 = sa.paired_bootstrap_ci(diffs, B=1000, seed=42)
        self.assertEqual(r1, r2)

        const = np.full(50, 12.5)
        m, lo, hi = sa.paired_bootstrap_ci(const, B=500, seed=42)
        self.assertAlmostEqual(m, 12.5)
        self.assertAlmostEqual(lo, 12.5)
        self.assertAlmostEqual(hi, 12.5)

    def test_exact_mcnemar(self) -> None:
        stat = np.array([False] * 10 + [True] * 5)
        dyn = np.array([True] * 10 + [True] * 5)
        res = sa.exact_mcnemar(stat, dyn)
        self.assertEqual(res["stat_only"], 0)
        self.assertEqual(res["dyn_only"], 10)
        self.assertAlmostEqual(res["p"], 2.0 * (0.5**10), places=9)

        res_tie = sa.exact_mcnemar(np.array([True, False]), np.array([True, False]))
        self.assertEqual(res_tie["p"], 1.0)

    def test_exact_sign_test_with_ties(self) -> None:
        stat_t = np.array([100.0, 100.0, 280.0, 280.0, 90.0])
        dyn_t = np.array([80.0, 80.0, 280.0, 120.0, 95.0])
        res = sa.exact_sign_test(stat_t, dyn_t)
        self.assertEqual(res["wins"], 3)
        self.assertEqual(res["ties"], 1)
        self.assertEqual(res["losses"], 1)
        self.assertEqual(res["double_censored_ties"], 1)
        self.assertAlmostEqual(res["p"], 0.625, places=6)
        self.assertIn("restricted/capped", res["endpoint_scope"])

    def test_wilcoxon_zero_diff(self) -> None:
        xs = np.array([4.0, 4.0, 4.0, 4.0])
        ys = np.array([4.0, 4.0, 4.0, 4.0])
        stat, p = sa.wilcoxon_paired(xs, ys)
        self.assertEqual(stat, 0.0)
        self.assertEqual(p, 1.0)

    def test_paired_event_order_chi2(self) -> None:
        stat_t = np.array([100.0] * 70 + [280.0] * 12 + [70.0] * 18)
        dyn_t = np.array([80.0] * 70 + [280.0] * 12 + [90.0] * 18)
        res = sa.paired_event_order_chi2(stat_t, dyn_t)
        self.assertEqual(res["dyn_first"], 70)
        self.assertEqual(res["stat_first"], 18)
        self.assertEqual(res["ties"], 12)
        self.assertEqual(res["df"], 1)
        self.assertTrue(res["continuity_corrected"])
        expected_chi2 = ((abs(70 - 44.0) - 0.5) ** 2) / (0.25 * 88.0)
        self.assertAlmostEqual(res["chi2"], expected_chi2, places=6)

        res_tie = sa.paired_event_order_chi2(np.array([10.0, 10.0]), np.array([10.0, 10.0]))
        self.assertIsNone(res_tie["chi2"])
        self.assertIsNone(res_tie["p"])
        self.assertEqual(res_tie["ties"], 2)
        self.assertIn("Undefined", res_tie["note"])

    def test_holm_bonferroni(self) -> None:
        adj = sa.holm_bonferroni([0.01, 0.04, 0.03])
        self.assertAlmostEqual(adj[0], 0.03)
        self.assertAlmostEqual(adj[2], 0.06)
        self.assertAlmostEqual(adj[1], 0.06)

    def test_tost_zero_variance(self) -> None:
        xs = np.array([99.0] * 10)
        ys = np.array([99.0] * 10)
        res = sa.tost_equivalence(xs, ys, margin=0.5)
        self.assertEqual(res["mean_diff"], 0.0)
        self.assertEqual(res["p_tost"], 0.0)

        # Outside margin -> p_tost == 1.0
        res_out = sa.tost_equivalence(np.array([100.0] * 10), np.array([98.0] * 10), margin=0.5)
        self.assertEqual(res_out["p_tost"], 1.0)

    def test_rank_biserial_paired(self) -> None:
        r_pos, lo_pos, hi_pos = sa.rank_biserial_paired(np.array([10, 20, 30, 40]), np.array([1, 2, 3, 4]), B=500, seed=42)
        self.assertAlmostEqual(r_pos, 1.0)
        self.assertAlmostEqual(lo_pos, 1.0)
        self.assertAlmostEqual(hi_pos, 1.0)

        r_neg, _, _ = sa.rank_biserial_paired(np.array([1, 2, 3, 4]), np.array([10, 20, 30, 40]), B=500, seed=42)
        self.assertAlmostEqual(r_neg, -1.0)

        r_zero, lo_z, hi_z = sa.rank_biserial_paired(np.array([5, 5, 5]), np.array([5, 5, 5]), B=200, seed=42)
        self.assertAlmostEqual(r_zero, 0.0)
        self.assertAlmostEqual(lo_z, 0.0)
        self.assertAlmostEqual(hi_z, 0.0)

    def test_r_crosscheck_tolerance_assertion(self) -> None:
        crc.assert_numerical_tolerance(5.6e-16, 5.6e-16, 6.2e-16, tol=crc.TOL)
        with self.assertRaises(AssertionError):
            crc.assert_numerical_tolerance(2e-12, 0.0, 0.0, tol=crc.TOL)
        with self.assertRaises(AssertionError):
            crc.assert_numerical_tolerance(0.0, 2e-12, 0.0, tol=crc.TOL)
        with self.assertRaises(AssertionError):
            crc.assert_numerical_tolerance(0.0, 0.0, float("nan"), tol=crc.TOL)
        with self.assertRaises(AssertionError):
            crc.assert_numerical_tolerance(0.0, 0.0, float("inf"), tol=crc.TOL)

    def test_r_crosscheck_baseline_comparison(self) -> None:
        import copy

        baseline = json.loads(
            (REPO_ROOT / "supplementary" / "r_survival_crosscheck.json").read_text(encoding="utf-8")
        )
        # Identical report (even with patch-level python_version difference) passes
        same = copy.deepcopy(baseline)
        same["python_version"] = "3.13.99"
        crc.compare_against_baseline(same, baseline)

        # Drifted summary value fails
        bad_summary = copy.deepcopy(baseline)
        bad_summary["cases"][0]["python"]["median"] = 999.0
        with self.assertRaises(AssertionError):
            crc.compare_against_baseline(bad_summary, baseline)

        # Drifted global pointwise max diff fails
        bad_diff = copy.deepcopy(baseline)
        bad_diff["global_pointwise_agreement"]["max_abs_diff_upper"] = 1e-13
        with self.assertRaises(AssertionError):
            crc.compare_against_baseline(bad_diff, baseline)

        # Changed R version fails
        bad_ver = copy.deepcopy(baseline)
        bad_ver["survival_package_version"] = "3.6-0"
        with self.assertRaises(AssertionError):
            crc.compare_against_baseline(bad_ver, baseline)


class TestDatasetValidatorRegressions(unittest.TestCase):
    def test_seed_sets_reject_overlap_and_duplicates(self) -> None:
        s1 = vd.generate_seed_set(202627, 100)
        s2 = vd.generate_seed_set(900001, 100)
        vd.validate_seed_sets(s1, s2, expected_count=100)

        s2_overlap = list(s2)
        s2_overlap[0] = s1[0]
        with self.assertRaises(AssertionError):
            vd.validate_seed_sets(s1, s2_overlap, expected_count=100)

        s1_dup = list(s1)
        s1_dup[1] = s1_dup[0]
        with self.assertRaises(AssertionError):
            vd.validate_seed_sets(s1_dup, s2, expected_count=100)

    def test_simulation_validator_catches_bad_rows(self) -> None:
        df = pd.read_csv(REPO_ROOT / "data" / "ablation_5mode.csv").head(5).copy()

        # Conservation violation
        bad_cons = df.copy()
        bad_cons.loc[0, "evacuated_count"] = 200
        bad_cons.loc[0, "trapped_count"] = 1
        with self.assertRaises(AssertionError):
            vd.validate_simulation_dataframe("data/ablation_5mode.csv", bad_cons)

        # Tick-second mismatch
        bad_ts = df.copy()
        bad_ts.loc[0, "t95_seconds"] = bad_ts.loc[0, "t95_seconds"] + 1.0
        with self.assertRaises(AssertionError):
            vd.validate_simulation_dataframe("data/ablation_5mode.csv", bad_ts)

        # Invalid exit_group_counts JSON
        bad_eg = df.copy()
        bad_eg.loc[0, "exit_group_counts"] = "{not json"
        with self.assertRaises(AssertionError):
            vd.validate_simulation_dataframe("data/ablation_5mode.csv", bad_eg)

        # exit_group_counts sum mismatch
        bad_sum = df.copy()
        d = json.loads(bad_sum.loc[0, "exit_group_counts"])
        first_k = next(iter(d))
        d[first_k] += 1
        bad_sum.loc[0, "exit_group_counts"] = json.dumps(d)
        with self.assertRaises(AssertionError):
            vd.validate_simulation_dataframe("data/ablation_5mode.csv", bad_sum)

    def test_synthetic_validators_catch_bad_values(self) -> None:
        cv = pd.read_csv(REPO_ROOT / "data" / "val_cv_synthetic.csv")
        vd.validate_synthetic_cv(REPO_ROOT, cv)
        bad_cv = cv.copy()
        bad_cv.loc[0, "f1"] = 0.1
        with self.assertRaises(AssertionError):
            vd.validate_synthetic_cv(REPO_ROOT, bad_cv)

        cv_open = pd.read_csv(REPO_ROOT / "data" / "val_cv_open_doorway_synthetic.csv")
        cvo_audit = vd.validate_synthetic_cv_open_doorway(REPO_ROOT, cv_open)
        self.assertGreater(cvo_audit["bfs_reachable_pct_min"], 0.0)
        bad_cvo = cv_open.copy()
        bad_cvo.loc[0, "bfs_reachable_pct"] = 0.0
        with self.assertRaises(AssertionError):
            vd.validate_synthetic_cv_open_doorway(REPO_ROOT, bad_cvo)

        fl = pd.read_csv(REPO_ROOT / "data" / "val_flood_ca_200ticks.csv")
        vd.validate_synthetic_flood(REPO_ROOT, fl)
        bad_fl = fl.copy()
        bad_fl.loc[0, "wall_seepage_m"] = 0.001
        with self.assertRaises(AssertionError):
            vd.validate_synthetic_flood(REPO_ROOT, bad_fl)
        bad_err = fl.copy()
        bad_err.loc[0, "rel_mass_error_pct"] = 0.5
        with self.assertRaises(AssertionError):
            vd.validate_synthetic_flood(REPO_ROOT, bad_err)


class TestChecksumManifestRegressions(unittest.TestCase):
    def test_verify_manifest_integrity_cases(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            (troot / "a.csv").write_text("x\n1\n", encoding="utf-8")
            (troot / "b.csv").write_text("y\n2\n", encoding="utf-8")
            ha = vc.sha256_file(troot / "a.csv")
            hb = vc.sha256_file(troot / "b.csv")
            manifest = troot / "CHECKSUMS.sha256"
            expected = ["a.csv", "b.csv"]

            # Valid
            manifest.write_text(f"{ha}  a.csv\n{hb}  b.csv\n", encoding="utf-8")
            self.assertEqual(vc.verify_manifest(troot, manifest, expected), 2)

            # Duplicate entry
            manifest.write_text(f"{ha}  a.csv\n{ha}  a.csv\n{hb}  b.csv\n", encoding="utf-8")
            with self.assertRaises(AssertionError):
                vc.verify_manifest(troot, manifest, expected)

            # Missing expected artifact
            manifest.write_text(f"{ha}  a.csv\n", encoding="utf-8")
            with self.assertRaises(AssertionError):
                vc.verify_manifest(troot, manifest, expected)

            # Unexpected path
            (troot / "c.csv").write_text("z\n3\n", encoding="utf-8")
            hc = vc.sha256_file(troot / "c.csv")
            manifest.write_text(f"{ha}  a.csv\n{hb}  b.csv\n{hc}  c.csv\n", encoding="utf-8")
            with self.assertRaises(AssertionError):
                vc.verify_manifest(troot, manifest, expected)

            # Altered file content
            manifest.write_text(f"{ha}  a.csv\n{hb}  b.csv\n", encoding="utf-8")
            (troot / "a.csv").write_text("x\n999\n", encoding="utf-8")
            with self.assertRaises(AssertionError):
                vc.verify_manifest(troot, manifest, expected)

            # Malformed line
            manifest.write_text(f"{ha} a.csv\n{hb}  b.csv\n", encoding="utf-8")
            with self.assertRaises(AssertionError):
                vc.verify_manifest(troot, manifest, expected)


class TestRepositoryArtifacts(unittest.TestCase):
    def test_seed_sets_disjoint(self) -> None:
        s1 = vd.generate_seed_set(202627, 100)
        s2 = vd.generate_seed_set(900001, 100)
        self.assertEqual(len(set(s1)), 100)
        self.assertEqual(len(set(s2)), 100)
        self.assertTrue(set(s1).isdisjoint(set(s2)))

    def test_strict_json_outputs(self) -> None:
        for fname in ("survival_stats.json", "dataset_audit.json"):
            p = ANALYSIS_DIR / fname
            self.assertTrue(p.exists(), f"Missing {p}")
            raw = p.read_text(encoding="utf-8")

            def reject_non_standard(token: str) -> None:
                raise ValueError(f"Non-standard JSON token found: {token}")

            parsed = json.loads(raw, parse_constant=reject_non_standard)
            self.assertIsInstance(parsed, dict)

    def test_dataset_validation_and_accounting(self) -> None:
        audit = vd.validate_all(REPO_ROOT)
        self.assertEqual(audit["total_executed_rows"], 4200)
        self.assertEqual(audit["unique_configurations"], 3425)
        self.assertEqual(audit["repeated_executions"], 775)
        self.assertTrue(audit["seed_sets"]["disjoint"])
        self.assertTrue(audit["cross_dataset_consistency"]["exact_integer_and_tick_match"])
        self.assertEqual(audit["synthetic_verification"]["cv_synthetic"]["rows"], 8)
        self.assertEqual(audit["synthetic_verification"]["cv_open_doorway_synthetic"]["rows"], 4)
        self.assertGreater(
            audit["synthetic_verification"]["cv_open_doorway_synthetic"]["bfs_reachable_pct_min"],
            0.0,
        )
        self.assertEqual(audit["synthetic_verification"]["flood_ca_200ticks"]["rows"], 22)
        v13 = audit.get("v13_extensions", {})
        self.assertEqual(v13["v13_fair_baselines"]["rows"], 1500)
        self.assertEqual(v13["v13_unseen_layouts"]["rows"], 1500)
        self.assertEqual(v13["v13_density_ab"]["rows"], 1200)
        self.assertEqual(v13["v13_verification_standards"]["rows"], 9)
        self.assertEqual(v13["v13_flow_density"]["rows"], 13)
        self.assertEqual(v13["v13_jupedsim_comparison"]["rows"], 10)

    def test_tables_match_survival_stats_json(self) -> None:
        stats_json = json.loads((ANALYSIS_DIR / "survival_stats.json").read_text(encoding="utf-8"))
        t4 = pd.read_csv(ANALYSIS_DIR / "table_iv.csv")
        t5 = pd.read_csv(ANALYSIS_DIR / "table_v.csv")
        self.assertEqual(len(t4), 6)
        self.assertEqual(len(t5), 15)

        for _, row in t4.iterrows():
            sc = row["scenario_id"]
            mode = row["mode"]
            rec = stats_json["table_iv"][sc][mode]
            self.assertAlmostEqual(float(row["rmst95_ticks"]), round(rec["rmst95_ticks"], 1), places=1)
            self.assertAlmostEqual(float(row["r95_pct"]), round(rec["r95_pct"], 1), places=1)
            self.assertEqual(row["censored_95"], f"{rec['censored_95']}/100")
            self.assertIn("unresolved_mean", rec)
            self.assertIn("rank_biserial_safe", stats_json["table_iv"][sc]["tests"])

        self.assertIn("v13_unseen_layouts", stats_json)
        for sc in sa.UNSEEN_SCENARIO_ORDER:
            self.assertEqual(
                stats_json["v13_unseen_layouts"][sc]["analysis_tier"],
                "post_fix_rerun_unseen_3_after_cardinal_step_fix",
            )

        for _, row in t5.iterrows():
            sc = row["scenario_id"]
            mode = row["mode"]
            rec = stats_json["table_v"][sc][mode]
            self.assertAlmostEqual(float(row["safe_pct"]), round(rec["safe_mean"], 2), places=2)
            self.assertAlmostEqual(float(row["trap"]), round(rec["trap_mean"], 2), places=2)

    def test_repo_checksum_manifest_passes(self) -> None:
        count = vc.verify_manifest(REPO_ROOT)
        self.assertEqual(count, len(vc.TRACKED_ARTIFACTS))


if __name__ == "__main__":
    unittest.main()
