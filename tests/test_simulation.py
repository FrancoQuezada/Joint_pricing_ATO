import unittest
from dataclasses import replace

from ato_pricing.data import Receipt, Shock
from ato_pricing.simulation import PreAction, simulate
from ato_pricing.tree import ScenarioTree
from ato_pricing.uncertainty import ShockStreams
from ato_pricing.verify import verify_trajectory
from fixtures import one_product


class ScriptedPolicy:
    def __init__(self, actions, sales):
        self.actions = actions
        self.sales = sales
        self.pre_states = []
        self.post_states = []

    def pre_decision(self, instance, state):
        self.pre_states.append(state)
        return self.actions[state.period - 1]

    def post_decision(self, instance, state):
        self.post_states.append(state)
        return self.sales[state.before.period - 1]


class SimulationTests(unittest.TestCase):
    def test_receipts_crossing_and_accounting(self):
        initial = (Receipt(1, 0, 1), Receipt(2, 0, 3), Receipt(6, 0, 7))
        instance = one_product(4, 1, a=9, holding=.5, pipeline=initial)
        path = tuple(Shock(1, (0,), (lead,)) for lead in (3, 1, 1, 2))
        policy = ScriptedPolicy(tuple(PreAction((5,), (q,)) for q in (4, 2, 0, 1)),
                                tuple((q,) for q in (1, 2, 2, 4)))
        run = simulate(instance, path, policy)
        rows = run.periods
        self.assertEqual([s.history for s in policy.pre_states], [path[:t] for t in range(4)])
        self.assertEqual([s.history for s in policy.post_states], [path[:t] for t in range(1, 5)])
        self.assertEqual([r.state.before.opening_inventory[0] for r in rows], [1, 1, 2, 2])
        self.assertEqual([r.state.before.receipts[0] for r in rows], [1, 3, 2, 4])
        self.assertEqual([r.state.before.available[0] for r in rows], [2, 4, 4, 6])
        self.assertEqual([r.ending_inventory[0] for r in rows], [1, 2, 2, 2])
        self.assertEqual(rows[1].state.pending, (Receipt(3, 0, 2), Receipt(4, 0, 4), initial[2]))
        self.assertEqual(rows[-1].state.pending, (Receipt(6, 0, 8),))
        self.assertEqual(rows[-1].holding, 1)
        self.assertEqual([r.purchases for r in rows], [8, 4, 0, 2])
        self.assertEqual(run.profit, 27.5)
        audit = verify_trajectory(instance, run)
        self.assertTrue(audit.passed)
        self.assertEqual(audit.recomputed_objective, 27.5)
        for actual, replayed in zip(rows, audit.ledger.values()):
            self.assertEqual(actual.state.before.receipts, replayed.receipts)
            self.assertEqual(actual.ending_inventory, replayed.ending_inventory)
            self.assertEqual(actual.purchases, replayed.purchases)
            self.assertEqual(actual.holding, replayed.holding)
        corrupted = replace(run, periods=(replace(rows[0], purchases=0), *rows[1:]))
        check = verify_trajectory(instance, corrupted)
        self.assertFalse(check.passed)
        self.assertEqual(check.residuals["accounting_ledger"], 8)

    def test_common_shocks_have_policy_specific_demands_and_states(self):
        instance = one_product(2, 4, a=8, prices=(4, 6))
        path = (Shock(1, (0,), (1,)),) * 2
        low = ScriptedPolicy((PreAction((4,), (0,)),) * 2, ((4,), (0,)))
        high = ScriptedPolicy((PreAction((6,), (1,)), PreAction((6,), (0,))), ((2,), (2,)))
        first, second = (simulate(instance, path, policy) for policy in (low, high))
        self.assertEqual(tuple(r.state.shock for r in first.periods), path)
        self.assertEqual(tuple(r.state.shock for r in second.periods), path)
        self.assertEqual([r.state.demand for r in first.periods], [(4,), (4,)])
        self.assertEqual([r.state.demand for r in second.periods], [(2,), (2,)])
        self.assertEqual((first.periods[1].state.before.available,
                          second.periods[1].state.before.available), ((0,), (3,)))
        self.assertEqual((first.profit, second.profit), (16, 22))

    def test_rejects_materially_infeasible_actions(self):
        instance = one_product(1, 1, prices=(4, 5))
        path = (Shock(1, (0,), (1,)),)
        for action, sales, error in (
            (PreAction((4.1,), (0,)), (0,), "catalog"),
            (PreAction((5,), (-.1,)), (0,), "Orders"),
            (PreAction((5,), (float("nan"),)), (0,), "finite"),
            (PreAction((5,), ()), (0,), "entries"),
            (PreAction((5,), (0,)), (-.1,), "Sales"),
            (PreAction((5,), (0,)), (2.1,), "demand"),
            (PreAction((5,), (4,)), (1.1,), "components"),
        ):
            with self.subTest(action=action, sales=sales), self.assertRaisesRegex(ValueError, error):
                simulate(instance, path, ScriptedPolicy((action,), (sales,)))

    def test_sub_tolerance_corrections_are_exported(self):
        instance = one_product(1, 1, a=6)
        action = PreAction((5,), (-1e-8,))
        path = (Shock(1, (0,), (1,)),)
        run = simulate(instance, path, ScriptedPolicy((action,), ((1.00000002,),)))
        row, = run.periods
        self.assertEqual(row.state.action.orders, (0,))
        self.assertEqual(row.order_adjustments, (1e-8,))
        self.assertEqual(row.sales, (1,))
        self.assertAlmostEqual(row.sales_adjustments[0], -2e-8)
        self.assertEqual(row.lost_sales, (0,))
        scaled, = simulate(one_product(1, 1), path,
                           ScriptedPolicy((action,), ((1.00000002,),))).periods
        self.assertEqual((scaled.sales, scaled.ending_inventory), ((1,), (0,)))
        self.assertLess(scaled.sales_adjustments[0], 0)


class ConditionalTreeTests(unittest.TestCase):
    def test_full_history_and_relative_dates_for_exact_and_sampled_windows(self):
        first, alternative, observed, success, failure = (
            Shock(1, (value,), (1,)) for value in (0, 1, 2, 3, 4)
        )
        seen = []

        def outcomes(history):
            seen.append(history)
            future = success if history[0] == first else failure
            return ((future, 1),)

        class Process:
            def sample(self, history, streams):
                return outcomes(history)[0][0]

        for initial, expected in ((first, success), (alternative, failure)):
            for mode in ("exact", "sampled"):
                with self.subTest(initial=initial, mode=mode):
                    seen.clear()
                    if mode == "exact":
                        tree = ScenarioTree(2, outcomes, prefix=(initial,), observed_current=observed)
                    else:
                        tree = ScenarioTree.sampled(2, (2, 2), Process(), ShockStreams(17),
                                                    prefix=(initial,), observed_current=observed)
                    self.assertTrue(seen)
                    self.assertEqual(set(seen), {(initial, observed)})
                    self.assertEqual(tree.pre[0].history, ())
                    self.assertEqual([(n.period, n.history, n.probability) for n in tree.post],
                                     [(1, (observed,), 1), (2, (observed, expected), 1)])

        seen.clear()
        ScenarioTree.sampled(1, (2,), Process(), ShockStreams(17), prefix=(first, observed))
        self.assertEqual(seen, [(first, observed), (first, observed)])
