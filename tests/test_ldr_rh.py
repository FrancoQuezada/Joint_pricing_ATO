import unittest
from dataclasses import replace
from unittest.mock import patch

from ato_pricing.ldr_rh import LDRRollingHorizon, verify_ldr_trajectory
from ato_pricing.data import Shock
from ato_pricing.scalar_rule import ScalarCoefficients, ScalarRule
from ato_pricing.simulation import PreState, simulate
from ato_pricing.uncertainty import IIDProcess, indexed_seed
from ato_pricing.vector_rule import FeatureScales, VectorCoefficients, VectorRule
from fixtures import one_product


def rules(instance, state=False):
    catalogs = tuple(x.prices for x in instance.products)
    scales = FeatureScales.unit(instance)
    gamma = (1,) if state else ()
    scalar = ScalarRule(((ScalarCoefficients(3, (), (0,) if state else ()),),
                         (ScalarCoefficients(2, (0, 0, 0), gamma),)), catalogs, scales)
    vector = VectorRule(
        (((VectorCoefficients(1, (), (0,) if state else ()), VectorCoefficients(0, (), (0,) if state else ())),),
         ((VectorCoefficients(1, (0, 0, 0), (-.2,) if state else ()),
           VectorCoefficients(0, (0, 0, 0), (.2,) if state else ())),)),
        catalogs, scales, state,
    )
    return scalar, vector


