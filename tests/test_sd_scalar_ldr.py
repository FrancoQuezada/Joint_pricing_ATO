import json
import unittest
from dataclasses import asdict, replace
from unittest.mock import patch

from ato_pricing.baseline import SolveOptions, SolveResult
from ato_pricing.data import Shock
from ato_pricing.scalar_ldr import _fit, constant_rule, project_scalar
from ato_pricing.scalar_rule import ScalarCoefficients, ScalarRule
from ato_pricing.scalar_verify import verify_scalar
from ato_pricing.sd_scalar_ldr import SDInitialization, recover_initialization, run_sd, train_sd_scalar
from ato_pricing.simulation import PreState
from ato_pricing.tree import ScenarioTree
from ato_pricing.uncertainty import FiniteProcess
from ato_pricing.vector_rule import FeatureScales
from fixtures import atom, one_product


def joint_case():
    instance = one_product(2, 0, a=10, prices=(2, 8), cost=1)
    tree = ScenarioTree(2, FiniteProcess((atom(-2), atom())).outcomes)
    scales = FeatureScales(1, (1,), (1,), (2,))
    rule = ScalarRule(((ScalarCoefficients(8, (), (0,)),),
                       (ScalarCoefficients(8, (0, 0, 0), (-2,)),)), ((2, 8),), scales)
    return instance, tree, rule


class SDRuleTests(unittest.TestCase):
    def test_available_state_projection_and_export(self):
        instance, tree, rule = joint_case()
        observed = tree.pre[1].history
        low = PreState(2, (0,), (1,), (1,), (), observed, 1e-7)
        high = replace(low, receipts=(4,), available=(4,))
        self.assertEqual(rule.select_state(low).latent, (7,))
        self.assertEqual(rule.select_state(high).latent, (4,))
        self.assertEqual(rule.select_state(low).prices, (8,))
        self.assertEqual(rule.select_state(high).prices, (2,))
        restored = ScalarRule.from_dict(json.loads(json.dumps(asdict(rule))))
        self.assertEqual(restored.select_state(high), rule.select_state(high))
        with self.assertRaises(ValueError):
            restored.select(2, observed)
        with self.assertRaises(ValueError):
            restored.select(2, observed + (Shock(1, (0,), (1,)),), (4,))
        with self.assertRaisesRegex(ValueError, "causal controller"):
            project_scalar(instance, tree, restored)


