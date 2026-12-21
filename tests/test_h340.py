import gzip
import json
from dataclasses import asdict, replace
from pathlib import Path
import sys
import unittest

from ato_pricing.data import Shock
from ato_pricing.ldr_diagnostics import binary_catalog_scalar, compare_vector_rules, feature_ranks
from ato_pricing.ldr_rh import LDRRollingHorizon, verify_ldr_trajectory
from ato_pricing.simulation import simulate
from ato_pricing.vector_ih import train_ih
from ato_pricing.vector_ldr import _fit, free_relaxation, train_e, train_sd
from ato_pricing.vector_rule import FeatureScales, VectorCoefficients, VectorRule, normalize_simplex
from ato_pricing.vector_verify import verify_vector
from fixtures import FIXTURES, one_product
from ato_pricing.tree import ScenarioTree
from ato_pricing.uncertainty import ShockStreams

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples"))
from causal_ldr import choose_rule, training_rules
from h340_audit import certificate, dimensions
from minimal import load_setup


class SimplexTests(unittest.TestCase):
    def test_normalization_preserves_ranking_and_separates_violations(self):
        instance = one_product(2, 1, prices=(3, 6))
        historical = VectorRule(
            (((VectorCoefficients(1, ()), VectorCoefficients(0, ())),),
             ((VectorCoefficients(1, (0, -2, 0)), VectorCoefficients(0, (0, 3, 0))),)),
            ((3, 6),), FeatureScales.unit(instance),
        )
        corrected = normalize_simplex(historical)
        same_tree = (1, (), (1,)), (2, (Shock(1, (0,), (1,)),), (1,))
        outside = [(2, (Shock(1, (1,), (1,)),), (1,))]
        self.assertEqual(compare_vector_rules(historical, corrected, same_tree)["max_weight_change"], 0)
        comparison = compare_vector_rules(historical, corrected, outside)
        self.assertEqual(comparison["selector_changes"], 0)
        self.assertEqual(comparison["max_pairwise_difference_change"], 0)
        self.assertEqual(comparison["domain"]["left"]["sum_count"], 1)
        self.assertEqual(comparison["domain"]["right"]["sum_count"], 0)
        self.assertEqual(comparison["domain"]["right"]["negative_count"], 1)
        self.assertTrue(corrected.simplex_identities().passed)
        self.assertEqual(corrected.select(*outside[0]).prices, (6,))

    def test_binary_selectors_and_equal_degrees_of_freedom(self):
        fixture = FIXTURES["V03"]
        tree = fixture.tree()
        rule = train_e(fixture.instance, tree).rule
        scalar = binary_catalog_scalar(rule)
        ranks = feature_ranks(tree, rule.scales)
        self.assertEqual(dimensions(rule, ranks)["independent_coefficients"],
                         dimensions(scalar, ranks)["independent_coefficients"])
        for node in tree.pre:
            self.assertEqual(rule.select(node.period, node.history).prices,
                             scalar.select(node.period, node.history).prices)
            p, = scalar.evaluate(node.period, node.history)
            self.assertGreaterEqual(p, scalar.prices[0][0] - 1e-8)
            self.assertLessEqual(p, scalar.prices[0][-1] + 1e-8)

    def test_fixed_gamma_is_verified_even_in_a_zero_state_direction(self):
        fixture = FIXTURES["V04"]
        instance, tree = fixture.instance, fixture.tree()
        e = train_e(instance, tree)
        good = e.rule.with_zero_inventory_coefficients()
        bad = replace(good, coefficients=(
            ((replace(good.coefficients[0][0][0], gamma=(1.0,)),),),
            *good.coefficients[1:],
        ))
        self.assertEqual(e.availability[tree.pre[0].id], (0,))
        kwargs = (instance, tree, e.solution.decisions, e.solution.report.objective, e.availability)
        modern = verify_vector(*kwargs, bad)
        historical = verify_vector(*kwargs, bad, require_identities=False)
        self.assertFalse(modern.passed)
        self.assertTrue(historical.passed)
        self.assertEqual(modern.identities.inventory, 1)
        with self.assertRaisesRegex(ValueError, "Fixed inventory slopes"):
            _fit(instance, tree, e.solution.report.options, template=bad, fixed_gamma=True)
        sd = train_sd(instance, tree, e)
        self.assertTrue(all(s.result.verification.identities.passed for s in sd.steps))
        self.assertTrue(all(s.result.binary_variables == 0 for s in sd.steps))


