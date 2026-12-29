"""Campaign design, signed resume and trajectory-level validation."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PRODUCTION = Path(__file__).resolve().parents[1] / "rh_h42" / "production"
sys.path.insert(0, str(PRODUCTION))
from production_common import CONFIG, METHODS, digest, lock, manifest, read_json
from rh_h42.production.analyze_results import uncertainty
from rh_h42.production.generate_instances import build, generate
from rh_h42.production.consolidate_results import consolidate


class ProductionCampaignTests(unittest.TestCase):
    def test_signed_matrix_and_common_random_numbers(self):
        data = build(read_json(CONFIG))
        self.assertEqual(len(data["instances"]), 60)
        self.assertEqual(len({j for i in data["instances"] for j in i["executions"].values()}), 180)
        self.assertEqual(data["settings"]["pre_seconds"], 900)
        self.assertEqual(data["settings"]["post_seconds"], 900)
        self.assertEqual([(c["leaves"], c["post_leaves"]) for c in data["settings"]["cells"]],
                         [(128, 64), (256, 128), (512, 128)] * 2)
        self.assertEqual(len({p["realized_seed"] for p in data["panels"].values()}), 10)
        self.assertEqual(len({p["planning_seed"] for p in data["panels"].values()}), 10)
        for group in (0, 3):
            self.assertEqual({i["panel"] for i in data["instances"][group * 10:group * 10 + 30]
                              if i["replica"] == 2}, {("U00" if group == 0 else "U11") + "-R02"})
        for panel in data["panels"].values():
            self.assertNotEqual(panel["realized_seed"], panel["planning_seed"])
            self.assertEqual(len(panel["shocks"]), 30)
            self.assertEqual(digest(panel["shocks"]), panel["path_hash"])
        self.assertEqual(data["panels"]["U00-R01"]["realized_seed"], data["panels"]["U11-R01"]["realized_seed"])
        self.assertNotEqual(data["panels"]["U00-R01"]["path_hash"], data["panels"]["U11-R01"]["path_hash"])

    def test_generating_is_idempotent_and_incompatible_inputs_are_rejected(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            cfg = read_json(CONFIG)
            first = generate(root, cfg)
            self.assertEqual(first, generate(root, cfg))
            with self.assertRaises(ValueError):
                generate(root, dict(cfg, pre_seconds=1800, post_seconds=1800))
            self.assertEqual(first, manifest(root))
            self.assertFalse((root / "runs").exists())

    def test_checkpoint_resume_and_lock_in_smoke(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            cfg = read_json(CONFIG)
            data = generate(root, cfg, smoke=True)
            task = data["instances"][0]
            key = task["id"]
            folder = root / "runs" / key
            script = [sys.executable, str(PRODUCTION / "run_instance.py"), "--root", str(root), key]
            with lock(folder):
                duplicate = subprocess.run(script, capture_output=True, timeout=30)
                self.assertEqual(duplicate.returncode, 75)
            stopped = subprocess.run([*script, "--interrupt-after", "1"], capture_output=True, timeout=30)
            self.assertEqual(stopped.returncode, 1)
            first_path = folder / "MS-RH/period-01.json.gz"
            preserved = first_path.read_bytes()
            resumed = subprocess.run(script, capture_output=True, timeout=45)
            self.assertEqual(resumed.returncode, 0, (folder / "run.log").read_text())
            self.assertEqual(first_path.read_bytes(), preserved)
            second = read_json(folder / "MS-RH/period-02.json.gz")["payload"]["ledger"]
            first = read_json(first_path)["payload"]["ledger"]
            self.assertEqual(second["state"]["before"]["opening_inventory"], first["ending_inventory"])
            expected = [r for r in first["state"]["pending"] if r["period"] > 2]
            self.assertEqual(second["state"]["before"]["pending"], expected)
            self.assertEqual(len(tuple((folder / "trees").glob("*.json.gz"))), 3)
            groups = consolidate(root, root / "analysis")
            self.assertEqual(len(groups["trajectories"]), len(METHODS))
            self.assertEqual(len(groups["periods"]), 3 * len(METHODS))
            posts = [r for r in groups["solves"] if r["phase"] == "post"]
            self.assertEqual(len(posts), 9)
            self.assertTrue(all(r["cplex_problem_type"] == "LP" and r["binary_variables"] == 0 for r in posts))
            self.assertTrue(all(r["rel_upper_bound"] >= r["rel_projected_value"] - 1e-7
                                for r in groups["periods"] if r["method"] == "REL-EVAL-RH"))
            complete = folder / "MS-RH/complete.json"
            changed = read_json(complete)
            changed["payload"]["periods"] = 99
            complete.write_text(json.dumps(changed))
            verified = consolidate(root, root / "analysis")
            self.assertEqual(len(verified["trajectories"]), 2)
            ms_status = next(r for r in verified["status"] if r["instance"] == key and r["method"] == "MS-RH")
            self.assertEqual(ms_status["status"], "incompatible")
            self.assertEqual(hashlib.sha256(first_path.read_bytes()).digest(), hashlib.sha256(preserved).digest())

    def test_paired_inference_has_no_interval_for_one_trajectory(self):
        self.assertIsNone(uncertainty([])["mean"])
        self.assertIsNone(uncertainty([2.])["ci_low"])
        result = uncertainty([1., 1., 1.])
        self.assertEqual(result["pairs"], 3)
        self.assertEqual((result["mean"], result["ci_low"], result["ci_high"]), (1., 1., 1.))
