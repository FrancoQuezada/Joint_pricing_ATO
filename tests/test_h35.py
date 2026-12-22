import json
from dataclasses import asdict, replace
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ato_pricing.data import Shock
from ato_pricing.experiment_statistics import by_training_block, describe, paired
from ato_pricing.policy_selection import select_validation
from ato_pricing.scalar_rule import ScalarRule
from ato_pricing.uncertainty import ShockStreams, sample_path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
from h35_common import Archive, CONFIG, ES, EV, SDS, SDV, digest, load_cases, make_panel, make_tree, split_seeds
from h35_evaluation import evaluation_version, freeze, read_manifest, run_test, validation_stage
from h35_pipeline import run_case
from h35_training import scalar_instance, train_portfolio, verified_portfolio
from h341_common import read_json, with_catalog, write_json


def sample_result(i, profit):
    return {"trajectory": i, "metrics": {"profit": profit}}


class H35StatisticsTests(unittest.TestCase):
    def test_student_interval_uses_independent_adjustments(self):
        rows = by_training_block({"a": [1, 3], "b": [9, 11]})
        independent = rows["independent_training_blocks"]
        self.assertEqual(independent["n"], 2)
        self.assertEqual(independent["mean"], 6)
        self.assertAlmostEqual(independent["standard_error"], 4)
        self.assertAlmostEqual(independent["interval"][1], 6 + 4 * 12.7062047364)
        self.assertEqual(rows["pooled_descriptive"]["n"], 4)
        self.assertNotIn("standard_error", rows["pooled_descriptive"])
        self.assertAlmostEqual(rows["average_within_block_sd"], 2**.5)
        self.assertIsNone(describe([1])["interval"])

    def test_pairing_matches_trajectory_identifiers(self):
        left = [sample_result(1, 5), sample_result(2, 1)]
        right = [sample_result(2, 3), sample_result(1, 2)]
        self.assertEqual(paired(left, right), {1: 3, 2: -2})
        for malformed in (right[:1], [right[0], right[0]]):
            with self.assertRaises(ValueError):
                paired(left, malformed)

    def test_validation_prefers_zero_only_in_ties_and_requires_all_results(self):
        zero = {"id": "zero", "gamma_zero_reference": True, "training_objective": -1000}
        a = {"id": "a", "gamma_zero_reference": False, "training_objective": 1000}
        b = {"id": "b", "gamma_zero_reference": False, "training_objective": 2000}
        candidates = [b, a, zero]
        scores = {"zero": [2, 6], "a": [4, 4], "b": [3, 5]}
        self.assertEqual(select_validation(candidates, scores, 1e-7)[0]["id"], "zero")
        scores["zero"] = [0, 0]
        self.assertEqual(select_validation(candidates, scores, 1e-7)[0]["id"], "a")
        scores["b"] = [6, 6]
        self.assertEqual(select_validation(list(reversed(candidates)), scores, 1e-7)[0]["id"], "b")
        with self.assertRaises(ValueError):
            select_validation(candidates, {"zero": [1], "a": [2]}, 1e-7)