class SDTrainingTests(unittest.TestCase):
    options = SolveOptions(time_limit=2)

    def test_joint_movement_has_value_and_pricing_replay_is_joint(self):
        instance, tree, rule = joint_case()
        fixed = {"n0": (8,), "n1": (7,)}
        fit = _fit(instance, tree, self.options, "operation", rule=rule,
                   fixed_coefficients=True, fixed_prices=fixed)
        self.assertTrue(fit.verification.passed)
        self.assertAlmostEqual(fit.real_profit, 6)
        self.assertAlmostEqual(fit.verification.availability["n1"][0], 1)
        self.assertAlmostEqual(fit.solution.decisions.post["m1"].inventory[0], 0)
        rejected = verify_scalar(instance, tree, fit.solution.decisions,
                                 dict(fit.prices, n1=(8,)), fit.real_profit, rule=rule)
        self.assertFalse(rejected.passed)
        self.assertEqual(rejected.price_replay_residual, 1)
        wrong = replace(rule, coefficients=(rule.coefficients[0], (
            replace(rule.coefficients[1][0], gamma=(-1,)),)))
        rejected = verify_scalar(instance, tree, fit.solution.decisions, fit.prices,
                                 fit.real_profit, rule=wrong)
        self.assertFalse(rejected.passed)
        self.assertAlmostEqual(rejected.price_replay_residual, .5)
        seed = SDInitialization("analytic", rule, fit, 0)
        for method in ("AO-LP", "AO-QP", "AO-CVX"):
            with self.subTest(method=method):
                run = run_sd(instance, tree, method, seed, self.options, max_iterations=1)
                step, = run.iterations
                for block in (*step.operational, step.pricing):
                    f = block.fit
                    self.assertTrue(f.verification.passed)
                    self.assertEqual((f.integer_variables, f.binary_variables, f.quadratic_constraints),
                                     (0, 0, 0))
                    self.assertLessEqual(block.fixed_residual, 1e-7)
                self.assertGreaterEqual(step.output_profit + 1e-7, step.input_profit)
                if method == "AO-LP":
                    self.assertEqual(step.linked_pre_nodes_in_lp, 1)
                    self.assertAlmostEqual(step.operational[0].availability_change, 0)
                    self.assertAlmostEqual(step.operational[0].fit.real_profit, 6)
                    self.assertAlmostEqual(run.best.real_profit, 7)
                elif method == "AO-QP":
                    self.assertEqual(step.operational[0].fit.optimality_target, 3)
                    self.assertAlmostEqual(step.operational[0].fit.prices["n1"][0], 4.5, places=5)
                    self.assertAlmostEqual(step.operational[0].availability_change, 2.5, places=5)
                    self.assertAlmostEqual(step.operational[0].fit.real_profit, 12.25, places=5)
                    self.assertAlmostEqual(run.best.real_profit, 19.25, places=5)
                else:
                    self.assertEqual([x.fit.optimality_target for x in step.operational], [1, 1])
                    self.assertGreater(run.best.real_profit, 6)

    def test_zero_embedding_starts_and_infeasible_recovery(self):
        instance = one_product(2, 1, a=8, prices=(2, 8))
        first = tuple((Shock(1, (offset,), (1,)), q) for offset, q in zip((-3, -2, -1), (.25, .25, .5)))
        tree = ScenarioTree(2, FiniteProcess((first, atom(-20))).outcomes)
        exogenous = constant_rule(instance, FeatureScales.unit(instance), "mid")
        prices = {n.id: exogenous.evaluate(n.period, n.history) for n in tree.pre}
        e = _fit(instance, tree, self.options, "operation", rule=exogenous, fixed_prices=prices)
        trained = train_sd_scalar(instance, tree, e, self.options, seed=123, max_iterations=1)
        repeated = train_sd_scalar(instance, tree, e, self.options, seed=123, max_iterations=1)
        self.assertEqual(trained.initializations[2].proposed_rule, repeated.initializations[2].proposed_rule)
        zero = trained.initializations[0].fit
        self.assertTrue(zero.verification.passed)
        self.assertEqual(zero.real_profit, e.real_profit)
        self.assertEqual(zero.prices, e.prices)
        self.assertEqual(zero.solution.decisions, e.solution.decisions)
        lp = [run for run in trained.runs if run.method == "AO-LP"]
        self.assertTrue(all(run.best.verification.passed for run in lp))
        self.assertTrue(all(run.stop_reason == "inapplicable_clipped_demand" for run in trained.runs
                            if run.method != "AO-LP"))
        impossible = replace(exogenous, coefficients=((ScalarCoefficients(5, (), (0,)),),
                             (ScalarCoefficients(5, (0, 0, 0), (-100,)),)))
        rejection = recover_initialization(instance, tree, "infeasible", e, impossible, self.options)
        self.assertIsNone(rejection.fit.solution.decisions)
        self.assertEqual(rejection.fit.solution.report.status_code, 3)
        ignored = run_sd(instance, tree, "AO-LP", rejection, self.options)
        self.assertEqual(ignored.stop_reason, "invalid_initialization")
        self.assertIsNone(ignored.best)

    def test_limit_with_and_without_incumbent(self):
        instance, tree, rule = joint_case()
        fixed = {"n0": (8,), "n1": (7,)}
        fit = _fit(instance, tree, self.options, "operation", rule=rule,
                   fixed_coefficients=True, fixed_prices=fixed)
        init = SDInitialization("analytic", rule, fit, 0)
        candidate = _fit(instance, tree, self.options, "QP", rule=rule, fixed_coefficients=True)
        for with_incumbent in (True, False):
            with self.subTest(with_incumbent=with_incumbent):
                report = replace(candidate.solution.report, status_code=107 if with_incumbent else 108,
                                 optimal=False, has_incumbent=with_incumbent,
                                 objective=candidate.solution.report.objective if with_incumbent else None)
                limited = replace(candidate, solution=SolveResult(report, candidate.solution.decisions if
                                  with_incumbent else None),
                                  verification=candidate.verification if with_incumbent else None)

                def inject(*args, **kwargs):
                    return limited if args[3] == "QP" else _fit(*args, **kwargs)

                with patch("ato_pricing.sd_scalar_ldr._fit", side_effect=inject):
                    run = run_sd(instance, tree, "AO-QP", init, self.options, max_iterations=1)
                self.assertAlmostEqual(run.best.real_profit, 19.25 if with_incumbent else 7, places=5)
                self.assertEqual(run.iterations[0].selected_operation, "QP" if with_incumbent else None)
