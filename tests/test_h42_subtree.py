"""Conditioning, physical LP recourse and H4.2 information contracts."""

from dataclasses import replace
from math import fsum, sqrt
import unittest
from unittest.mock import patch

from ato_pricing.baseline import SolveOptions, build_model, solve
from ato_pricing.data import Instance, Product, Receipt, Shock
from ato_pricing.rel_eval import evaluate_rel_eval
from ato_pricing.rh_fixed import DeadlineExceeded, METHODS, PhaseBudget, Protocol
from ato_pricing.rh_subtree import (ShockMetric, SubtreeRH, adjusted_sales, build_operations, condition_tree,
                                   fixed_schedule, nearest_child, solve_operations, verify_operations)
from ato_pricing.simulation import PostState, PreAction, PreState, simulate
from ato_pricing.solution import Decisions, FormulationKind, PreDecision, decode_pre_action
from ato_pricing.tree import ScenarioTree
from ato_pricing.uncertainty import IIDProcess
from ato_pricing.verify import verify, verify_trajectory

OPTIONS = SolveOptions(time_limit=900, threads=1)
MS, TS = FormulationKind.MS_TREE, FormulationKind.TS_COMMIT
A = Shock(.9, (0,), (2,))
B = Shock(1.1, (0,), (2,))
C = Shock(1., (1,), (1,))
D = Shock(1., (-1,), (1,))
NORMAL = Shock(1., (0,), (1,))
HIGH = Shock(1., (3,), (1,))
LOW = Shock(1., (-20,), (1,))


def law():
    return IIDProcess((.8, 1.2), ((0, 2),), (((1, .75), (2, .25)),))


def instance(horizon, inventory=2., pipeline=()):
    return Instance(horizon, ((1,),), (Product(8., 1., (3., 5.)),), (1.,), (.2,), (inventory,), pipeline)


def operate(window, conditioned, commitment, schedule, kind):
    budget = PhaseBudget(900)
    return solve_operations(window, conditioned.tree, schedule, commitment, kind, budget, OPTIONS)


def restricted_plan(window, conditioned, plan, kind):
    tree = conditioned.tree
    pre = {key: plan.pre[old] for key, old in conditioned.original_pre.items()}
    post = {key: plan.post[old] for key, old in conditioned.original_post.items()}
    objective = fsum(
        n.probability * (fsum(y * price for row, product in zip(post[n.id].sales_by_price, window.products)
                             for y, price in zip(row, product.prices))
                         - fsum(v * cost for v, cost in zip(post[n.id].inventory, window.holding_cost)))
        for n in tree.post
    ) - fsum(n.probability * fsum(x * cost for x, cost in zip(pre[n.id].orders, window.purchase_cost))
             for n in tree.pre)
    check = verify(window, tree, Decisions(pre, post), objective, kind=kind)
    return objective, check