class H35PipelineTests(unittest.TestCase):
    def setUp(self):
        case = load_cases(CONFIG)["B16-K2"]
        # Fast but physically unchanged W4 tree, small independent panels.
        self.case = replace(case, branching=(2, 2, 1, 1), config=dict(
            case.config, validation_paths=2, test_paths=2,
            online=dict(case.config["online"], branching=[1, 1, 1, 1]),
            training=dict(case.config["training"], vector_iterations=1, exogenous_scalar_methods=["AO"],
                          scalar_free_methods=[], state_scalar_methods=["AO-LP"],
                          exogenous_initializations=["mid"], state_initializations=["E-gamma-zero"],
                          exogenous_scalar_iterations=1, state_scalar_iterations=1)))
        self.seed = case.config["training_seeds"][0]
        self.seeds = split_seeds(self.case, self.seed)

    def test_seed_roles_are_independent_and_reproducible(self):
        self.assertEqual(len(set(self.seeds.values())), len(self.seeds))
        tree = make_tree(self.case, self.seeds)
        val = make_panel(self.case, "validation", self.seeds["validation"], self.seeds["planning_validation"])
        test = make_panel(self.case, "test", self.seeds["test"], self.seeds["planning_test"])
        val2 = make_panel(self.case, "validation", self.seeds["validation"], self.seeds["planning_validation"])
        self.assertEqual(val, val2)
        self.assertNotEqual(digest([asdict(s) for s in tree.post[-1].history]), digest(val[-1]["shocks"]))
        self.assertNotEqual(digest(val), digest(test))
        self.assertTrue({x["planning_seed"] for x in val}.isdisjoint(x["planning_seed"] for x in test))
        second = split_seeds(self.case, self.seed + 1)
        self.assertNotEqual(second["test"], self.seeds["test"])
        self.assertNotEqual(make_tree(self.case, second), tree)

    def test_archive_reuses_only_compatible_and_intact_stages(self):
        with TemporaryDirectory() as old, TemporaryDirectory() as new:
            previous = Archive(Path(old))
            signature = {"tree": "a", "budget": 1}
            expected, source = previous.stage("train", signature, lambda: {"x": 1})
            self.assertEqual(source, "computed")
            current = Archive(Path(new), Path(old))
            result, source = current.stage("train", signature)
            self.assertEqual(result, expected)
            self.assertEqual(source, "imported")
            self.assertEqual(current.stage("train", signature)[1], "local")
            with self.assertRaises(FileNotFoundError):
                current.stage("train", dict(signature, budget=2))
            artifact = next((Path(new) / "objects" / "train").glob("*.json.gz"))
            with self.assertRaisesRegex(ValueError, "Incompatible"):
                Archive.load(artifact, dict(signature, tree="b"))
            record = read_json(artifact)
            record["payload"]["x"] = 2
            write_json(artifact, record)
            with self.assertRaisesRegex(ValueError, "Corrupted"):
                current.stage("train", signature)

    def test_scalar_fit_reused_across_catalogs_and_gamma_zero_reverified(self):
        other = replace(self.case, instance=with_catalog(self.case.instance, 5))
        self.assertEqual(scalar_instance(self.case.instance), scalar_instance(other.instance))
        tree = make_tree(self.case, self.seeds)
        with TemporaryDirectory() as temp:
            archive = Archive(Path(temp))
            records, _ = train_portfolio(archive, self.case, tree, self.seeds, (SDS,))
            changed, sources = train_portfolio(archive, other, tree, self.seeds, (SDS,))
            self.assertEqual(records[ES]["content_hash"], changed[ES]["content_hash"])
            self.assertEqual(records[SDS]["content_hash"], changed[SDS]["content_hash"])
            self.assertEqual(sources[SDS], "local")
            candidates, _ = verified_portfolio(other.instance, tree, changed, (SDS,))
            self.assertTrue(any(r["gamma_zero_reference"] for r in candidates[SDS]))
            self.assertTrue(all(len(ScalarRule.from_dict(r["rule"]).prices[0]) == 5 for r in candidates[SDS]))
            self.assertFalse(any(c in records for c in (EV, SDV)))

    def test_freeze_is_immutable_and_test_requires_it_before_sampling(self):
        with TemporaryDirectory() as temp:
            p = Path(temp) / "m.json"
            with patch("h35_evaluation.make_panel") as draw:
                with self.assertRaises(FileNotFoundError):
                    run_test(Archive(Path(temp)), self.case, p, "run1")
                draw.assert_not_called()
            manifest = {"run_id": "run1", "evaluation_version": evaluation_version(),
                        "selected": {}, "references": {}, "policies": []}
            self.assertEqual(freeze(p, manifest), manifest)
            with self.assertRaisesRegex(ValueError, "different frozen"):
                freeze(p, dict(manifest, policies=[EV]))
            damaged = read_json(p)
            damaged["manifest"]["policies"].append(ES)
            write_json(p, damaged)
            with self.assertRaisesRegex(ValueError, "Corrupted"):
                read_manifest(p)

    def test_validation_api_only_draws_the_validation_panel(self):
        with TemporaryDirectory() as temp, patch("h35_evaluation.make_panel", wraps=make_panel) as draw:
            # Empty registry gives a pure test of the split boundary.
            _, summary = validation_stage(Archive(Path(temp)), self.case, {},
                                          self.seeds["validation"], self.seeds["planning_validation"])
            draw.assert_called_once_with(self.case, "validation", self.seeds["validation"],
                                         self.seeds["planning_validation"])
            self.assertEqual(digest(summary["panel"]), summary["panel_hash"])

    def test_resume_and_replay_keep_frozen_rules_and_verify_ledger(self):
        from h35_evaluation import make_panel as original
        def observe(case, phase, sample, planning):
            if phase == "test":
                self.assertEqual(len(list(Path(temp).glob("runs/*/manifest.json"))), 1)
            return original(case, phase, sample, planning)

        with TemporaryDirectory() as temp, patch("h35_evaluation.make_panel", side_effect=observe):
            archive = Archive(Path(temp))
            directory = run_case(archive, self.case, self.seed, (SDV, "MAX-PRICE"))
            m = read_manifest(directory / "manifest.json")
            self.assertTrue(any(r["gamma_zero_reference"] for r in m["validation_candidates"][SDV]))
            frozen_hash = digest(m)
            first = read_json(directory / "test.json.gz")
            with patch("h35_pipeline.train_portfolio", side_effect=AssertionError("training during resume")):
                run_case(archive, self.case, self.seed, (SDV, "MAX-PRICE"))
                run_case(archive, self.case, self.seed, (SDV, "MAX-PRICE"), mode="evaluate", replay="independent")
            replay = read_json(directory / "test-independent.json.gz")
            self.assertEqual(frozen_hash, digest(read_manifest(directory / "manifest.json")))
            self.assertEqual(replay["panel_hash"], first["panel_hash"])
            self.assertTrue(replay["verified"])
            for name in first["policies"]:
                self.assertEqual([x["simulation"] for x in first["policies"][name]["runs"]],
                                 [x["simulation"] for x in replay["policies"][name]["runs"]])

    def test_inline_finite_law_and_seeded_structural_generation(self):
        shock = asdict(Shock(1, (0,), (1,)))
        raw = read_json(CONFIG)
        del raw["base"]
        raw["instance"] = {"horizon": 1, "bom": [[1]], "products": [{"a": 8, "b": 1, "prices": [3, 6]}],
                           "purchase_cost": [2], "holding_cost": [0], "initial_inventory": [2]}
        raw["process"] = {"kind": "finite", "stages": [[{"shock": shock, "probability": 1.0}]]}
        raw["cases"] = {"tiny": {"branching": [1], "structural_draws": {"purchase_cost": [[1, 3]]}}}
        raw["online"]["branching"] = [1]
        with TemporaryDirectory() as temp:
            path = Path(temp) / "config.json"
            write_json(path, raw)
            case = load_cases(path)["tiny"]
            self.assertEqual(load_cases(path)["tiny"].instance.purchase_cost, case.instance.purchase_cost)
            self.assertEqual(sample_path(case.process, 1, ShockStreams(1)), (Shock(**shock),))
            raw["seeds"]["instance"] += 1
            write_json(path, raw)
            self.assertNotEqual(load_cases(path)["tiny"].instance.purchase_cost, case.instance.purchase_cost)
