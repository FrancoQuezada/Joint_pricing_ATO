import json
import random
import unittest
from dataclasses import asdict, replace
from math import fsum

from ato_pricing.data import Product, Receipt, Shock, demand
from ato_pricing.solution import Decisions, PostDecision, PreDecision
from ato_pricing.tree import ScenarioTree
from ato_pricing.uncertainty import FiniteProcess, IIDProcess, Seeds, ShockStreams, sample_path
from ato_pricing.verify import verify
from fixtures import FIXTURES, atom, one_product


class TreeTests(unittest.TestCase):
    def test_v10_root_and_probability_layers(self):
        low, high = Shock(1, (0,), (1,)), Shock(1, (2,), (1,))
        # Duplicate a complete path and share a t=1 prefix with a different continuation.
        tree = ScenarioTree.from_paths(
            2, [((low, low), .3), ((low, low), .3), ((low, high), .2),
                ((high, low), .05), ((high, high), .15)],
        )
        root = tree.pre[0]
        self.assertEqual((root.period, root.previous, root.history, root.probability), (1, None, (), 1))
        self.assertEqual([len([node for node in tree.pre if node.period == t]) for t in (1, 2)], [1, 2])
        self.assertEqual([len([node for node in tree.post if node.period == t]) for t in (1, 2)], [2, 4])
        earlier = {node.id: node for node in tree.post}
        for pre in tree.pre:
            children = [node for node in tree.post if node.parent == pre.id]
            self.assertAlmostEqual(fsum(node.conditional_probability for node in children), 1)
            for child in children:
                self.assertEqual(child.period, pre.period)
                self.assertEqual(child.history[:-1], pre.history)
                self.assertAlmostEqual(child.probability, pre.probability * child.conditional_probability)
            if pre.period > 1:
                previous = earlier[pre.previous]
                self.assertEqual((pre.period, pre.history, pre.probability),
                                 (previous.period + 1, previous.history, previous.probability))
                self.assertEqual(len(children), 2)
        for stage in (1, 2):
            for nodes in (tree.pre, tree.post):
                self.assertAlmostEqual(fsum(n.probability for n in nodes if n.period == stage), 1)
        low_prefix = next(pre for pre in tree.pre if pre.history == (low,))
        high_prefix = next(pre for pre in tree.pre if pre.history == (high,))
        self.assertAlmostEqual(low_prefix.probability, .8)
        self.assertAlmostEqual(high_prefix.probability, .2)
        for prefix, expected in ((low_prefix, .75), (high_prefix, .25)):
            child = next(n for n in tree.post if n.parent == prefix.id and n.shock == low)
            self.assertAlmostEqual(child.conditional_probability, expected)

    def test_v10_changes_to_hidden_future_leave_current_observations_intact(self):
        low, high = Shock(1, (0,), (2,)), Shock(1, (3,), (1,))
        instance = one_product(2, 3, pipeline=(Receipt(1, 0, 1),))
        current_ledgers = []
        for hidden in (low, high):
            tree = ScenarioTree.from_paths(2, [((low, hidden), 1)])
            result = verify(instance, tree, Decisions(
                {n.id: PreDecision((0,), ((1,),)) for n in tree.pre},
                {n.id: PostDecision((0,), ((0,),), (4,)) for n in tree.post},
            ), 0)
            self.assertTrue(result.passed)
            current = tree.post[0]
            current_ledgers.append((current.history, tree.pre[1].history, result.ledger[current.id]))
        self.assertEqual(*current_ledgers)

    def test_v10_branching_length_and_duplicate_observations(self):
        process = FiniteProcess((atom(), atom()))
        for factors in ((2,), (1, 1, 1), (0, 1), (True, 1)):
            with self.subTest(factors=factors), self.assertRaises(ValueError):
                ScenarioTree.sampled(2, factors, process, ShockStreams(7))
        tree = ScenarioTree.sampled(2, (2, 3), process, ShockStreams(7))
        self.assertEqual((len(tree.pre), len(tree.post)), (2, 2))
        self.assertEqual([n.conditional_probability for n in tree.post], [1, 1])

    def test_v11_validation_of_inputs(self):
        for chances in ((-.1, 1.1), (.3, .3), (0, 0), (float("nan"), 1)):
            with self.subTest(chances=chances), self.assertRaises(ValueError):
                FiniteProcess((tuple((Shock(1, (j,), (1,)), q) for j, q in enumerate(chances)),))
        process = FiniteProcess((((Shock(1, (0,), (1,)), 1.0), (Shock(1, (1,), (1,)), 0.0)),))
        self.assertEqual(len(ScenarioTree(1, process.outcomes).post), 1)
        for lead in (0, -1, 1.5, True):
            with self.subTest(lead=lead), self.assertRaises(ValueError):
                Shock(1, (0,), (lead,))
        for prices in ((2, 2), (3, 2), (float("inf"),), (-1,)):
            with self.subTest(prices=prices), self.assertRaises(ValueError):
                Product(5, 1, prices)
        instance = one_product(1, 3)
        for changes in ({"bom": ((1, 2),)}, {"bom": ((0,),)}, {"purchase_cost": ()},
                        {"holding_cost": (-1,)}, {"initial_pipeline": (Receipt(2, 1, 1),)}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(instance, **changes)
        tree = ScenarioTree(1, lambda _: ((Shock(1, (1, 2), (1,)), 1),))
        with self.assertRaisesRegex(ValueError, "Shock dimensions"):
            tree.validate_for(instance)
        with self.assertRaises(ValueError):
            Seeds(10, 10, 30, 40, 50)
        self.assertEqual(demand(Product(5, 1, (4,)), 4, 1, -3), 0)
        self.assertEqual(demand(Product(5, 1, (4,)), 4, 1, -.5), .5)

    def test_v11_configurable_iid_reproducibility_and_seed_isolation(self):
        seeds = Seeds(10, 20, 30, 40, 50)
        process = IIDProcess((.8, 1.2), ((-.5, 0),), (((1, .2), (3, .8)),))
        instance = one_product(2, 3, pipeline=(Receipt(2, 0, 1),))
        structure = asdict(instance)
        global_state = random.getstate()
        first = ScenarioTree.sampled(2, (3, 2), process, ShockStreams(seeds.training))
        second = ScenarioTree.sampled(2, (3, 2), process, ShockStreams(seeds.validation))
        self.assertEqual(first, ScenarioTree.sampled(2, (3, 2), process, ShockStreams(seeds.training)))
        self.assertNotEqual(first, second)
        self.assertEqual(asdict(instance), structure)
        first.validate_for(instance)
        second.validate_for(instance)
        path = sample_path(process, 20, ShockStreams(seeds.test))
        self.assertEqual(path, sample_path(process, 20, ShockStreams(seeds.test)))
        self.assertNotEqual(path, sample_path(process, 20, ShockStreams(seeds.planning)))
        self.assertTrue(all(.8 <= s.epsilon <= 1.2 and s.delta == (-.5,)
                            and s.lead_times[0] in (1, 3) for s in path))
        self.assertEqual(random.getstate(), global_state)


class ReplayTests(unittest.TestCase):
    def test_v05_calendar_and_corrupted_export(self):
        fixture = FIXTURES["V05"]
        tree = fixture.tree()
        actions = Decisions(
            {node.id: PreDecision((q,), ((1,),)) for node, q in zip(tree.pre, (4, 2, 0, 0))},
            {node.id: PostDecision((y,), ((y,),), (0,)) for node, y in zip(tree.post, (0, 0, 2, 4))},
        )
        exported = Decisions.from_dict(json.loads(json.dumps(asdict(actions))))
        report = verify(fixture.instance, tree, exported, 18)
        self.assertTrue(report.passed)
        self.assertEqual([report.ledger[m.id].receipts[0] for m in tree.post], [0, 0, 2, 4])
        self.assertEqual([report.ledger[m.id].purchases for m in tree.post], [8, 4, 0, 0])
        last = tree.post[-1].id
        bad_inventory = dict(exported.post, **{last: replace(exported.post[last], inventory=(3,))})
        invalid = verify(fixture.instance, tree, replace(exported, post=bad_inventory), 19)
        self.assertFalse(invalid.passed)
        self.assertEqual((invalid.residuals["balance"], invalid.objective_residual), (3, 1))
        with self.assertRaisesRegex(ValueError, "cover exactly"):
            verify(fixture.instance, tree,
                   replace(exported, pre=dict(exported.pre, alternate_leaf_action=actions.pre["n0"])), 18)

    def test_replay_flags_price_demand_disaggregation_and_nonnegativity(self):
        fixture = FIXTURES["V01"]
        tree = fixture.tree()
        decisions = Decisions(
            {"n0": PreDecision((-1,), ((.4, .6),))},
            {"m0": PostDecision((5,), ((1, 2),), (-2,)),
             "m1": PostDecision((3,), ((0, 3),), (0,))},
        )
        check = verify(fixture.instance, tree, decisions, 116)
        self.assertFalse(check.passed)
        self.assertEqual(check.residuals,
                         dict(price=.4, demand=4, disaggregation=3, balance=0, nonnegativity=2))

    def test_initial_pipeline_due_now_and_pending_after_horizon(self):
        pipeline = (Receipt(1, 0, 2), Receipt(1, 0, 1), Receipt(9, 0, 4))
        instance = one_product(1, 0, a=8, pipeline=pipeline)
        tree = ScenarioTree(1, FiniteProcess((atom(),)).outcomes)
        decisions = Decisions({"n0": PreDecision((0,), ((1,),))},
                              {"m0": PostDecision((3,), ((3,),), (0,))})
        check = verify(instance, tree, decisions, 15)
        self.assertTrue(check.passed)
        ledger = check.ledger["m0"]
        self.assertEqual((ledger.receipts, ledger.pending, ledger.purchases), ((3,), (pipeline[-1],), 0))


if __name__ == "__main__":
    unittest.main()
