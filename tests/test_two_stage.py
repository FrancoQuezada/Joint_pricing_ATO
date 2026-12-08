import unittest
from dataclasses import FrozenInstanceError, replace
from math import fsum
from unittest.mock import patch

from ato_pricing.baseline import build_model, solve
from ato_pricing.data import Instance, Product, Receipt, Shock
from ato_pricing.ms_rh import MSRollingHorizon, SolverFailure
from ato_pricing.simulation import PreAction, simulate
from ato_pricing.solution import FormulationKind, leaf_event_key
from ato_pricing.tree import ScenarioTree
from ato_pricing.two_stage import CommitmentPlan, TSCommitPolicy, train_ts_commit
from ato_pricing.uncertainty import FiniteProcess
from ato_pricing.verify import verify, verify_trajectory
from fixtures import atom, one_product


def assembly_information_case():
    """V03 with two products at singleton prices and one common component."""
    instance = Instance(
        2, ((1, 1),), (Product(5, 1, (4,)), Product(11, 1, (10,))),
        (2,), (0,), (1,),
    )
    present = Shock(1, (0, -1), (2,))
    low = Shock(1, (-1, -1), (2,))
    high = Shock(1, (-1, 0), (2,))
    process = FiniteProcess((((present, 1),), ((low, .5), (high, .5))))
    return instance, process.outcomes


def price_adaptation_case():
    instance = one_product(2, 3, a=5, prices=(2, 4))
    first_low = Shock(1, (-3,), (2,))
    first_high = Shock(1, (-4,), (2,))
    demand_low = Shock(1, (0,), (2,))
    demand_high = Shock(1, (2,), (2,))

    def outcomes(history):
        if not history:
            return ((first_low, .5), (first_high, .5))
        return (((demand_low if history[0] == first_low else demand_high), 1),)

    return instance, outcomes


