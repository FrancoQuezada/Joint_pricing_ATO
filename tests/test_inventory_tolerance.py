"""Tolerance of the own availability passed to state-dependent pricing rules."""

import inspect
import math
import unittest

from ato_pricing.data import FEASIBILITY_TOLERANCE, Shock, available_inventory
from ato_pricing.scalar_rule import ScalarCoefficients, ScalarRule
from ato_pricing.simulation import PreState
from ato_pricing.verify import verify
from ato_pricing.vector_rule import FeatureScales, VectorCoefficients, VectorRule

RESIDUE = -0.5 * FEASIBILITY_TOLERANCE
VIOLATION = -2 * FEASIBILITY_TOLERANCE


def scalar_sd():
    # Latent price 8 - 2 * B / 2 in period 2: the state changes the price.
    return ScalarRule(((ScalarCoefficients(8, (), (0,)),),
                       (ScalarCoefficients(8, (0, 0, 0), (-2,)),)), ((2, 8),), FeatureScales(1, (1,), (1,), (2,)))


def vector_sd():
    # Weight of the high price grows with B: zero stock selects the low price.
    return VectorRule((((VectorCoefficients(1, (), (-.5,)), VectorCoefficients(0, (), (.5,))),),),
                      ((3, 5),), FeatureScales(1, (1,), (1,), (2,)), True)


def pre_state(period, available, history=()):
    return PreState(period, (0,) * len(available), available, available, (), history, FEASIBILITY_TOLERANCE)


class AvailableInventoryTests(unittest.TestCase):
    def test_rules_share_the_verifier_tolerance(self):
        default = inspect.signature(verify).parameters["feasibility_tolerance"].default
        self.assertIs(default, FEASIBILITY_TOLERANCE)
        self.assertEqual(FEASIBILITY_TOLERANCE, 1e-7)

    def test_nonnegative_values_are_returned_unchanged(self):
        values = (0.0, -0.0, 1e-300, 3.25, 1e9)
        result = available_inventory(values)
        self.assertEqual(result, values)
        self.assertTrue(all(a is b for a, b in zip(result, values)))
        self.assertEqual(math.copysign(1, result[1]), -1)

    def test_residue_within_tolerance_becomes_zero(self):
        self.assertEqual(available_inventory((RESIDUE, 2.0)), (0.0, 2.0))
        self.assertEqual(available_inventory((-FEASIBILITY_TOLERANCE,)), (0.0,))
        self.assertEqual(available_inventory((-9.946889534262482e-09,)), (0.0,))

    def test_violation_beyond_tolerance_raises(self):
        with self.assertRaisesRegex(ValueError, "Available inventory must be nonnegative"):
            available_inventory((1.0, VIOLATION))
        with self.assertRaises(ValueError):
            available_inventory((math.nextafter(-FEASIBILITY_TOLERANCE, -1),))
        for bad in (math.nan, math.inf, -math.inf):
            with self.assertRaisesRegex(ValueError, "finite"):
                available_inventory((bad,))

    def test_custom_tolerance(self):
        self.assertEqual(available_inventory((-1e-6,), tolerance=1e-5), (0.0,))
        with self.assertRaises(ValueError):
            available_inventory((-1e-6,), tolerance=1e-8)


class StateDependentRuleTests(unittest.TestCase):
    history = (Shock(1, (0,), (1,)),)

    def test_scalar_rule_in_sample_path(self):
        rule = scalar_sd()
        zero = rule.evaluate(2, self.history, (0.0,))
        self.assertEqual(rule.evaluate(2, self.history, (RESIDUE,)), zero)
        self.assertEqual(rule.select(2, self.history, (RESIDUE,)), rule.select(2, self.history, (0.0,)))
        self.assertNotEqual(rule.evaluate(2, self.history, (4.0,)), zero)
        with self.assertRaises(ValueError):
            rule.evaluate(2, self.history, (VIOLATION,))

    def test_vector_rule_in_sample_path(self):
        rule = vector_sd()
        self.assertEqual(rule.select(1, (), (RESIDUE,)), rule.select(1, (), (0.0,)))
        self.assertEqual(rule.select(1, (), (RESIDUE,)).prices, (3,))
        self.assertEqual(rule.select(1, (), (4.0,)).prices, (5,))
        with self.assertRaises(ValueError):
            rule.select(1, (), (VIOLATION,))

    def test_out_of_sample_entry_point(self):
        # The causal controllers price from the simulated PreState through select_state.
        for rule, period, history in ((scalar_sd(), 2, self.history), (vector_sd(), 1, ())):
            with self.subTest(rule=type(rule).__name__):
                residue = rule.select_state(pre_state(period, (RESIDUE,), history))
                self.assertEqual(residue, rule.select_state(pre_state(period, (0.0,), history)))
                with self.assertRaises(ValueError):
                    rule.select_state(pre_state(period, (VIOLATION,), history))

    def test_exogenous_rules_ignore_availability(self):
        scalar = ScalarRule(((ScalarCoefficients(4, ()),),), ((3, 5),), FeatureScales(1, (1,), (1,), (1,)))
        vector = VectorRule((((VectorCoefficients(.5, ()), VectorCoefficients(.5, ())),),),
                            ((3, 5),), FeatureScales(1, (1,), (1,), (1,)))
        self.assertFalse(scalar.state_dependent or vector.state_dependent)
        self.assertEqual(scalar.select(1, (), (VIOLATION,)), scalar.select(1, ()))
        self.assertEqual(vector.select(1, (), (VIOLATION,)), vector.select(1, ()))


if __name__ == "__main__":
    unittest.main()
