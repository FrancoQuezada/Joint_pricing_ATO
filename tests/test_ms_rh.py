import unittest
from dataclasses import replace
from math import fsum
from unittest.mock import patch

from ato_pricing.baseline import SolveResult, build_model, solve
from ato_pricing.data import Receipt, Shock
from ato_pricing.ms_rh import MSRollingHorizon, _optimize
from ato_pricing.simulation import PostState, PreAction, PreState, simulate
from ato_pricing.tree import ScenarioTree
from ato_pricing.uncertainty import FiniteProcess
from ato_pricing.verify import verify_trajectory
from fixtures import atom, one_product


class RollingHorizonTests(unittest.TestCase):
    def assert_optimal(self, policy, horizon):
        self.assertEqual([(r.period, r.phase, r.horizon) for r in policy.planning_log],
                         [(t, phase, horizon - t + 1) for t in range(1, horizon + 1)
                          for phase in ("pre", "post")])
        self.assertTrue(all(r.outcome == "optimal" and not r.used_fallback
                            for r in policy.planning_log))

    def test_pre_and_post_are_causal_under_common_planning_randomness(self):
        instance = one_product(3, 2, a=8, prices=(4, 6), cost=3, holding=.2)
        usual, high, low = (Shock(1, (delta,), (1,)) for delta in (0, 2, -1))
        # Planning demands vary at price 4. At price 6 both atoms require two units.
        planning_law = ((Shock(.75, (.5,), (1,)), .5), (Shock(1.25, (-.5,), (1,)), .5))
        process = FiniteProcess((planning_law,) * 3)

        def run(path):
            policy = MSRollingHorizon(process=process, branching=(2, 2, 2), planning_seed=55)
            result = simulate(instance, path, policy)
            self.assert_optimal(policy, 3)
            return result.periods[1]

        reference = run((usual, usual, usual))
        changed_current = run((usual, high, low))
        changed_future = run((usual, usual, high))
        self.assertEqual(len(reference.state.before.history), 1)
        self.assertEqual(reference.state.before, changed_current.state.before)
        self.assertEqual(reference.state.action, changed_current.state.action)
        self.assertEqual(reference.state.action.prices, (6,))
        self.assertAlmostEqual(reference.state.action.orders[0], 2)
        self.assertEqual(reference.state, changed_future.state)
        self.assertEqual(reference.sales, changed_future.sales)
        self.assertAlmostEqual(reference.sales[0], 2)

    def test_deterministic_equivalence_with_crossing_orders_and_initial_receipts(self):
        instance = one_product(4, 0, a=9, holding=1,
                               pipeline=(Receipt(1, 0, 1), Receipt(5, 0, 3)))
        process = FiniteProcess((atom(-3, lead=3), atom(-4), atom(-2, lead=2), atom()))
        tree = ScenarioTree(4, process.outcomes)
        with build_model(instance, tree) as formulation:
            baseline = solve(formulation)
        self.assertTrue(baseline.report.optimal)
        policy = MSRollingHorizon(outcomes=process.outcomes, planning_seed=55)
        run = simulate(instance, tree.post[-1].history, policy)
        self.assert_optimal(policy, 4)
        self.assertAlmostEqual(baseline.report.objective, 23)
        self.assertAlmostEqual(run.profit, baseline.report.objective)
        self.assertTrue(verify_trajectory(instance, run).passed)
        for row, order, arrival, sale in zip(run.periods, (4, 2, 0, 0), (1, 0, 2, 4), (1, 0, 2, 4)):
            self.assertAlmostEqual(row.state.action.orders[0], order)
            self.assertAlmostEqual(row.state.before.receipts[0], arrival)
            self.assertAlmostEqual(row.sales[0], sale)
        final, = run.periods[-1].state.pending
        self.assertEqual(final, Receipt(5, 0, 3))

    def test_exact_conditional_law_matches_ms_tree_expected_value(self):
        instance = one_product(3, 0)
        first_a = Shock(1, (-2,), (3,))
        first_b = Shock(1, (-3,), (3,))
        middle = Shock(1, (-2,), (1,))
        high = Shock(1, (0,), (1,))

        def outcomes(history):
            if not history:
                return ((first_a, .8), (first_b, .2))
            if len(history) == 1:
                return ((middle, 1),)
            assert history[1] == middle and len(history) == 2
            q = .75 if history[0] == first_a else .25
            return ((high, q), (middle, 1 - q))

        tree = ScenarioTree(3, outcomes)
        with build_model(instance, tree) as formulation:
            baseline = solve(formulation)
        self.assertTrue(baseline.report.optimal)
        weighted = []
        for leaf in tree.post:
            if leaf.period == 3:
                policy = MSRollingHorizon(outcomes=outcomes, planning_seed=55)
                run = simulate(instance, leaf.history, policy)
                self.assert_optimal(policy, 3)
                self.assertTrue(verify_trajectory(instance, run).passed)
                expected_order = 2 if leaf.history[0] == first_a else 0
                self.assertAlmostEqual(run.periods[1].state.action.orders[0], expected_order)
                weighted.append(leaf.probability * run.profit)
        self.assertAlmostEqual(baseline.report.objective, 2.8)
        self.assertAlmostEqual(fsum(weighted), baseline.report.objective)

    def test_v03_post_allocation_saves_inventory_for_future(self):
        instance = one_product(2, 1, a=11, prices=(4, 10))
        present = Shock(1/7, (0,), (2,))
        low, high = (Shock(1, (delta,), (2,)) for delta in (-7, 0))
        process = FiniteProcess((((present, 1),), ((low, .5), (high, .5))))
        policy = MSRollingHorizon(outcomes=process.outcomes, planning_seed=55)
        state = PostState(PreState(1, (1,), (0,), (1,), (), (), 1e-7),
                          PreAction((4,), (0,)), present, (1,), ())
        decision, = policy.post_decision(instance, state)
        self.assertAlmostEqual(decision, 0)
        record, = policy.planning_log
        self.assertEqual(record.outcome, "optimal")
        self.assertAlmostEqual(record.solver.objective, 5)

    def test_fallback_keeps_irrevocable_purchase_and_reports_failures(self):
        from docplex.mp.utils import DOcplexException

        instance = one_product(2, 0, prices=(3, 5), holding=1)
        process = FiniteProcess((atom(-2), atom()))
        paths = ((Shock(1, (-2,), (1,)), Shock(1, (delta,), (1,))) for delta in (0, 1))

        def run(path):
            policy = MSRollingHorizon(outcomes=process.outcomes, planning_seed=55)

            def inject_failure(window, tree, options, fixed):
                if window.horizon == 1 and fixed is None:
                    with patch("ato_pricing.ms_rh.solve", side_effect=DOcplexException("injected")):
                        return _optimize(window, tree, options, fixed)
                solved = _optimize(window, tree, options, fixed)
                if fixed is None:
                    return SolveResult(replace(solved.report, status="time limit exceeded",
                                               status_code=107, optimal=False), solved.decisions)
                status, code = ("time limit exceeded, no integer solution", 108) if window.horizon == 2 else (
                    "integer infeasible", 103)
                return SolveResult(replace(solved.report, status=status, status_code=code,
                                           optimal=False, has_incumbent=False, objective=None,
                                           best_bound=None, relative_gap=None), None)

            with patch("ato_pricing.ms_rh._optimize", side_effect=inject_failure):
                result = simulate(instance, path, policy)
            self.assertTrue(verify_trajectory(instance, result).passed)
            self.assertEqual([r.outcome for r in policy.planning_log],
                             ["feasible_incumbent", "time_limit_no_incumbent", "solver_error", "infeasible"])
            self.assertEqual([r.used_fallback for r in policy.planning_log], [False, True, True, True])
            self.assertEqual(policy.planning_log[2].error, "injected")
            return result

        for result in map(run, paths):
            first, final = result.periods
            self.assertEqual(first.state.action.orders, (2,))
            self.assertEqual(first.state.pending, (Receipt(2, 0, 2),))
            self.assertEqual(final.state.action, PreAction((3,), (0,)))
            self.assertEqual((final.state.before.receipts, final.sales), ((2,), (0,)))
            self.assertEqual(result.profit, -6)
