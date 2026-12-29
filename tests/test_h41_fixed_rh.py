"""Fixed-window information, certificates, deadlines and physical replay."""

from dataclasses import replace
from math import prod
import unittest
from unittest.mock import patch

from ato_pricing.baseline import SolveOptions, SolveResult, build_model, solve
from ato_pricing.data import Instance, Product, Receipt, Shock
from ato_pricing.rel_eval import evaluate_rel_eval
from ato_pricing.rh_fixed import (DeadlineExceeded, FixedRH, METHODS, PhaseBudget, Protocol, balanced_branching,
                                  planning_window)
from ato_pricing.simulation import PreAction, PreState, simulate
from ato_pricing.solution import FormulationKind, encode_pre_action
from ato_pricing.uncertainty import IIDProcess
from ato_pricing.verify import verify, verify_trajectory

OPTIONS = SolveOptions(time_limit=10, threads=1)


def fixture(n):
    instance = Instance(n, ((1,),), (Product(8, 1, (3, 5)),), (1,), (.2,), (4,))
    law = IIDProcess((.8, 1.2), ((0, .5),), (((1, .6), (2, .4)),))
    return instance, law


NORMAL = Shock(1, (0,), (2,))
HIGH = Shock(1, (4,), (1,))
LOW = Shock(1, (-20,), (1,))