class LDRRollingTests(unittest.TestCase):
    def setUp(self):
        self.instance = one_product(2, 0, a=8, prices=(3, 6), cost=1)
        self.normal = Shock(1, (0,), (1,))
        self.high = Shock(1, (1,), (1,))
        self.path = (self.normal,) * 2

    def execute(self, rule, path=None, **options):
        policy = LDRRollingHorizon(rule, outcomes=lambda _: ((self.normal, 1),),
                                   planning_seed=10, **options)
        result = simulate(self.instance, self.path if path is None else path, policy)
        self.assertTrue(verify_ldr_trajectory(self.instance, result, rule).passed)
        return result, policy.planning_log

    def test_four_policies_hold_root_price_and_are_causal(self):
        for rule in (*rules(self.instance), *rules(self.instance, state=True)):
            with self.subTest(rule=type(rule).__name__, sd=rule.state_dependent):
                snapshot = rule.coefficients
                run, records = self.execute(rule)
                changed_current, _ = self.execute(rule, (self.high, self.normal))
                changed_future, _ = self.execute(rule, (self.normal, self.high))
                self.assertEqual(changed_current.periods[0].state.action, run.periods[0].state.action)
                self.assertEqual(changed_future.periods[0], run.periods[0])
                for row, pre, post in zip(run.periods, records[::2], records[1::2]):
                    self.assertEqual(row.state.action.prices, pre.prices)
                    self.assertEqual(pre.prices, post.prices)
                self.assertTrue(all(a.binary_variables == a.integer_variables == 0
                                    for record in records for a in record.attempts))
                self.assertEqual(rule.coefficients, snapshot)

    def test_iteration_cycle_and_budget(self):
        scalar, _ = rules(self.instance, state=True)
        run, records = self.execute(scalar)
        cycle = records[0]
        self.assertEqual((cycle.status, cycle.iterations, cycle.consistent), ("price_cycle", 2, False))
        self.assertTrue(cycle.used_fallback)
        self.assertEqual(run.periods[0].state.action.orders, (2,))
        self.assertEqual(run.periods[1].state.action.prices, (3,))
        limited, history = self.execute(scalar, max_iterations=1)
        self.assertEqual(history[0].status, "iteration_limit")
        self.assertEqual(limited.periods[0].state.action.orders, (5,))
        self.assertEqual(limited.periods[1].state.action.prices, (6,))
        self.assertEqual(run.periods[1].state.before.history, limited.periods[1].state.before.history)
        starved, starved_log = self.execute(scalar, planning_seconds=1e-12)
        self.assertEqual(starved_log[0].status, "budget_exhausted")
        self.assertEqual(starved.periods[0].state.action, replace(run.periods[0].state.action, orders=(0,)))

    def test_zero_gamma_agrees_with_exogenous_and_successful_consistency(self):
        scalar, vector = rules(self.instance)
        embedded_s = replace(scalar, coefficients=tuple(tuple(replace(c, gamma=(0,)) for c in row)
                                                        for row in scalar.coefficients))
        for exogenous, sd in ((scalar, embedded_s), (vector, vector.with_zero_inventory_coefficients())):
            expected, _ = self.execute(exogenous)
            actual, records = self.execute(sd)
            self.assertEqual(expected, actual)
            self.assertTrue(all(record.consistent and not record.used_fallback for record in records))

    def test_relaxed_scalar_and_vector_continuations_keep_discrete_root(self):
        for rule in rules(self.instance, state=True):
            result, records = self.execute(rule, continuation="RH-REL")
            self.assertEqual(records[0].continuation, "relaxed_future")
            self.assertEqual(result.periods[0].state.action.prices, (3,))
            self.assertTrue(records[0].attempts[0].checked)
            self.assertEqual(records[0].attempts[0].binary_variables, 0)

        scalar, _ = rules(self.instance, state=True)
        clipped = Shock(1, (-8,), (1,))
        policy = LDRRollingHorizon(scalar, continuation="RH-REL",
                                   outcomes=lambda _: ((clipped, 1),), planning_seed=10)
        run = simulate(self.instance, (clipped, clipped), policy)
        self.assertTrue(policy.planning_log[0].used_fallback)
        self.assertEqual(policy.planning_log[0].attempts[0].error,
                         "inapplicable_clipped_continuation")
        self.assertTrue(verify_ldr_trajectory(self.instance, run, scalar).passed)
        wrong_rule = replace(scalar, coefficients=((replace(scalar.coefficients[0][0], alpha=6),),
                                                   scalar.coefficients[1]))
        wrong = verify_ldr_trajectory(self.instance, run, wrong_rule)
        self.assertFalse(wrong.passed)
        self.assertEqual(wrong.residuals["frozen_rule_price"], 1.0)

    def test_solver_failure_preserves_frozen_price_and_irrevocable_purchase(self):
        scalar, _ = rules(self.instance)
        from ato_pricing import ldr_rh
        from cplex.exceptions import CplexError

        original = ldr_rh._fit_window
        def fail_post(*args, **kwargs):
            if args[6] is not None:
                raise CplexError("test failure")
            return original(*args, **kwargs)

        with patch("ato_pricing.ldr_rh._fit_window", side_effect=fail_post):
            run, records = self.execute(scalar)
        self.assertEqual([r.status for r in records[1::2]], ["solver_error"] * 2)
        self.assertTrue(all(r.used_fallback for r in records[1::2]))
        self.assertEqual(run.periods[0].state.action.orders, (5,))
        self.assertEqual(run.periods[1].state.before.receipts, (5,))
        self.assertEqual(run.periods[1].sales, (0,))
        self.assertEqual(run.profit, -5)

    def test_absolute_features_and_indexed_planning(self):
        scalar, _ = rules(self.instance)
        rule = replace(scalar, coefficients=(scalar.coefficients[0], (ScalarCoefficients(3, (0, 3, 0)),)))
        run, _ = self.execute(rule, (self.high, self.normal))
        self.assertEqual(run.periods[1].state.action.prices, (6,))
        iid = IIDProcess((.8, 1.2), ((0, 1),), (((1, .7), (2, .3)),))
        policy = LDRRollingHorizon(rule, planning_seed=indexed_seed(55, "trajectory", 1),
                                   process=iid, branching=(2, 2))
        before = PreState(1, (0,), (0,), (0,), (), (), 1e-7)
        pre = policy.planning_window(self.instance, before)[1]
        post = policy.planning_window(self.instance, before, self.normal)[1]
        self.assertEqual(pre, policy.planning_window(self.instance, before)[1])
        self.assertEqual(post, policy.planning_window(self.instance, before, self.normal)[1])
        self.assertNotEqual(pre, post)
        self.assertNotEqual(indexed_seed(55, "trajectory", 1), indexed_seed(55, "trajectory", 2))
