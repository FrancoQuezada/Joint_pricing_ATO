import json
from dataclasses import asdict, replace
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from ato_pricing.data import Shock
from ato_pricing.ldr_diagnostics import feature_ranks, inventory_rank_diagnostics
from ato_pricing.ldr_rh import LDRRollingHorizon, verify_ldr_trajectory
from ato_pricing.scalar_ldr import constant_rule, train_free_scalar, train_qp
from ato_pricing.simulation import simulate
from ato_pricing.tree import ScenarioTree
from ato_pricing.vector_ih import price_step, train_ih
from ato_pricing.vector_ldr import free_relaxation, train_e, train_sd
from ato_pricing.vector_rule import FeatureScales
from fixtures import one_product

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
from h341_common import certificate, grid, loss_interval, panel, rebind_scalar, setup, training_tree, with_catalog
from h341_experiment import operations_study, upper


class H341DesignTests(unittest.TestCase):
    def setUp(self):
        self.design, self.base, self.instance, self.process, self.seeds, self.options = setup()

    def test_candidate_grids_and_structure(self):
        for size in (2, 5, 10):
            variant = with_catalog(self.instance, size)
            for original, product in zip(self.instance.products, variant.products, strict=True):
                self.assertEqual(len(product.prices), size)
                self.assertEqual((product.prices[0], product.prices[-1]), original.prices)
                self.assertEqual(replace(product, prices=original.prices), original)
                for low, high in zip(product.prices, product.prices[1:]):
                    self.assertAlmostEqual(high - low, 2 / (size - 1))
            self.assertEqual(replace(variant, products=self.instance.products), self.instance)
        with self.assertRaises(ValueError):
            grid(4, 6, 1)

    def test_training_trees_are_reproducible_and_online_design_is_fixed(self):
        expected = {"B16": (15, 30, 16), "B81": (40, 120, 81), "B128": (85, 212, 128)}
        prefixes = {}
        for name, branching in self.design["training_trees"].items():
            tree = training_tree(self.instance, self.process, self.seeds, branching)
            self.assertEqual(tree, training_tree(self.instance, self.process, self.seeds, branching))
            self.assertEqual((len(tree.pre), len(tree.post), sum(n.period == 4 for n in tree.post)), expected[name])
            for t in (1, 2, 3, 4):
                self.assertAlmostEqual(sum(n.probability for n in tree.post if n.period == t), 1)
            prefixes[name] = {node.history for node in tree.post if node.period == 4}
        self.assertFalse(prefixes["B16"] <= prefixes["B81"])
        self.assertEqual(self.design["online"]["branching"], [2, 2, 2, 2])
        original = Path(__file__).resolve().parents[1] / "results/h3_3_causal_ldr_w4.json"
        current = panel(self.instance, self.process, self.seeds, 3)
        self.assertEqual(json.loads(json.dumps(current)), json.loads(original.read_text())["test_panel"])

    def test_scalar_rebinding_keeps_training_prices_and_changes_only_the_selector(self):
        old = constant_rule(self.instance, FeatureScales.unit(self.instance), "mid")
        variant = with_catalog(self.instance, 5)
        new = rebind_scalar(old, variant)
        self.assertEqual(old.coefficients, new.coefficients)
        self.assertEqual(old.evaluate(1, ()), new.evaluate(1, ()))
        self.assertEqual(old.select(1, ()).prices, (4, 5))
        self.assertEqual(new.select(1, ()).prices, (5, 6))
        with self.assertRaises(ValueError):
            rebind_scalar(old, replace(self.instance, products=(
                replace(self.instance.products[0], prices=(3, 6)), self.instance.products[1])))

    def test_exogenous_and_inventory_rank_at_fixed_states(self):
        for name, branching in self.design["training_trees"].items():
            tree = training_tree(self.instance, self.process, self.seeds, branching)
            scales = FeatureScales.unit(self.instance)
            phi = feature_ranks(tree, scales)
            self.assertEqual([r.columns for r in phi], [1, 7, 13, 19])
            self.assertTrue(all(r.rank == r.pivot_rank for r in phi))
            if name == "B16":
                self.assertTrue(all(r.full_row_rank for r in phi))
                continue
            constant = dict.fromkeys((n.id for n in tree.pre), (1, 2, 3))
            redundant = inventory_rank_diagnostics(tree, scales, constant, phi)
            self.assertTrue(all(r["rank_increment"] == 0 for r in redundant))
            indicators = {n.id: (int(i == len(tree.pre) - 1), 0, 0) for i, n in enumerate(tree.pre)}
            augmented = inventory_rank_diagnostics(tree, scales, indicators, phi)[-1]
            self.assertEqual(augmented["rank_increment"], 1)
            self.assertFalse(augmented["dependent_on_exogenous_by_component"][0])

    def test_reference_certificates_and_rank_conditional_interval(self):
        instance = one_product(1, 8, a=10, prices=(3, 6), cost=5)
        tree = ScenarioTree(1, lambda _: ((Shock(1, (0,), (1,)), 1.0),))
        free = train_free_scalar(instance, tree, "QP")
        affine = train_qp(instance, tree, "QP")
        convex = train_free_scalar(instance, tree, "UB")
        for fit in (free, affine, convex):
            self.assertTrue(fit.verification.passed)
            self.assertTrue(fit.solution.report.optimal)
            self.assertEqual(fit.binary_variables, 0)
        self.assertAlmostEqual(free.real_profit, 25.0, places=5)
        self.assertAlmostEqual(free.real_profit, affine.real_profit, places=5)
        self.assertGreaterEqual(convex.solution.report.best_bound + 1e-7, 25)
        c = certificate(free.real_profit, free.solution.report.best_bound, "CPLEX", "free tree")
        e = certificate(affine.real_profit, affine.solution.report.best_bound, "CPLEX", "affine tree")
        self.assertAlmostEqual(loss_interval(c, e)["exact"], 0, places=6)
        self.assertIsNone(upper({"best_bound": 10, "optimal": False, "status_code": 3}))
        self.assertEqual(upper({"best_bound": 10, "optimal": False, "status_code": 108}), 10)
        self.assertFalse(certificate(8, 10, "free", "joint tree")["certified"])
        with self.assertRaises(ValueError):
            train_free_scalar(instance, ScenarioTree(1, lambda _: ((Shock(1, (-20,), (1,)), 1),)), "UB")

    def test_reference_lp_and_its_budget_keep_simplex_identities(self):
        tree = training_tree(self.instance, self.process, self.seeds, (2, 2, 2, 2))
        options = replace(self.options, time_limit=self.design["training"]["block_seconds"])
        e = train_e(self.instance, tree, options)
        ao = train_sd(self.instance, tree, e, options, max_iterations=1)
        free = free_relaxation(self.instance, tree, options)
        self.assertAlmostEqual(free.solution.report.objective, e.solution.report.objective)
        self.assertLessEqual(len(ao.steps), 2)
        for fit in (e, ao.initial, *(s.result for s in ao.steps)):
            self.assertTrue(fit.verification.identities.passed)
            self.assertEqual(fit.solution.report.options.time_limit, options.time_limit)
            self.assertEqual(fit.solution.report.binary_variables, 0)

    def test_ih_preserves_a_verified_pricing_incumbent_at_a_limit(self):
        instance = one_product(1, 6, a=10, prices=(4, 9), cost=1)
        tree = ScenarioTree(1, lambda _: ((Shock(1, (0,), (1,)), 1.0),))
        e = train_e(instance, tree)

        def limited(*args):
            step = price_step(*args)
            return replace(step, report=replace(step.report, optimal=False, status="time limit exceeded"))

        with patch("ato_pricing.vector_ih.price_step", side_effect=limited):
            result = train_ih(instance, tree, e, retain_partial=True)
        self.assertEqual(result.stop_reason, "pricing_not_optimal")
        self.assertTrue(result.steps[-1].pricing.passed)
        self.assertTrue(result.projected.verification.passed)

    def test_max_min_use_same_causal_controller_and_verify_ledger(self):
        test_panel = panel(self.instance, self.process, self.seeds, 1)
        for size in (2, 10):
            instance = with_catalog(self.instance, size)
            scales = FeatureScales.unit(instance)
            rules = {name: constant_rule(instance, scales, position)
                     for name, position in (("MAX-PRICE", "max"), ("MIN-PRICE", "min"))}
            results = operations_study(instance, self.process, self.options, rules, None,
                                       test_panel, self.design["online"])
            for name, rule in rules.items():
                path = tuple(Shock(**s) for s in test_panel[0]["shocks"])
                policy = LDRRollingHorizon(rule, process=self.process, branching=(2, 2, 2, 2),
                                           planning_seed=test_panel[0]["planning_seed"])
                replay = simulate(instance, path, policy)
                self.assertTrue(verify_ldr_trajectory(instance, replay, rule).passed)
                self.assertEqual(asdict(replay), results[name]["runs"][0]["simulation"])
                for record in policy.planning_log:
                    self.assertEqual(record.attempts[0].binary_variables, 0)
                    self.assertEqual(record.prices, (6, 7) if name == "MAX-PRICE" else (4, 5))
