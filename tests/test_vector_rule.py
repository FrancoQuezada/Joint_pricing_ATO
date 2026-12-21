import json
import unittest
from dataclasses import FrozenInstanceError, asdict

from ato_pricing.data import Shock
from ato_pricing.simulation import PreState
from ato_pricing.vector_rule import FeatureScales, VectorCoefficients, VectorRule


class VectorRuleTests(unittest.TestCase):
    def test_features_use_absolute_prefix_in_chronological_order(self):
        scales = FeatureScales(2, (4,), (2,), (5,))
        earlier = Shock(2, (-4,), (2,))
        current = Shock(3, (8,), (4,))
        self.assertEqual(scales.history_features(1, ()), ())
        self.assertEqual(scales.history_features(2, (earlier,)), (1, -1, 1))
        self.assertEqual(scales.history_features(3, (earlier, current)), (1, -1, 1, 1.5, 2, 2))
        with self.assertRaises(ValueError):
            scales.history_features(2, (earlier, current))
        with self.assertRaises(ValueError):
            scales.history_features(1, (earlier,))

    def test_argmax_ties_and_outside_simplex(self):
        scales = FeatureScales(1, (1,), (1,), (1,))
        rule = VectorRule(
            (((VectorCoefficients(.5, ()), VectorCoefficients(.5 + 1e-9, ())),),
             ((VectorCoefficients(.5, (0, 1, 0)), VectorCoefficients(.5, (0, -1, 0))),)),
            ((3, 5),), scales,
        )
        self.assertEqual(rule.select(1, ()).prices, (3,))
        self.assertEqual(rule.select(1, ()).tied, (True,))
        selected = rule.select(2, (Shock(1, (-2,), (1,)),))
        self.assertEqual(selected.weights, ((-1.5, 2.5),))
        self.assertEqual(selected.prices, (5,))
        self.assertEqual(selected.outside_simplex, (True,))
        self.assertEqual(selected.simplex_residuals, (1.5,))
        restored = VectorRule.from_dict(json.loads(json.dumps(asdict(rule))))
        self.assertEqual(restored, rule)
        with self.assertRaises(FrozenInstanceError):
            restored.scales.epsilon = 5
        with self.assertRaises(FrozenInstanceError):
            restored.coefficients[0][0][0].alpha = 2

    def test_contrafactual_own_inventory_changes_sd_selector(self):
        rule = VectorRule((((VectorCoefficients(1, (), (-.5,)),
                             VectorCoefficients(0, (), (.5,))),),),
                          ((3, 5),), FeatureScales(1, (1,), (1,), (2,)), True)
        low = PreState(1, (0,), (0,), (0,), (), (), 1e-7)
        high = PreState(1, (0,), (4,), (4,), (), (), 1e-7)
        self.assertEqual(rule.select_state(low).prices, (3,))
        self.assertEqual(rule.select_state(high).prices, (5,))
        with self.assertRaises(ValueError):
            rule.select(1, ())