class TwoStageTests(unittest.TestCase):
    def compare_models(self, instance, tree, expected):
        results = {}
        for kind, objective in zip(FormulationKind, expected, strict=True):
            with self.subTest(kind=kind):
                with build_model(instance, tree, kind=kind) as formulation:
                    result = solve(formulation)
                self.assertTrue(result.report.optimal)
                self.assertEqual(result.report.relative_gap, 0)
                self.assertAlmostEqual(result.report.objective, objective)
                self.assertAlmostEqual(result.report.best_bound, objective)
                check = verify(instance, tree, result.decisions, result.report.objective, kind=kind)
                self.assertTrue(check.passed, check)
                results[kind] = result
        committed = results[FormulationKind.TS_COMMIT].report.objective
        self.assertGreaterEqual(results[FormulationKind.MS_TREE].report.objective + 1e-7, committed)
        self.assertGreaterEqual(results[FormulationKind.TS_CLAIRVOYANT].report.objective + 1e-7,
                                committed)
        return results

    def test_strict_anticipation_at_a_shared_assembly_node(self):
        instance, outcomes = assembly_information_case()
        tree = ScenarioTree(instance.horizon, outcomes)
        results = self.compare_models(instance, tree, (5, 5, 7))
        causal = results[FormulationKind.TS_COMMIT].decisions
        clairvoyant = results[FormulationKind.TS_CLAIRVOYANT].decisions
        first, low, high = tree.post
        self.assertEqual(set(causal.post), {node.id for node in tree.post})
        self.assertAlmostEqual(causal.post[first.id].sales[0], 0)
        self.assertAlmostEqual(clairvoyant.post[leaf_event_key(low.id, first.id)].sales[0], 1)
        self.assertAlmostEqual(clairvoyant.post[leaf_event_key(high.id, first.id)].sales[0], 0)

    def test_strict_value_of_causal_price_adaptation(self):
        instance, outcomes = price_adaptation_case()
        tree = ScenarioTree(2, outcomes)
        results = self.compare_models(instance, tree, (9, 8, 8))
        _, low, high = tree.pre
        adaptive = results[FormulationKind.MS_TREE].decisions
        self.assertEqual(adaptive.pre[low.id].price_weights, ((1, 0),))
        self.assertEqual(adaptive.pre[high.id].price_weights, ((0, 1),))
        for kind in (FormulationKind.TS_COMMIT, FormulationKind.TS_CLAIRVOYANT):
            actions = results[kind].decisions.pre
            self.assertEqual(actions[low.id], actions[high.id])
            self.assertEqual(actions[low.id].price_weights, ((0, 1),))

        corrupted = replace(results[FormulationKind.TS_COMMIT].decisions,
                            pre=dict(adaptive.pre))
        check = verify(instance, tree, corrupted, 8, kind=FormulationKind.TS_COMMIT)
        self.assertFalse(check.passed)
        self.assertEqual(check.residuals["open_loop"], 1)

    def test_deterministic_equivalence_and_crossed_receipts(self):
        instance = one_product(4, 0, a=9, holding=1,
                               pipeline=(Receipt(1, 0, 1), Receipt(5, 0, 3)))
        process = FiniteProcess((atom(-3, lead=3), atom(-4), atom(-2, lead=2), atom()))
        tree = ScenarioTree(instance.horizon, process.outcomes)
        self.compare_models(instance, tree, (23, 23, 23))
        trained = train_ts_commit(instance, tree, training_seed=202)
        self.assertEqual(trained.training_seed, 202)
        self.assertTrue(trained.verification.passed)
        policy = TSCommitPolicy(trained.plan, planning_seed=55, outcomes=process.outcomes)
        result = simulate(instance, tree.post[-1].history, policy)
        self.assertAlmostEqual(result.profit, 23)
        self.assertTrue(verify_trajectory(instance, result).passed)
        for period, order, receipt, purchase in zip(result.periods, (4, 2, 0, 0),
                                                   (1, 0, 2, 4), (8, 4, 0, 0)):
            self.assertAlmostEqual(period.state.action.orders[0], order)
            self.assertAlmostEqual(period.state.before.receipts[0], receipt)
            self.assertAlmostEqual(period.purchases, purchase)
        self.assertEqual(result.periods[-1].state.pending, (Receipt(5, 0, 3),))

    def test_frozen_plan_and_causal_exact_replay(self):
        instance, outcomes = assembly_information_case()
        tree = ScenarioTree(2, outcomes)
        trained = train_ts_commit(instance, tree)
        self.assertTrue(trained.solver.optimal)
        plan = trained.plan
        actions = plan.actions
        with self.assertRaises(FrozenInstanceError):
            plan.actions = ()
        with self.assertRaises(FrozenInstanceError):
            actions[0].orders = (5,)
        runs = []
        weighted = []
        for leaf in tree.post:
            if leaf.period == 2:
                policy = TSCommitPolicy(plan, planning_seed=55, outcomes=outcomes)
                result = simulate(instance, leaf.history, policy)
                self.assertTrue(all(r.outcome == "optimal" for r in policy.planning_log))
                self.assertEqual([(r.phase, r.horizon) for r in policy.planning_log],
                                 [("post", 2), ("post", 1)])
                self.assertTrue(verify_trajectory(instance, result).passed)
                self.assertEqual(tuple(r.state.action for r in result.periods), actions)
                self.assertIs(policy.plan, plan)
                runs.append(result)
                weighted.append(leaf.probability * result.profit)
        self.assertEqual(plan.actions, actions)
        self.assertEqual(runs[0].periods[0], runs[1].periods[0])
        self.assertAlmostEqual(fsum(weighted), trained.solver.objective)
        self.assertAlmostEqual(fsum(weighted), 5)

    def test_exact_replay_of_positive_order_shared_by_two_histories(self):
        instance = one_product(3, 0)
        first_high, first_low = (Shock(1, (delta,), (3,)) for delta in (-2, -3))
        empty, full = (Shock(1, (delta,), (1,)) for delta in (-2, 0))

        def outcomes(history):
            if not history:
                return ((first_high, .75), (first_low, .25))
            event = full if len(history) == 2 and history[0] == first_high else empty
            return ((event, 1),)

        tree = ScenarioTree(3, outcomes)
        reports = self.compare_models(instance, tree, (4.5, 3.5, 3.5))
        committed = reports[FormulationKind.TS_COMMIT].decisions
        candidates = [committed.pre[node.id] for node in tree.pre if node.period == 2]
        self.assertEqual(len(candidates), 2)
        self.assertEqual(candidates[0], candidates[1])
        self.assertAlmostEqual(candidates[0].orders[0], 2)

        trained = train_ts_commit(instance, tree)
        weighted = []
        for leaf in tree.post:
            if leaf.period == 3:
                policy = TSCommitPolicy(trained.plan, planning_seed=55, outcomes=outcomes)
                run = simulate(instance, leaf.history, policy)
                self.assertTrue(all(r.outcome == "optimal" for r in policy.planning_log))
                self.assertTrue(verify_trajectory(instance, run).passed)
                self.assertAlmostEqual(run.periods[2].state.before.receipts[0], 2)
                self.assertAlmostEqual(run.profit, 6 if leaf.history[0] == first_high else -4)
                weighted.append(leaf.probability * run.profit)
        self.assertAlmostEqual(fsum(weighted), trained.solver.objective)

    def test_assembly_controller_fixes_remaining_prices_and_orders(self):
        instance = one_product(2, 1, a=11, prices=(4, 10), holding=.1)
        process = FiniteProcess((atom(lead=2), atom(lead=2)))
        observation = Shock(1, (0,), (2,))
        plan = CommitmentPlan((PreAction((4,), (0,)), PreAction((4,), (1,))))
        policy = TSCommitPolicy(plan, planning_seed=55, outcomes=process.outcomes)
        result = simulate(instance, (observation, observation), policy)
        self.assertAlmostEqual(result.periods[0].sales[0], 1)
        self.assertAlmostEqual(result.periods[1].purchases, 2)
        self.assertAlmostEqual(policy.planning_log[0].solver.objective, 2)
        self.assertAlmostEqual(result.profit, 2)
        flexible = MSRollingHorizon(planning_seed=55, outcomes=process.outcomes)
        sales = flexible.post_decision(instance, result.periods[0].state)
        self.assertAlmostEqual(sales[0], 0)
        self.assertAlmostEqual(flexible.planning_log[0].solver.objective, 9.9)
        self.assertTrue(verify_trajectory(instance, result).passed)

    def test_assembly_failure_preserves_commitments(self):
        instance = one_product(2, 1, a=8, prices=(4, 5), holding=1)
        shock = Shock(1, (0,), (1,))
        process = FiniteProcess((atom(), atom()))
        plan = CommitmentPlan((PreAction((5,), (2,)), PreAction((4,), (1,))))
        policy = TSCommitPolicy(plan, planning_seed=55, outcomes=process.outcomes)
        with patch("ato_pricing.ms_rh._optimize", side_effect=SolverFailure("injected")):
            result = simulate(instance, (shock, shock), policy)
        self.assertEqual(tuple(r.state.action for r in result.periods), plan.actions)
        self.assertEqual([r.outcome for r in policy.planning_log], ["solver_error", "solver_error"])
        self.assertTrue(all(r.used_fallback for r in policy.planning_log))
        self.assertEqual([r.sales for r in result.periods], [(0,), (0,)])
        self.assertEqual(result.periods[1].state.before.receipts, (2,))
        self.assertEqual(result.periods[1].state.pending, (Receipt(3, 0, 1),))
        self.assertAlmostEqual(result.profit, -10)
        self.assertTrue(verify_trajectory(instance, result).passed)

    def test_training_with_no_valid_incumbent_produces_no_plan(self):
        instance, outcomes = assembly_information_case()
        tree = ScenarioTree(2, outcomes)
        with build_model(instance, tree, kind=FormulationKind.TS_COMMIT) as model:
            order = model.orders[tree.pre[0].id][0]
            model.model.add_constraint(order == -1)
            infeasible = solve(model)
        self.assertEqual(infeasible.report.status_code, 103)
        with patch("ato_pricing.two_stage._optimize", return_value=infeasible):
            rejected = train_ts_commit(instance, tree)
        self.assertEqual(rejected.outcome, "infeasible")
        self.assertIsNone(rejected.plan)
        self.assertIsNone(rejected.solver.objective)
        with self.assertRaisesRegex(ValueError, "requires a validated"):
            TSCommitPolicy(rejected.plan, planning_seed=55, outcomes=outcomes)

        with build_model(instance, tree, kind=FormulationKind.TS_COMMIT) as model:
            result = solve(model)
        wrong_objective = replace(result, report=replace(result.report, objective=4))
        with patch("ato_pricing.two_stage._optimize", return_value=wrong_objective):
            rejected = train_ts_commit(instance, tree)
        self.assertEqual(rejected.outcome, "invalid_incumbent")
        self.assertIsNone(rejected.plan)
        self.assertFalse(rejected.verification.passed)