class SubtreeTests(unittest.TestCase):
    def test_scales_weights_and_ties(self):
        metric = ShockMetric.from_iid(law())
        self.assertAlmostEqual(metric.epsilon, .4 / sqrt(12))
        self.assertEqual(metric.delta, (2.,))
        self.assertAlmostEqual(metric.lead[0], sqrt(.1875))
        self.assertAlmostEqual(metric.squared(Shock(1.1, (2,), (1,)), B), 1. + 1/.1875)
        deterministic = IIDProcess((1, 1), ((0, 0),), (((1, 1),),))
        tree = ScenarioTree.from_paths(1, (((A,), .3), ((B,), .7)))
        tied, distance = nearest_child(tree, NORMAL, ShockMetric.from_iid(deterministic))
        self.assertEqual(tied, tree.post[0])
        self.assertEqual(distance, 0.)
        choice, _ = nearest_child(tree, B, metric)
        self.assertEqual(choice, tree.post[1])
        self.assertEqual(nearest_child(tree, B, ShockMetric.from_iid(law(), (0., 1., 1.)))[0], tree.post[0])

    def test_pruning_reindexes_and_preserves_conditional_probabilities(self):
        source = ScenarioTree.from_paths(3, (((A, NORMAL, LOW), .3), ((B, C, LOW), .2), ((B, D, HIGH), .5)))
        observed = replace(B, delta=(.01,))
        new = condition_tree(source, observed, ShockMetric.from_iid(law()))
        self.assertEqual(new.tree.horizon, source.horizon)
        self.assertEqual(new.original_post["m0"], source.post[1].id)
        self.assertEqual(new.original_pre[new.tree.pre[1].id], source.pre[2].id)
        self.assertEqual(new.tree.post[0].shock, observed)
        self.assertEqual(new.tree.post[0].probability, 1.)
        leaves = [node for node in new.tree.post if node.period == 3]
        self.assertEqual(len(leaves), 2)
        self.assertAlmostEqual(fsum(n.probability for n in leaves), 1.)
        self.assertAlmostEqual(leaves[0].probability, .2/.7)
        old = {n.id: n for n in source.post}
        self.assertEqual([n.history[1:] for n in leaves], [old[new.original_post[n.id]].history[1:] for n in leaves])

        window = instance(3)
        decisions = Decisions({n.id: PreDecision((0.,), ((0., 1.) if n.previous else (1., 0.),))
                               for n in source.pre}, {})
        # Distinguish the old first-stage-2 node from the retained node that receives its identifier.
        decisions.pre[source.pre[1].id] = PreDecision((0.,), ((1., 0.),))
        prices = fixed_schedule(window, new, decisions, PreAction((3.,), (0.,)), 1e-7)
        self.assertEqual(prices[new.tree.pre[1].id], (5.,))
        self.assertEqual(prices[new.tree.pre[0].id], (3.,))
        with build_operations(window, new.tree, prices, PreAction((3.,), (0.,)), TS) as form:
            stage_three = [n.id for n in new.tree.pre if n.period == 3]
            self.assertEqual(len(stage_three), 2)
            self.assertIs(form.orders[stage_three[0]], form.orders[stage_three[1]])
            self.assertIsNot(form.orders[new.tree.pre[0].id], form.orders[new.tree.pre[1].id])

    def test_operational_lp_recomputes_demand_leads_and_pipeline(self):
        window = instance(3, 1., (Receipt(2, 0, .5),))
        tree = ScenarioTree.from_paths(3, (((B, NORMAL, NORMAL), 1.),))
        observed = Shock(1., (-2.,), (1,))
        c = condition_tree(tree, observed, ShockMetric.from_iid(law()))
        action = PreAction((5.,), (2.,))
        prices = {n.id: action.prices for n in c.tree.pre}
        for kind in (MS, TS):
            with self.subTest(kind=kind):
                decisions, attempt = operate(window, c, action, prices, kind)
                self.assertTrue(attempt.report.optimal)
                self.assertEqual(attempt.cplex_problem_type, "LP")
                self.assertEqual(attempt.report.binary_variables, 0)
                self.assertEqual(attempt.report.integer_variables, 0)
                self.assertEqual(attempt.quadratic_constraints, 0)
                self.assertFalse(attempt.quadratic_objective)
                check = verify_operations(window, c.tree, decisions, attempt.report.objective, prices, action, kind)
                self.assertTrue(check.passed)
                self.assertEqual(check.ledger["m0"].demand, (1.,))
                self.assertEqual(check.ledger["m0"].sales, (1.,))
                self.assertEqual(check.ledger["m1"].receipts, (2.5,))
                self.assertAlmostEqual(check.ledger["m2"].receipts[0], decisions.pre["n1"].orders[0])
                self.assertEqual(decisions.pre["n0"].orders, (2.,))
        with build_operations(window, c.tree, prices, action, TS) as form:
            self.assertTrue(all(not row for row in form.price_weights.values()))
            self.assertTrue(all(not row for row in form.sales_by_price.values()))

    def test_exact_matching_ms_rel_conditional_objective(self):
        window = instance(3)
        tree = ScenarioTree.from_paths(3, (((A, C, HIGH), .2), ((B, D, LOW), .4), ((B, HIGH, HIGH), .4)))
        metric = ShockMetric.from_iid(law())
        with build_model(window, tree) as form:
            ms = solve(form, OPTIONS)
        rel = evaluate_rel_eval(window, tree, OPTIONS)
        self.assertTrue(ms.report.optimal and rel.operations.attempt.report.optimal)
        for plan in (ms.decisions, rel.operations.decisions):
            action = decode_pre_action(window, plan.pre["n0"], 1e-7)
            for observed in (A, B):
                c = condition_tree(tree, observed, metric)
                schedule = fixed_schedule(window, c, plan, action, 1e-7)
                original, check = restricted_plan(window, c, plan, MS)
                self.assertTrue(check.passed)
                _, attempt = operate(window, c, action, schedule, MS)
                self.assertTrue(attempt.report.optimal)
                self.assertAlmostEqual(attempt.verified_objective, original)

    def test_ts_exact_matching_feasibility_and_conditional_gain(self):
        window = replace(instance(3, 0.), products=(Product(8., 1., (5.,)),))
        common = Shock(1., (0.,), (1,))
        high_root, low_root = Shock(.9, (0.,), (3,)), Shock(1.1, (0.,), (3,))
        tree = ScenarioTree.from_paths(3, (((high_root, common, HIGH), .1), ((low_root, common, LOW), .9)))
        with build_model(window, tree, kind=TS) as ts:
            original = solve(ts, OPTIONS)
        self.assertTrue(original.report.optimal)
        plan = original.decisions
        action = decode_pre_action(window, plan.pre["n0"], 1e-7)
        for observed, strict in ((high_root, True), (low_root, False)):
            c = condition_tree(tree, observed, ShockMetric.from_iid(law()))
            schedule = fixed_schedule(window, c, plan, action, 1e-7)
            value, check = restricted_plan(window, c, plan, TS)
            self.assertTrue(check.passed)
            _, attempt = operate(window, c, action, schedule, TS)
            self.assertTrue(attempt.report.optimal)
            if strict:
                self.assertGreater(attempt.verified_objective, value + 1e-6)
            else:
                self.assertAlmostEqual(attempt.verified_objective, value)

    def test_common_subtree_causal_replay_and_fallback(self):
        economic = instance(3)
        process = law()
        protocol = Protocol(3, 3, 8, 900)
        tree_logs = {}
        for method in METHODS:
            policies, runs = [], []
            for realized in ((NORMAL, C, HIGH), (NORMAL, C, LOW)):
                policy = SubtreeRH(method, protocol, process, 531)
                run = simulate(economic, realized, policy)
                self.assertTrue(verify_trajectory(economic, run).passed)
                for pre, post in zip(policy.log[::2], policy.log[1::2], strict=True):
                    self.assertEqual(pre.tree.leaves, 8)
                    self.assertEqual(post.original_leaves, 8)
                    self.assertEqual(post.conditioned_leaves, 4)
                    self.assertEqual(post.horizon, 3)
                    self.assertEqual(post.window_end, pre.period + 2)
                    self.assertEqual(len(post.attempts), 1)
                    self.assertFalse(post.fallback)
                policies.append(policy)
                runs.append(run)
            self.assertEqual(runs[0].periods[:2], runs[1].periods[:2])
            self.assertEqual(runs[0].periods[2].state.action, runs[1].periods[2].state.action)
            tree_logs[method] = [(r.original_tree_hash, r.conditioned_tree_hash, r.selected_id)
                                 for r in policies[0].log[1::2]]
        self.assertEqual(tree_logs["MS-RH"], tree_logs["TS-RH"])
        self.assertEqual(tree_logs["MS-RH"], tree_logs["REL-EVAL-RH"])

        with patch("ato_pricing.rh_subtree.solve", side_effect=DeadlineExceeded("test LP deadline")):
            policy = SubtreeRH("MS-RH", protocol, process, 531)
            run = simulate(economic, (NORMAL, C, HIGH), policy)
        self.assertTrue(verify_trajectory(economic, run).passed)
        self.assertTrue(all(rec.fallback and rec.outcome == "budget_exhausted" for rec in policy.log[1::2]))
        before = PreState(1, (1.,), (0.,), (1.,), (), (), 1e-7)
        state = PostState(before, PreAction((5.,), (0.,)), LOW, (.75,), ())
        self.assertEqual(adjusted_sales(economic, state, (4.,)), (.75,))
        depleted = replace(state, before=replace(before, available=(.25,)))
        self.assertEqual(adjusted_sales(economic, depleted, (4.,)), (.25,))

        with patch("ato_pricing.rh_fixed.solve", side_effect=DeadlineExceeded("test predecision deadline")):
            policy = SubtreeRH("TS-RH", protocol, process, 531)
            prerun = simulate(economic, (NORMAL, C, HIGH), policy)
        self.assertTrue(verify_trajectory(economic, prerun).passed)
        self.assertTrue(all(rec.fallback and rec.outcome == "no_predecision_plan" for rec in policy.log[1::2]))
        self.assertTrue(all(not rec.attempts and rec.conditioned_leaves == 4 for rec in policy.log[1::2]))