class AuditTests(unittest.TestCase):
    def test_corrected_rules_replay_causally_on_a_common_prefix(self):
        fixture = FIXTURES["V03"]
        instance, tree = fixture.instance, fixture.tree()
        e = train_e(instance, tree)
        ao = train_sd(instance, tree, e)
        ih = train_ih(instance, tree, e)
        history = tree.post[-1].history
        changed = (*history[:-1], replace(history[-1], delta=(100,)))
        for rule in (e.rule, ao.best.rule, ih.steps[-1].pricing.rule):
            def execute(path):
                run = simulate(instance, path, LDRRollingHorizon(
                    rule, outcomes=fixture.process.outcomes, planning_seed=10,
                ))
                self.assertTrue(verify_ldr_trajectory(instance, run, rule).passed)
                return run

            actual, changed_future = execute(history), execute(changed)
            self.assertEqual(actual.periods[0], changed_future.periods[0])

    def test_rank_and_independent_elimination(self):
        for config, expected in (("minimal.json", [(1, 1, 1), (2, 7, 2)]),
                                 ("vector_ldr_w.json", [(1, 1, 1), (2, 7, 2), (4, 13, 4), (8, 19, 8)])):
            cfg, instance, process, seeds, _ = load_setup(ROOT / "configs" / config)
            tree = ScenarioTree.sampled(instance.horizon, cfg["branching"], process, ShockStreams(seeds.training))
            ranks = feature_ranks(tree, FeatureScales.unit(instance))
            self.assertEqual([(r.nodes, r.columns, r.rank) for r in ranks], expected)
            self.assertTrue(all(r.rank == r.pivot_rank and r.nullity == r.columns - r.nodes for r in ranks))
        outcomes = lambda h: tuple((Shock(1, (delta,), (1,)), 1/3) for delta in (0, 1, 2))
        tree = ScenarioTree(2, outcomes)
        rank = feature_ranks(tree, FeatureScales.unit(one_product(2, 1)))[1]
        self.assertEqual((rank.nodes, rank.rank, rank.pivot_rank, rank.condition_number), (3, 2, 2, None))

    def test_manuscript_pricing_can_reduce_operating_value(self):
        instance = one_product(1, 6, a=10, prices=(4, 9), cost=1)
        tree = ScenarioTree(1, lambda _: ((Shock(1, (0,), (1,)), 1.0),))
        e = train_e(instance, tree)
        ih = train_ih(instance, tree, e)
        ao = train_sd(instance, tree, e)
        step, = ih.steps
        self.assertAlmostEqual(e.solution.report.objective, 24)
        self.assertAlmostEqual(step.pricing.weighted_revenue, 54)
        self.assertEqual(step.pricing.analytic_upper_bound, 54)
        self.assertAlmostEqual(step.operations.solution.report.objective, 9)
        self.assertAlmostEqual(ih.projected.solution.report.objective, 9)
        self.assertAlmostEqual(step.net_improvement, -15)
        self.assertAlmostEqual(ao.best.solution.report.objective, 24)
        self.assertEqual(ih.stop_reason, "operational_improvement_below_tolerance")
        free = free_relaxation(instance, tree)
        bound = certificate(ao.best.solution.report.objective, free.solution.report.best_bound, "free")
        self.assertTrue(bound["certified"])
        self.assertFalse(certificate(9, 24, "free")["certified"])
        with self.assertRaises(ValueError):
            certificate(25, 24, "free")

    def test_selection_keeps_explicit_gamma_zero_reference(self):
        cfg, instance, process, seeds, options = load_setup(ROOT / "configs/minimal.json")
        tree = ScenarioTree.sampled(instance.horizon, cfg["branching"], process, ShockStreams(seeds.training))
        archive = ROOT / "results/h3_4_0/inputs"
        def load(source):
            return json.loads(gzip.decompress((archive / (source + "-w2.json.gz")).read_bytes()))
        old, scalar, sd_scalar = (load(s) for s in ("vector", "scalar", "sd-scalar"))
        _, historical = training_rules(instance, tree, old, scalar, sd_scalar, historical=True)
        e = train_e(instance, tree, options)
        ao = train_sd(instance, tree, e, options)
        corrected = {"E-LDR-V": asdict(e), "SD-LDR-V": asdict(ao)}
        rules, modern = training_rules(instance, tree, corrected, scalar, sd_scalar)
        for name in ("SD-LDR-V", "SD-LDR-S"):
            self.assertTrue(historical[name]["active_inventory_slope"])
            self.assertEqual(modern[name]["source"], "gamma-zero-reference")
            self.assertTrue(rules[name].state_dependent)
            self.assertFalse(modern[name]["active_inventory_slope"])
        left, right = [("zzz", asdict(e)), ("aaa", asdict(e))]
        _, sorted_fit = choose_rule(instance, tree, (left, right), VectorRule)
        self.assertEqual(sorted_fit["source"], "aaa")
