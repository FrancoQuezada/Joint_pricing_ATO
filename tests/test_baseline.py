import unittest

from ato_pricing.baseline import build_model, solve
from ato_pricing.data import demand
from fixtures import FIXTURES, run_fixture


class CplexBaselineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # This suite requires a real solve. Missing CPLEX is an explicit test error.
        cls.results = {name: run_fixture(fixture) for name, fixture in FIXTURES.items()}

    def ledger(self, name):
        return list(self.results[name][1].ledger.values())

    def assert_quantities(self, observed, expected):
        self.assertEqual(len(observed), len(expected))
        for value, reference in zip(observed, expected):
            self.assertAlmostEqual(value, reference, delta=1e-7)

    def test_all_oracles_and_independent_replay(self):
        for name, fixture in FIXTURES.items():
            with self.subTest(name=name):
                result, replay = self.results[name]
                self.assertTrue(result.report.has_incumbent)
                self.assertTrue(result.report.optimal, result.report.status)
                self.assertAlmostEqual(result.report.objective, fixture.objective, delta=1e-7)
                self.assertAlmostEqual(result.report.best_bound, fixture.objective, delta=1e-7)
                self.assertEqual(result.report.relative_gap, 0)
                self.assertTrue(replay.passed, replay)
                self.assertTrue(replay.information_consistent)
                self.assertAlmostEqual(replay.recomputed_objective, fixture.objective, delta=1e-7)

    def test_v01_v02_pre_price_and_adaptive_sales(self):
        expected = {"V01": (4, [1, 3], [2, 0]), "V02": (2, [3, 3], [0, 0])}
        for name, (price, sales, inventories) in expected.items():
            with self.subTest(name=name):
                rows = self.ledger(name)
                self.assertEqual({row.pre_node for row in rows}, {"n0"})
                self.assertEqual({row.prices for row in rows}, {(price,)})
                self.assert_quantities([row.orders[0] for row in rows], [0, 0])
                self.assert_quantities([row.sales[0] for row in rows], sales)
                self.assert_quantities([row.ending_inventory[0] for row in rows], inventories)

    def test_v03_no_future_information_at_assembly(self):
        rows = self.ledger("V03")
        self.assertEqual([row.period for row in rows], [1, 2, 2])
        self.assert_quantities([row.sales[0] for row in rows], [0, 0, 1])
        self.assertEqual([row.prices[0] for row in rows], [4, 10, 10])
        self.assertEqual([row.pre_node for row in rows], ["n0", "n1", "n1"])
        self.assert_quantities([row.ending_inventory[0] for row in rows], [1, 1, 0])

    def test_v04_no_receipt_in_order_period(self):
        expected = {"V04": [0, 2], "V04_positive": [0, 2], "V04_late": [0, 0]}
        for name, receipts in expected.items():
            with self.subTest(name=name):
                rows = self.ledger(name)
                self.assert_quantities([r.orders[0] for r in rows], [2, 0])
                self.assert_quantities([r.receipts[0] for r in rows], receipts)
                self.assert_quantities([r.sales[0] for r in rows], receipts)
                self.assert_quantities([r.purchases for r in rows], [4, 0])
        self.assertEqual(self.ledger("V04_positive")[0].demand, (2,))
        self.assertEqual(self.ledger("V04_late")[-1].pending[0].period, 3)

    def test_v05_v06_crossing_and_prepaid_pipeline(self):
        crossing = self.ledger("V05")
        self.assert_quantities([r.receipts[0] for r in crossing], [0, 0, 2, 4])
        self.assert_quantities([r.ending_inventory[0] for r in crossing], [0, 0, 0, 0])
        pipeline = self.ledger("V06")
        self.assert_quantities([r.receipts[0] for r in pipeline], [0, 3])
        self.assert_quantities([r.sales[0] for r in pipeline], [1, 3])
        self.assert_quantities([r.purchases for r in pipeline], [0, 0])
        self.assert_quantities([r.ending_inventory[0] for r in pipeline], [0, 0])

    def test_v07_v08_v09_physics_demand_and_terminal_costs(self):
        shared, = self.ledger("V07")
        self.assert_quantities(shared.sales, (0, 1))
        self.assert_quantities(shared.ending_inventory, (0, 1, 0))
        clipped, = self.ledger("V08")
        product = FIXTURES["V08"].instance.products[0]
        shock = FIXTURES["V08"].tree().post[0].shock
        self.assertEqual(shock.epsilon * (product.a - product.b * clipped.prices[0]) + shock.delta[0], -2)
        self.assertEqual(demand(product, clipped.prices[0], shock.epsilon, shock.delta[0]), 0)
        self.assertEqual((clipped.demand, clipped.sales), ((0,), (0,)))
        terminal, = self.ledger("V09")
        self.assertEqual((terminal.orders, terminal.sales, terminal.ending_inventory, terminal.holding),
                         ((0,), (0,), (2,), 2))

    def test_v11_domains_and_fractional_orders_with_unknown_lead_time(self):
        fixture = FIXTURES["fractional_lead"]
        with build_model(fixture.instance, fixture.tree()) as formulation:
            for quantities in (formulation.orders, formulation.sales, formulation.inventory):
                for row in quantities.values():
                    self.assertTrue(all(var.is_continuous() and var.lb == 0 for var in row))
            self.assertTrue(all(var.is_continuous() and var.lb == 0
                                for rows in formulation.sales_by_price.values()
                                for row in rows for var in row))
            self.assertTrue(all(var.is_binary() for rows in formulation.price_weights.values()
                                for row in rows for var in row))
        rows = self.ledger("fractional_lead")
        first = [row for row in rows if row.period == 1]
        second = [row for row in rows if row.period == 2]
        self.assertEqual({row.pre_node for row in first}, {"n0"})
        self.assert_quantities([row.orders[0] for row in first], [1.5, 1.5])
        self.assert_quantities([row.receipts[0] for row in second], [1.5, 0])
        self.assert_quantities([row.sales[0] for row in second], [1.5, 0])

    def test_orders_at_later_nodes_are_weighted_by_their_probability(self):
        rows = self.ledger("conditional_purchase")
        second = [row for row in rows if row.period == 2]
        self.assert_quantities([row.probability for row in second], [.8, .2])
        self.assert_quantities([row.orders[0] for row in second], [0, 2])
        self.assert_quantities([row.purchases for row in second], [0, 4])
        third = [row for row in rows if row.period == 3]
        self.assert_quantities([row.receipts[0] for row in third], [2, 2])

    def test_infeasible_without_incumbent(self):
        fixture = FIXTURES["V01"]
        with build_model(fixture.instance, fixture.tree()) as formulation:
            for var in formulation.price_weights["n0"][0]:
                formulation.model.add_constraint(var == 0)
            result = solve(formulation)
        self.assertFalse(result.report.optimal)
        self.assertFalse(result.report.has_incumbent)
        self.assertIsNone(result.report.objective)
        self.assertIsNone(result.report.relative_gap)
        self.assertIsNone(result.decisions)
        self.assertIn("infeasible", result.report.status)


if __name__ == "__main__":
    unittest.main()