class FixedRHTests(unittest.TestCase):
    def test_branching_and_full_windows_with_equal_exogenous_trees(self):
        instance, law = fixture(5)
        for period in range(1, instance.horizon + 1):
            state = PreState(period, (3,), (1,), (4,), (Receipt(period + 2, 0, 4),),
                             (NORMAL,) * (period - 1), 1e-7)
            for observed in (None, NORMAL):
                protocol = Protocol(4, instance.horizon, 64, 10)
                window, tree, meta = planning_window(instance, protocol, law, 567, state, observed)
                _, same_tree, same_meta = planning_window(instance, protocol, law, 567,
                                                         replace(state, available=(99,)), observed)
                self.assertEqual(tree.horizon, 4)
                self.assertEqual(meta.leaves, 64)
                self.assertEqual(meta.tree_hash, same_meta.tree_hash)
                self.assertEqual(tree, same_tree)
                self.assertEqual(window.initial_inventory, (4,))
                self.assertEqual(window.initial_pipeline, (Receipt(3, 0, 4),))
                if observed:
                    self.assertEqual(meta.post_by_stage[0], 1)
                    self.assertEqual(tree.post[0].shock, NORMAL)
        self.assertEqual(prod(balanced_branching(4, 90)), 90)
        self.assertEqual(Protocol(8, 30, 64, 2).pre_branching, (2, 2, 2, 2, 2, 2, 1, 1))
        self.assertEqual(Protocol(1, 5, 64, 2).post_branching, (1,))
        with self.assertRaises(ValueError):
            Protocol(4, 1, 64, 2, post_branching=(2, 2, 4, 4))
        with self.assertRaises(ValueError):
            Protocol(4, 1, 64, 2, implementation_periods=2)

    def test_causality_and_cross_method_hashes(self):
        instance, law = fixture(3)
        paths = ((NORMAL, LOW, NORMAL), (NORMAL, HIGH, LOW), (NORMAL, HIGH, HIGH))
        by_method = {}
        for method in METHODS:
            runs, logs = [], []
            for path in paths:
                policy = FixedRH(method, Protocol(2, 3, 4, 10), law, 99)
                result = simulate(instance, path, policy)
                self.assertTrue(verify_trajectory(instance, result).passed)
                runs.append(result)
                logs.append(policy.log)
                self.assertTrue(all(r.horizon == 2 and r.tree.leaves == 4 and not r.fallback for r in policy.log))
                self.assertEqual(policy.log[-1].window_end, 4)
            self.assertEqual(runs[0].periods[0], runs[1].periods[0])
            self.assertEqual(runs[0].periods[1].state.action, runs[1].periods[1].state.action)
            self.assertEqual(logs[0][2].tree.tree_hash, logs[1][2].tree.tree_hash)
            self.assertNotEqual(logs[0][3].tree.tree_hash, logs[1][3].tree.tree_hash)
            self.assertEqual(runs[0].periods[1].sales, (0.,))
            self.assertGreater(runs[1].periods[1].sales[0], 0.)
            self.assertEqual(runs[1].periods[:2], runs[2].periods[:2])
            self.assertEqual([r.tree for r in logs[1][:4]], [r.tree for r in logs[2][:4]])
            by_method[method] = [r.tree for r in logs[1]]
        self.assertEqual(by_method["MS-RH"], by_method["TS-RH"])
        self.assertEqual(by_method["MS-RH"], by_method["REL-EVAL-RH"])

    def test_certificates_and_embedding_ts_into_ms_pre_and_post(self):
        instance, law = fixture(3)
        before = PreState(2, (4,), (0,), (4,), (Receipt(3, 0, 1),), (NORMAL,), 1e-7)
        for observed in (None, HIGH):
            with self.subTest(observed=observed):
                window, tree, _ = planning_window(instance, Protocol(3, 3, 8, 10), law, 101, before, observed)
                commitment = None if observed is None else PreAction((3,), (1.25,))
                fixed = None if commitment is None else encode_pre_action(window, commitment)
                with build_model(window, tree, kind=FormulationKind.TS_COMMIT, fixed_root=fixed) as ts:
                    # Same future price/order variables across all histories of each period.
                    stage_two = [n.id for n in tree.pre if n.period == (3 if observed else 2)]
                    self.assertGreater(len(stage_two), 1)
                    self.assertIs(ts.orders[stage_two[0]], ts.orders[stage_two[1]])
                    self.assertIs(ts.price_weights[stage_two[0]], ts.price_weights[stage_two[1]])
                    ts_result = solve(ts, OPTIONS)
                with build_model(window, tree, fixed_root=fixed) as ms:
                    ms_result = solve(ms, OPTIONS)
                    for key, row in ts_result.decisions.pre.items():
                        for var, value in zip(ms.orders[key], row.orders, strict=True):
                            ms.model.add_constraint(var == value)
                        for variables, values in zip(ms.price_weights[key], row.price_weights, strict=True):
                            for var, value in zip(variables, values, strict=True):
                                ms.model.add_constraint(var == value)
                    for key, row in ts_result.decisions.post.items():
                        for variables, values in ((ms.sales[key], row.sales), (ms.inventory[key], row.inventory),
                                                  *zip(ms.sales_by_price[key], row.sales_by_price, strict=True)):
                            for var, value in zip(variables, values, strict=True):
                                ms.model.add_constraint(var == value)
                    embedded = solve(ms, OPTIONS)
                self.assertTrue(all(r.report.optimal for r in (ms_result, ts_result, embedded)))
                self.assertGreaterEqual(ms_result.report.objective + 1e-7, ts_result.report.objective)
                self.assertAlmostEqual(embedded.report.objective, ts_result.report.objective)
                self.assertTrue(verify(window, tree, ts_result.decisions, ts_result.report.objective).passed)

                rel = evaluate_rel_eval(window, tree, OPTIONS, commitment=commitment)
                self.assertTrue(rel.relaxation.attempt.report.optimal and rel.operations.attempt.report.optimal)
                self.assertGreaterEqual(rel.upper_bound + 1e-7, ms_result.report.objective)
                self.assertGreaterEqual(ms_result.report.objective + 1e-7, rel.discrete_profit)
                self.assertAlmostEqual(rel.discrete_profit, rel.operations.verification.recomputed_objective)
                if commitment:
                    self.assertEqual(rel.operations.decisions.pre[tree.pre[0].id], fixed)
                self.assertEqual(rel.operations.attempt.report.binary_variables, 0)

    def test_post_planned_sales_respond_to_observed_hazard_at_horizon_one(self):
        instance, law = fixture(1)
        policy = FixedRH("REL-EVAL-RH", Protocol(1, 1, 4, 10), law, 234)
        result = simulate(instance, (NORMAL,), policy)
        self.assertTrue(verify_trajectory(instance, result).passed)
        self.assertEqual([r.tree.leaves for r in policy.log], [4, 1])
        self.assertEqual([a.model for a in policy.log[1].attempts], ["fixed-price-LP"])

    def test_budget_fallback_and_cplex_limits(self):
        instance, law = fixture(1)
        protocol = Protocol(2, 1, 4, 2)
        policy = FixedRH("REL-EVAL-RH", protocol, law, 33)
        simulate(instance, (NORMAL,), policy)
        for phase in policy.log:
            self.assertEqual(len(phase.attempts), 2)
            first, second = [a.report for a in phase.attempts]
            self.assertLess(first.options.time_limit, .9 * protocol.seconds)
            self.assertLess(second.options.time_limit, protocol.seconds - first.wall_seconds)
            self.assertEqual(first.options.threads, 1)
            self.assertGreater(phase.construction_seconds, 0)
            self.assertGreater(phase.verification_seconds, 0)
            self.assertFalse(phase.fallback)
        deadline = PhaseBudget(.25)
        with patch("ato_pricing.rh_fixed.perf_counter", return_value=deadline.start + .30):
            with self.assertRaises(DeadlineExceeded):
                deadline.require_time()
        for method in METHODS:
            with patch("ato_pricing.rh_fixed.solve", side_effect=DeadlineExceeded("test deadline")):
                policy = FixedRH(method, protocol, law, 33)
                run = simulate(instance, (NORMAL,), policy)
            self.assertTrue(verify_trajectory(instance, run).passed)
            self.assertTrue(all(rec.fallback and rec.outcome == "budget_exhausted" for rec in policy.log))
            self.assertEqual(run.periods[0].state.action, PreAction((3,), (0,)))
            self.assertEqual(run.periods[0].sales, (0,))

    def test_experimental_budget_is_common_to_all_methods(self):
        instance, law = fixture(1)
        for seconds in (900, 1800):
            for method in METHODS:
                with self.subTest(seconds=seconds, method=method):
                    policy = FixedRH(method, Protocol(2, 1, 4, seconds), law, 334)
                    self.assertTrue(verify_trajectory(instance, simulate(instance, (NORMAL,), policy)).passed)
                    for phase in policy.log:
                        self.assertEqual(phase.budget_seconds, seconds)
                        self.assertFalse(phase.fallback)
                        limits = [attempt.report.options.time_limit for attempt in phase.attempts]
                        self.assertTrue(all(.75 * seconds < limit < seconds for limit in limits))
                        if method == "REL-EVAL-RH":
                            self.assertEqual(len(limits), 2)
                            self.assertLess(limits[0], .9 * seconds)
                            self.assertGreater(limits[1], .9 * seconds)

    def test_solver_time_limit_distinguishes_incumbent_and_bound(self):
        instance, law = fixture(1)
        protocol = Protocol(1, 1, 4, 5)
        for has_incumbent in (True, False):
            with self.subTest(has_incumbent=has_incumbent):
                def limited(*args, **kwargs):
                    result = solve(*args, **kwargs)
                    report = replace(result.report, status="time limit exceeded",
                                     status_code=107 if has_incumbent else 108, optimal=False,
                                     has_incumbent=has_incumbent,
                                     objective=result.report.objective if has_incumbent else None)
                    return SolveResult(report, result.decisions if has_incumbent else None)
                with patch("ato_pricing.rh_fixed.solve", side_effect=limited):
                    policy = FixedRH("MS-RH", protocol, law, 334)
                    run = simulate(instance, (NORMAL,), policy)
                self.assertTrue(verify_trajectory(instance, run).passed)
                for phase in policy.log:
                    report = phase.attempts[0].report
                    self.assertFalse(report.optimal)
                    self.assertIsNotNone(report.best_bound)
                    self.assertEqual(phase.fallback, not has_incumbent)
                    self.assertEqual(phase.outcome, "feasible_incumbent" if has_incumbent
                                     else "time_limit_no_incumbent")

    def test_simulation_endpoint_does_not_change_certified_prefix(self):
        instance, law = fixture(4)
        path = (NORMAL, HIGH, LOW, NORMAL)
        for method in METHODS:
            long = FixedRH(method, Protocol(2, 4, 4, 8), law, 332)
            short = FixedRH(method, Protocol(2, 2, 4, 8), law, 332)
            long_result = simulate(instance, path, long)
            short_result = simulate(replace(instance, horizon=2), path[:2], short)
            self.assertTrue(all(not phase.fallback and all(attempt.report.optimal for attempt in phase.attempts)
                                for phase in long.log + short.log))
            self.assertEqual(short_result.periods, long_result.periods[:2])
            self.assertEqual([r.tree for r in short.log], [r.tree for r in long.log[:4]])
            self.assertEqual(short.log[-1].window_end, 3)

    def test_receipt_reindexing_and_pipeline_after_simulation_endpoint(self):
        base, law = fixture(3)
        instance = replace(base, initial_inventory=(1,), initial_pipeline=(Receipt(2, 0, 1), Receipt(6, 0, 7)))
        protocol = Protocol(4, 3, 4, 5)

        class Scripted:
            def pre_decision(self, instance, state):
                window, _, _ = planning_window(instance, protocol, law, 322, state)
                assert window.initial_inventory == state.available
                expected = {1: (Receipt(2, 0, 1), Receipt(6, 0, 7)),
                            2: (Receipt(2, 0, 2), Receipt(5, 0, 7)),
                            3: (Receipt(4, 0, 7),)}
                assert window.initial_pipeline == expected[state.period]
                return PreAction((3,), ((2, 0, 4)[state.period - 1],))

            def post_decision(self, instance, state):
                return state.before.available

        run = simulate(instance, (NORMAL,) * 3, Scripted())
        self.assertTrue(verify_trajectory(instance, run).passed)
        self.assertEqual([row.state.before.receipts for row in run.periods], [(0,), (1,), (2,)])
        self.assertEqual(run.periods[-1].state.pending, (Receipt(5, 0, 4), Receipt(6, 0, 7)))
        self.assertEqual(run.profit, 6)
        self.assertEqual([row.lost_sales for row in run.periods], [(4,), (4,), (3,)])
        self.assertEqual([row.ending_inventory for row in run.periods], [(0,), (0,), (0,)])
