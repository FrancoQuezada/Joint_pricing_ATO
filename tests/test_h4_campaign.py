"""Campaign design, certificates, budget persistence and small worker integration."""

import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "campaign"))
from budget import Budget, BudgetExpired
from common import read_checked, read_json
from consolidate_results import MAIN_METHODS, compare, difference, interval
from generate_instances import CONFIG, design, generate, online_branching, parameters, moments
from run_instance import compatible_cache, path_for, record


class CampaignTests(unittest.TestCase):
    def test_matrix_and_branching(self):
        rows = list(design())
        self.assertEqual(len(rows), 20)
        self.assertEqual(sum("B2" in row[-1] for row in rows), 4)
        self.assertEqual(sum("B3" in row[-1] for row in rows), 2)
        settings = read_json(CONFIG)
        self.assertEqual(settings["budget_seconds"], 900)
        self.assertEqual(settings["replicas"] * len(rows), 200)
        for horizon, branchings in settings["branchings"].items():
            for n, branching in branchings.items():
                self.assertEqual((len(branching), math.prod(branching)), (int(horizon), int(n)))
            for n in settings["online_caps"]:
                branching = online_branching(int(horizon), n)
                self.assertEqual((len(branching), math.prod(branching)), (int(horizon), n))
                self.assertTrue(all(math.prod(branching[t:]) <= n for t in range(int(horizon))))

    def test_moments_and_legacy_size(self):
        for system in ("S1", "S2", "S5"):
            for env, variance in (("U00", .1875), ("U11", .4375)):
                physical, law = parameters(system, 5, env)
                stats = moments(physical, law)
                self.assertTrue(all(r == {"mean": 1.25, "variance": variance} for r in stats["lead_times"]))
                self.assertEqual(len(physical["bom"]), {"S1": 3, "S2": 5, "S5": 10}[system])
                for product, rows in zip(physical["products"], stats["truncated_demand"], strict=True):
                    self.assertEqual(len(rows), 5)
                    for price, row in zip(product["prices"], rows, strict=True):
                        self.assertGreaterEqual(row["mean"], product["a"] - product["b"] * price - 1e-10)
                        self.assertTrue(0 <= row["probability_zero"] <= 1)
                        self.assertGreater(row["variance"], 0)

    def test_budget_remaining_and_recovery(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "clock.json"
            with patch("budget.perf_counter") as clock:
                clock.return_value = 10
                with Budget(path, "signature", seconds=900, shared=120, reserve=90, verification=5) as budget:
                    self.assertEqual(budget.require_time(), 685)
                    clock.return_value = 695
                    with self.assertRaises(BudgetExpired):
                        budget.require_time()
                    budget.projecting = True
                    self.assertEqual(budget.require_time(), 90)
                    clock.return_value = 800
                self.assertEqual(read_json(path)["overrun"], 10)
                with Budget(path, "signature", seconds=900, shared=120, verification=5) as resumed:
                    self.assertEqual(resumed.recovered, 790)
                    with self.assertRaises(BudgetExpired):
                        resumed.require_time()

    def test_same_signature_scalar_cache(self):
        with tempfile.TemporaryDirectory() as work:
            work = Path(work)
            first, second = work / "K2", work / "K5"
            signature = {"endpoints": [4, 6], "tree": "same"}
            payload = {"seconds": 41, "stage": {}, "calls": []}
            record(path_for(first, "scalar-core", "E-LDR-S"), signature, payload)
            cached, source = compatible_cache(second, signature, "E-LDR-S", True)
            self.assertEqual(source, "K2")
            self.assertEqual(cached["payload"]["seconds"], 41)
            self.assertFalse(path_for(second, "scalar-core", "E-LDR-S").exists())
            self.assertEqual(compatible_cache(second, {**signature, "tree": "different"}, "E-LDR-S", True),
                             (None, None))

    def test_bks_gaps_and_unavailable_bounds(self):
        base = {"training_bound": None, "training_bound_source": None, "training_objective": None}
        rows = [{**base, "method": name, "best_discrete_profit": -20} for name in MAIN_METHODS]
        ms = next(row for row in rows if row["method"] == "MS-TREE")
        ms.update(best_discrete_profit=-10, ms_best_bound=-9)
        rows.append({**base, "method": "V-FREE", "best_discrete_profit": None, "explicit_lp_optimum": -8})
        compared = {row["method"]: row for row in compare(rows)}
        self.assertEqual(compared["REL-EVAL"]["gap_bks_pct"], 100)
        self.assertEqual(compared["MS-TREE"]["gap_bks_pct"], 0)
        self.assertEqual(compared["MAX-PRICE"]["ub"], -9)
        self.assertEqual(compared["MAX-PRICE"]["gap_certified_absolute"], 11)
        self.assertEqual(difference(0, -3), (3, None))
        self.assertEqual(difference(None, -3), (None, None))
        self.assertIsNone(compare([{**base, "method": "MAX-PRICE", "best_discrete_profit": 1}])[0]["bks"])
        self.assertIsNone(interval([1])["ci_low"])

    def test_instances_are_signed_reproducible_and_isolated(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            settings = read_json(CONFIG)
            rows = generate(root, settings, smoke=True)
            self.assertEqual(rows, generate(root, settings, smoke=True))
            self.assertEqual(len(rows), 2)
            configs = [read_checked(root / "instances" / r["id"] / "config.json") for r in rows]
            self.assertNotEqual(configs[0]["tree"]["tree_hash"], configs[1]["tree"]["tree_hash"])
            self.assertTrue(all(c["tree"]["leaf_probability_sum"] == 1 for c in configs))
            self.assertTrue(all(len(set(c["seeds_indexed"].values())) == len(c["seeds_indexed"]) for c in configs))

    def test_parallel_resume_and_recovery(self):
        campaign = CONFIG.parent.parent / "campaign"
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            rows = generate(root, read_json(CONFIG), smoke=True)
            args = [sys.executable, str(campaign / "run_campaign.py"), "--root", str(root), "--workers", "2"]

            def launch(*options):
                return subprocess.run([*args, *options], text=True, capture_output=True, timeout=60)

            directories = [root / "instances" / r["id"] for r in rows]
            self.assertEqual(launch("--phase", "is", "--method", "REL-EVAL", "--dry-run").returncode, 0)
            self.assertTrue(all(not (path / "state").exists() for path in directories))
            failure = launch("--phase", "validation", "--method", "E-LDR-V", "--replica", "1")
            self.assertEqual(failure.returncode, 1, failure.stderr)
            missing = read_json(directories[0] / "state/validation-E-LDR-V.json")
            self.assertEqual(missing["status"], "failed")
            trained = launch("--phase", "is", "--method", "E-LDR-V")
            self.assertEqual(trained.returncode, 0, trained.stdout + trained.stderr)
            statuses = [read_json(d / "state/is-E-LDR-V.json") for d in directories]
            self.assertNotEqual(statuses[0]["pid"], statuses[1]["pid"])
            self.assertLess(max(st["started"] for st in statuses), min(st["finished"] for st in statuses))
            files = [d / "is/E-LDR-V.json.gz" for d in directories]
            original = [p.stat().st_mtime_ns for p in files]
            for file in files:
                result = read_json(file)["payload"]
                self.assertLess(result["calls"][0]["options"]["time_limit"], 20 - 3)
                self.assertEqual(result["time"]["full"], result["time"]["incremental"])
                self.assertTrue(result["projections"])
            recovered = launch("--phase", "validation", "--method", "E-LDR-V", "--retry-failed")
            self.assertEqual(recovered.returncode, 0, recovered.stdout + recovered.stderr)
            self.assertIn("1 instances", recovered.stdout)
            self.assertFalse((directories[1] / "state/validation-E-LDR-V.json").exists())
            resumed = launch("--phase", "is", "--method", "E-LDR-V")
            self.assertEqual(resumed.returncode, 0, resumed.stdout + resumed.stderr)
            self.assertEqual([p.stat().st_mtime_ns for p in files], original)


if __name__ == "__main__":
    unittest.main()
