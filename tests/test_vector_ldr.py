import json
import unittest
from dataclasses import asdict, replace

from ato_pricing.baseline import build_model, solve
from ato_pricing.data import Receipt
from ato_pricing.tree import ScenarioTree
from ato_pricing.vector_ldr import free_relaxation, project_e, train_e, train_sd
from ato_pricing.vector_rule import FeatureScales, VectorRule
from ato_pricing.vector_verify import verify_vector
from fixtures import FIXTURES, atom, one_product
from ato_pricing.uncertainty import FiniteProcess


class VectorLPTests(unittest.TestCase):
    def assert_lp(self, fit, expected):
        self.assertEqual((fit.integer_variables, fit.binary_variables), (0, 0))
        report = fit.solution.report
        self.assertEqual(report.status_code, 1)
        self.assertTrue(report.optimal)
        self.assertAlmostEqual(report.objective, expected)
        self.assertAlmostEqual(report.best_bound, expected)
        self.assertTrue(fit.verification.passed)

    def test_fractional_weights_and_projection_are_different_problems(self):
        instance = one_product(1, 3, prices=(3, 5))
        process = FiniteProcess((atom(),))
        tree = ScenarioTree(1, process.outcomes)
        fit = train_e(instance, tree)
        self.assert_lp(fit, 11)
        (decision,) = fit.solution.decisions.pre.values()
        self.assertAlmostEqual(decision.price_weights[0][0], .5)
        self.assertAlmostEqual(decision.price_weights[0][1], .5)
        ledger, = fit.verification.physical.ledger.values()
        self.assertIsNone(ledger.prices)
        self.assertAlmostEqual(ledger.revenue, 11)
        rule = VectorRule.from_dict(json.loads(json.dumps(asdict(fit.rule))))
        projected, picks = project_e(instance, tree, rule)
        self.assert_lp(projected, 9)
        self.assertEqual(picks["n0"].prices, (3,))
        self.assertEqual(picks["n0"].tied, (True,))
        self.assertEqual(rule, fit.rule)
        with build_model(instance, tree) as model:
            self.assertAlmostEqual(solve(model).report.objective, 10)
        self.assert_lp(free_relaxation(instance, tree), 11)

    def test_blocks_keep_own_availability_and_e_embedding(self):
        instance = one_product(3, 0, holding=.5, pipeline=(Receipt(1, 0, 1),))
        process = FiniteProcess((atom(-2), atom(-2), atom()))
        tree = ScenarioTree(3, process.outcomes)
        fit = train_e(instance, tree, scales=FeatureScales(2, (3,), (2,), (4,)))
        # Retain the prepaid component, order one extra at t=2, sell two at t=3.
        self.assert_lp(fit, 7)
        alt = train_sd(instance, tree, fit)
        self.assertEqual([step.block for step in alt.steps], ["A", "B"])
        self.assertEqual(alt.stop_reason, "stagnation")
        for step in alt.steps:
            self.assertTrue(step.accepted and step.input_check.passed)
            self.assertLessEqual(step.fixed_residual, 1e-7)
            self.assert_lp(step.result, 7)
            self.assertGreaterEqual(step.result.solution.report.objective + 1e-7, step.input_objective)
        step_a, step_b = alt.steps
        self.assertEqual(step_a.result.rule, step_a.result.rule.with_zero_inventory_coefficients())
        for key in fit.availability:
            self.assertAlmostEqual(step_a.result.availability[key][0], step_b.result.availability[key][0])
        self.assertEqual([alt.best.availability[n.id][0] for n in tree.pre], [1, 1, 2])
        self.assertEqual(alt.initial.rule.select(2, tree.pre[1].history, (1,)).weights,
                         fit.rule.select(2, tree.pre[1].history).weights)
        self.assertEqual(alt.best.rule.scales, fit.rule.scales)
        with self.assertRaises(ValueError):
            project_e(instance, tree, alt.best.rule)

    def test_independent_replay_shows_charges_and_rejects_bad_state_and_coefficients(self):
        fixture = FIXTURES["fractional_lead"]
        instance, tree = fixture.instance, fixture.tree()
        fit = train_e(instance, tree)
        self.assert_lp(fit, 3)
        check = fit.verification.physical
        self.assertAlmostEqual(sum(row.probability * row.revenue for row in check.ledger.values()), 6)
        self.assertAlmostEqual(sum(row.probability * row.purchases for row in check.ledger.values()), 3)
        corrupted = dict(fit.availability, n0=(1,))
        bad = verify_vector(instance, tree, fit.solution.decisions, 3, corrupted, fit.rule)
        self.assertFalse(bad.passed)
        self.assertAlmostEqual(bad.availability_residual, 1)
        first = fit.rule.coefficients[0][0][0]
        wrong = replace(fit.rule, coefficients=(((replace(first, alpha=first.alpha + 1),),),
                                                fit.rule.coefficients[1]))
        bad = verify_vector(instance, tree, fit.solution.decisions, 3, fit.availability, wrong)
        self.assertFalse(bad.passed)
        self.assertAlmostEqual(bad.affine_residual, 1)
