import json
import unittest
from dataclasses import asdict, replace

from ato_pricing.data import Product, Shock
from ato_pricing.scalar_ldr import check_price_interval, project_scalar, train_ao, train_qp
from ato_pricing.scalar_rule import ScalarCoefficients, ScalarRule
from ato_pricing.scalar_verify import verify_scalar
from ato_pricing.tree import ScenarioTree
from ato_pricing.uncertainty import FiniteProcess
from ato_pricing.vector_rule import FeatureScales
from fixtures import atom, one_product


class ScalarTests(unittest.TestCase):
    def setUp(self):
        self.tree = ScenarioTree(1, FiniteProcess((atom(),)).outcomes)

    def instance(self, stock):
        return replace(one_product(1, stock), products=(Product(100, 2, (10, 40)),))

    def checked(self, fit):
        self.assertTrue(fit.solution.report.optimal)
        self.assertTrue(fit.verification.passed)
        self.assertEqual((fit.integer_variables, fit.binary_variables, fit.quadratic_constraints), (0, 0, 0))
        return fit

    def test_interior_and_convex_bounds(self):
        instance = self.instance(100)
        global_fit, lower, upper = [self.checked(train_qp(instance, self.tree, mode))
                                    for mode in ("QP", "LB", "UB")]
        self.assertEqual((global_fit.optimality_target, lower.optimality_target, upper.optimality_target), (3, 1, 1))
        self.assertEqual(global_fit.cplex_problem_type, "MIQP")
        self.assertEqual(global_fit.solution.report.status_code, 101)
        self.assertAlmostEqual(global_fit.solution.report.best_bound, 1250, delta=1e-6)
        for fit in (global_fit, lower, upper):
            self.assertAlmostEqual(fit.real_profit, 1250, delta=1e-6)
            self.assertAlmostEqual(fit.prices["n0"][0], 25, delta=1e-6)
            self.assertAlmostEqual(fit.solution.decisions.post["m0"].sales[0], 50, delta=1e-6)
        wrong = verify_scalar(instance, self.tree, lower.solution.decisions, lower.prices,
                              lower.real_profit, rule=lower.rule, bound="LB",
                              lost_sales={"m0": (1,)}, optimized_objective=1250)
        self.assertFalse(wrong.passed)

    def test_limited_stock_and_alternation_from_three_starts(self):
        instance = self.instance(30)
        fit = self.checked(train_qp(instance, self.tree, "QP"))
        self.assertAlmostEqual(fit.prices["n0"][0], 35, delta=1e-6)
        self.assertAlmostEqual(fit.solution.decisions.post["m0"].sales[0], 30, delta=1e-6)
        self.assertAlmostEqual(fit.real_profit, 1050, delta=1e-6)
        lower, upper = [self.checked(train_qp(instance, self.tree, mode)) for mode in ("LB", "UB")]
        self.assertLessEqual(lower.solution.report.objective, fit.real_profit + 1e-5)
        self.assertGreaterEqual(upper.solution.report.objective + 1e-5, fit.real_profit)
        self.assertAlmostEqual(upper.solution.report.objective, 1100, delta=1e-5)
        self.assertAlmostEqual(upper.real_profit, 900, delta=1e-5)
        for run, initial, best in zip(train_ao(instance, self.tree), (10, 25, 40), (1050, 1050, 800)):
            self.assertAlmostEqual(run.initial.prices["n0"][0], initial)
            self.assertAlmostEqual(run.best.real_profit, best, delta=1e-6)
            self.assertEqual(run.stop_reason, "stagnation")
            for step in run.steps:
                self.checked(step.block)
                self.assertTrue(step.accepted)
                self.assertLessEqual(step.fixed_residual, 1e-7)
                self.assertGreaterEqual(step.block.real_profit + 1e-7, step.previous_profit)

    def test_clipping_and_incompatible_qp_domain(self):
        instance = one_product(1, 10, a=5, prices=(2, 8))
        check = check_price_interval(instance, self.tree)
        self.assertFalse(check.compatible)
        self.assertEqual(check.minimum_raw_demand, -3)
        for mode in ("QP", "LB", "UB"):
            with self.assertRaisesRegex(ValueError, "negative raw demand"):
                train_qp(instance, self.tree, mode)
        runs = train_ao(instance, self.tree)
        self.assertEqual(runs[-1].initial.solution.decisions.post["m0"].sales, (0,))
        self.assertEqual(runs[-1].initial.real_profit, 0)
        self.assertEqual(runs[0].best.real_profit, 6)
        for run in runs:
            self.assertTrue(run.best.verification.passed)

    def test_projection_and_rule_round_trip(self):
        instance = self.instance(100)
        fit = self.checked(train_qp(instance, self.tree, "LB"))
        restored = ScalarRule.from_dict(json.loads(json.dumps(asdict(fit.rule))))
        projected, selections = project_scalar(instance, self.tree, restored)
        self.checked(projected)
        self.assertEqual(selections["n0"].prices, (10,))
        self.assertEqual(selections["n0"].distances, (15,))
        self.assertAlmostEqual(projected.real_profit, 800)
        self.assertEqual(restored, fit.rule)
        for latent, price, saturated in ((2, 10, True), (25, 10, False), (30, 40, False), (51, 40, True)):
            rule = replace(restored, coefficients=((ScalarCoefficients(latent, ()),),))
            selected = rule.select(1, ())
            self.assertEqual((selected.latent, selected.prices, selected.saturated), ((latent,), (price,), (saturated,)))

    def test_exogenous_prefix_and_independent_price_replay(self):
        instance = one_product(2, 2, prices=(3, 5))
        scales = FeatureScales(2, (4,), (2,), (1,))
        rule = ScalarRule(((ScalarCoefficients(4, ()),),
                           (ScalarCoefficients(4, (0, 1, 0)),)), ((3, 5),), scales)
        past = (Shock(1, (4,), (1,)),)
        self.assertEqual(rule.evaluate(2, past), (5,))
        with self.assertRaises(ValueError):
            rule.evaluate(2, past + past)
        fit = train_qp(instance, ScenarioTree(2, FiniteProcess((atom(), atom())).outcomes), "LB", scales=scales)
        self.assertEqual(fit.rule.scales, scales)
        self.assertTrue(fit.verification.passed)
