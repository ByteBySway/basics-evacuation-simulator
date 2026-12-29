#!/usr/bin/env python3
"""
Independent unit & regression tests for BASICs statistical analysis and dataset validation.
Run with: python -m unittest discover -s analysis -p "test_*.py" -v
"""

import json
import math
import sys
import unittest
from pathlib import Path

import numpy as np

ANALYSIS_DIR = Path(__file__).resolve().parent
REPO_ROOT = ANALYSIS_DIR.parent
if str(ANALYSIS_DIR) not in sys.path:
    sys.path.insert(0, str(ANALYSIS_DIR))

import survival_analysis as sa  # noqa: E402
import validate_datasets as vd  # noqa: E402


class TestStatisticalMethods(unittest.TestCase):
    def test_rmst_censoring(self) -> None:
        times = np.array([100.0, 200.0, 350.0, 280.0])
        mean, sd = sa.rmst(times, tau=280.0)
        # Capped: [100, 200, 280, 280] -> mean = 215.0
        self.assertAlmostEqual(mean, 215.0, places=6)
        self.assertAlmostEqual(sd, float(np.std([100.0, 200.0, 280.0, 280.0], ddof=1)), places=6)

    def test_kaplan_meier_not_reached_and_reached(self) -> None:
        # < 50% reached -> median is None (NR)
        t1 = np.array([50.0, 60.0, 280.0, 280.0, 280.0])
        e1 = np.array([True, True, False, False, False])
        km1 = sa.kaplan_meier_median_greenwood(t1, e1)
        self.assertIsNone(km1["median"])
        self.assertAlmostEqual(km1["reached_pct"], 40.0)

        # >= 50% reached -> exact median & Greenwood CI
        t2 = np.array([10.0, 20.0, 30.0, 40.0, 280.0])
        e2 = np.array([True, True, True, True, False])
        km2 = sa.kaplan_meier_median_greenwood(t2, e2)
        self.assertEqual(km2["median"], 30.0)
        self.assertLessEqual(km2["ci_low"], km2["median"])
        self.assertGreaterEqual(km2["ci_high"], km2["median"])

    def test_paired_bootstrap_ci_constant_and_determinism(self) -> None:
        diffs = np.full(50, 12.5)
        m, lo, hi = sa.paired_bootstrap_ci(diffs, B=500, seed=42)
        self.assertAlmostEqual(m, 12.5)
        self.assertAlmostEqual(lo, 12.5)
        self.assertAlmostEqual(hi, 12.5)

    def test_exact_mcnemar(self) -> None:
        # 0 vs 10 discordant pairs -> 2 * (0.5^10) = 0.001953125
        stat = np.array([False] * 10 + [True] * 5)
        dyn = np.array([True] * 10 + [True] * 5)
        res = sa.exact_mcnemar(stat, dyn)
        self.assertEqual(res["stat_only"], 0)
        self.assertEqual(res["dyn_only"], 10)
        self.assertAlmostEqual(res["p"], 2.0 * (0.5**10), places=9)

        # Zero discordant pairs -> p = 1.0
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
        # 2 * sum_{i=0..1} C(4,i)*0.5^4 = 2 * (1+4)/16 = 0.625
        self.assertAlmostEqual(res["p"], 0.625, places=6)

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
        expected_chi2 = ((abs(70 - 44.0) - 0.5) ** 2) / (0.25 * 88.0)
        self.assertAlmostEqual(res["chi2"], expected_chi2, places=6)

        # All tied -> None
        res_tie = sa.paired_event_order_chi2(np.array([10.0, 10.0]), np.array([10.0, 10.0]))
        self.assertIsNone(res_tie["chi2"])
        self.assertIsNone(res_tie["p"])

    def test_holm_bonferroni(self) -> None:
        adj = sa.holm_bonferroni([0.01, 0.04, 0.03])
        # Sorted: 0.01*3=0.03, 0.03*2=0.06, 0.04*1=0.04 -> monotonicity gives [0.03, 0.06, 0.06]
        self.assertAlmostEqual(adj[0], 0.03)
        self.assertAlmostEqual(adj[2], 0.06)
        self.assertAlmostEqual(adj[1], 0.06)

    def test_tost_zero_variance(self) -> None:
        xs = np.array([99.0] * 10)
        ys = np.array([99.0] * 10)
        res = sa.tost_equivalence(xs, ys, margin=0.5)
        self.assertEqual(res["mean_diff"], 0.0)
        self.assertEqual(res["p_tost"], 0.0)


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


if __name__ == "__main__":
    unittest.main()
