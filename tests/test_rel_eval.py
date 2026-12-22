from dataclasses import replace
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ato_pricing.baseline import SolveResult, build_model, solve
from ato_pricing.data import Shock
from ato_pricing.rel_eval import REL_EVAL_RH, RelEvalRollingHorizon, evaluate_rel_eval, round_prices
from ato_pricing.simulation import PreAction, simulate
from ato_pricing.solution import Decisions, PreDecision
from ato_pricing.tree import ScenarioTree
from ato_pricing.uncertainty import FiniteProcess
from ato_pricing.vector_ldr import free_relaxation
from ato_pricing.verify import verify_trajectory
from fixtures import atom, one_product

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples"))
from h35_common import Archive, load_cases, read_json
from h35_pipeline import run_case


class RelEvalTreeTests(unittest.TestCase):
    def test_argmax_per_node_and_existing_tie_tolerance(self):
        instance = one_product(1, 3, prices=(3, 5))
        decisions = Decisions({
            "a": PreDecision((0,), ((.3, .7),)),
            "b": PreDecision((0,), ((.5, .5),)),
            "c": PreDecision((0,), ((.5 - 2e-9, .5 + 2e-9),)),
            "d": PreDecision((0,), ((.499, .501),)),
        }, {})
        self.assertEqual(round_prices(instance, decisions), {"a": (5,), "b": (3,), "c": (3,), "d": (5,)})

    def test_known_rounding_loss_and_bounds(self):
        instance = one_product(1, 3, prices=(3, 5))
        tree = ScenarioTree(1, FiniteProcess((atom(),)).outcomes)
        result = evaluate_rel_eval(instance, tree)
        with build_model(instance, tree) as model:
            discrete = solve(model)
        free = free_relaxation(instance, tree)
        self.assertTrue(discrete.report.optimal)
        self.assertAlmostEqual(result.relaxed_objective, 11)
        self.assertAlmostEqual(free.solution.report.objective, result.relaxed_objective)
        self.assertAlmostEqual(discrete.report.objective, 10)
        self.assertAlmostEqual(result.discrete_profit, 9)
        self.assertEqual(result.prices["n0"], (3,))
        event = tree.post[0].id
        self.assertEqual(result.relaxation.decisions.post[event].sales_by_price, ((2, 1),))
        self.assertEqual(result.operations.decisions.post[event].sales_by_price, ((3, 0),))
        self.assertAlmostEqual(result.rounding_loss, 2)
        self.assertAlmostEqual(result.upper_bound, 11)
        self.assertAlmostEqual(result.absolute_gap, 2)
        self.assertAlmostEqual(result.relative_gap, 2 / 9)
        for stage in (result.relaxation, result.operations):
            self.assertTrue(stage.attempt.checked and stage.verification.information_consistent)
            self.assertTrue(stage.attempt.report.optimal)
            self.assertEqual(stage.attempt.report.binary_variables, 0)
            self.assertEqual(stage.attempt.report.integer_variables, 0)

    def test_uncertainty_changes_sales_but_root_price_is_shared(self):
        instance = one_product(1, 5, prices=(3, 5))
        law = ((Shock(1, (-2,), (1,)), .4), (Shock(1, (0,), (1,)), .6))
        tree = ScenarioTree(1, lambda _: law)
        result = evaluate_rel_eval(instance, tree)
        pre, = result.prices
        first, second = result.operations.verification.ledger.values()
        self.assertEqual(first.pre_node, pre)
        self.assertEqual(second.pre_node, pre)
        self.assertEqual(first.prices, second.prices)
        self.assertNotEqual(first.sales, second.sales)
        self.assertTrue(result.operations.verification.information_consistent)

    def test_post_relaxation_and_operations_preserve_commitment(self):
        instance = one_product(2, 0, prices=(3, 5))
        current = Shock(1, (0,), (1,))
        tree = ScenarioTree(2, FiniteProcess((atom(), atom())).outcomes, observed_current=current)
        commitment = PreAction((5,), (2,))
        result = evaluate_rel_eval(instance, tree, commitment=commitment)
        self.assertIsNotNone(result.relaxation)
        self.assertEqual(result.prices[tree.pre[0].id], commitment.prices)
        for stage in (result.relaxation, result.operations):
            self.assertTrue(stage.attempt.checked)
            decision = stage.decisions.pre[tree.pre[0].id]
            self.assertEqual(decision.orders, commitment.orders)
            self.assertEqual(decision.price_weights, ((0, 1),))
            future = next(r for r in stage.verification.ledger.values() if r.period == 2)
            self.assertEqual(future.receipts, (2,))

    def test_time_limited_relaxation_has_no_certified_loss_or_upper_bound(self):
        instance = one_product(1, 3, prices=(3, 5))
        tree = ScenarioTree(1, FiniteProcess((atom(),)).outcomes)

        def limited(formulation, options, **kwargs):
            result = solve(formulation, options, **kwargs)
            if any(w.lb != w.ub for r in formulation.price_weights.values() for row in r for w in row):
                return SolveResult(replace(result.report, optimal=False, status="time limit exceeded"), result.decisions)
            return result

        with patch("ato_pricing.rel_eval.solve", side_effect=limited):
            result = evaluate_rel_eval(instance, tree)
        self.assertTrue(result.relaxation.attempt.checked)
        self.assertTrue(result.operations.attempt.checked)
        self.assertIsNone(result.upper_bound)
        self.assertIsNone(result.rounding_loss)
        self.assertIsNone(result.absolute_gap)


class RelEvalCausalTests(unittest.TestCase):
    def test_future_and_current_shocks_do_not_leak_into_decisions(self):
        instance = one_product(3, 2, a=8, prices=(4, 6), cost=3, holding=.2)
        usual, high, low = (Shock(1, (delta,), (1,)) for delta in (0, 2, -1))
        process = FiniteProcess((((usual, .5), (high, .5)),) * 3)

        def execute(path):
            policy = RelEvalRollingHorizon(process=process, branching=(2, 2, 2), planning_seed=55)
            run = simulate(instance, path, policy)
            self.assertTrue(verify_trajectory(instance, run).passed)
            self.assertTrue(all(not r.used_fallback for r in policy.planning_log))
            self.assertEqual([len(r.attempts) for r in policy.planning_log], [2, 2, 2, 2, 2, 1])
            return run

        original = execute((usual, usual, usual))
        changed_current = execute((usual, high, low))
        changed_future = execute((usual, usual, high))
        self.assertEqual(original.periods[1].state.action, changed_current.periods[1].state.action)
        self.assertEqual(original.periods[:2], changed_future.periods[:2])

    def test_solver_fallback_retains_post_commitment_and_accounting(self):
        from docplex.mp.utils import DOcplexException

        instance = one_product(2, 0, prices=(3, 5), cost=1)
        process = FiniteProcess((atom(-2), atom()))
        path = (process.stages[0][0][0], process.stages[1][0][0])
        policy = RelEvalRollingHorizon(outcomes=process.outcomes, planning_seed=11)

        def fail_post(instance, tree, **kwargs):
            if kwargs.get("fixed_root") is not None:
                raise DOcplexException("injected post-decision failure")
            return build_model(instance, tree, **kwargs)

        with patch("ato_pricing.rel_eval.build_model", side_effect=fail_post):
            run = simulate(instance, path, policy)
        self.assertGreater(run.periods[0].state.action.orders[0], 0)
        self.assertEqual(run.periods[1].state.before.receipts, run.periods[0].state.action.orders)
        self.assertTrue(all(r.used_fallback for r in policy.planning_log if r.phase == "post"))
        self.assertTrue(verify_trajectory(instance, run).passed)

    def test_h35_selectable_online_only_and_reproducible_from_manifest(self):
        with TemporaryDirectory() as temp:
            archive = Archive(Path(temp))
            for case in load_cases(ROOT / "configs/h3_6.json").values():
                with self.subTest(case=case.name):
                    directory = run_case(archive, case, 202, (REL_EVAL_RH,))
                    manifest = read_json(directory / "manifest.json")["manifest"]
                    self.assertEqual(manifest["training_stages"], {})
                    self.assertEqual(manifest["selected"], {})
                    self.assertEqual(manifest["validation"]["candidate_path_evaluations"], 0)
                    self.assertFalse(manifest["references"][REL_EVAL_RH]["training_required"])
                    run_case(archive, case, 202, (REL_EVAL_RH,), mode="evaluate", replay="compare")
                    first = read_json(directory / "test.json.gz")
                    second = read_json(directory / "test-compare.json.gz")
                    self.assertEqual(first["panel_hash"], second["panel_hash"])
                    stage = first["policies"][REL_EVAL_RH]
                    self.assertEqual(stage["summary"]["problems"], 3 * (4 * case.instance.horizon - 1))
                    self.assertTrue(all(r["verification"]["passed"] for r in stage["runs"]))
                    self.assertEqual([r["simulation"] for r in stage["runs"]],
                                     [r["simulation"] for r in second["policies"][REL_EVAL_RH]["runs"]])
