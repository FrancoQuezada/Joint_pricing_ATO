"""Replay scalar decisions using the independent physical and economic ledger."""

from dataclasses import dataclass
from math import fsum, isclose

from .solve_context import timed_verification
from .data import Instance, finite
from .scalar_rule import ScalarRule
from .solution import Decisions
from .tree import ScenarioTree
from .verify import Verification, verify


@dataclass(frozen=True)
class ScalarVerification:
    passed: bool
    physical: Verification
    price_replay_residual: float
    lost_sales_residual: float | None
    envelope_residual: float | None
    approximate_objective_residual: float | None
    approximate_objective: float | None

    @property
    def availability(self) -> dict[str, tuple[float, ...]]:
        return {row.pre_node: row.available for row in self.physical.ledger.values()}


@timed_verification
def verify_scalar(instance: Instance, tree: ScenarioTree, decisions: Decisions,
                  prices: dict[str, tuple[float, ...]], real_objective: float,
                  *, rule: ScalarRule | None, bound: str | None = None,
                  lost_sales: dict[str, tuple[float, ...]] | None = None,
                  optimized_objective: float | None = None) -> ScalarVerification:
    check = verify(instance, tree, decisions, real_objective, scalar_prices=prices)
    tolerance = check.feasibility_tolerance
    replay_error = 0.0
    if rule is not None:
        rule.validate_for(instance)
        availability = {row.pre_node: row.available for row in check.ledger.values()}
        for n in tree.pre:
            # The physical verifier still measures any negative inventory residue.
            nonnegative_state = tuple(max(0.0, value) for value in availability[n.id])
            expected = rule.evaluate(n.period, n.history, nonnegative_state)
            replay_error = max(replay_error, *(abs(a - b) for a, b in zip(expected, prices[n.id])))
    if bound is None:
        return ScalarVerification(check.passed and replay_error <= tolerance, check,
                                  replay_error, None, None, None, None)

    if bound not in ("LB", "UB") or lost_sales is None or lost_sales.keys() != check.ledger.keys():
        raise ValueError("The convex objective requires a lost-sales vector per post-event node")
    finite(optimized_objective, "Optimized convex objective")
    identity_error = envelope_error = 0.0
    profits = []
    for node in tree.post:
        row = check.ledger[node.id]
        revenues = []
        for j, (product, lost, price, sales) in enumerate(zip(
                instance.products, lost_sales[node.id], row.prices, row.sales, strict=True)):
            finite(lost, "Lost sales")
            intercept = node.shock.epsilon * product.a + node.shock.delta[j]
            slope = node.shock.epsilon * product.b
            if intercept - slope * product.prices[-1] < 0:
                raise ValueError("The convex identity requires nonnegative raw demand on the interval")
            raw = intercept - slope * price
            gross = price * raw
            actual = price * sales
            lower = gross - product.prices[-1] * lost
            upper = gross - product.prices[0] * lost
            identity_error = max(identity_error, -lost, abs(raw - sales - lost),
                                 abs(actual - (gross - price * lost)))
            envelope_error = max(envelope_error, lower - actual, actual - upper)
            revenues.append(lower if bound == "LB" else upper)
        profits.append(node.probability * (fsum(revenues) - row.purchases - row.holding))
    approximate = fsum(profits)
    matches = isclose(approximate, optimized_objective,
                      rel_tol=check.objective_relative_tolerance,
                      abs_tol=check.objective_absolute_tolerance)
    return ScalarVerification(
        check.passed and max(identity_error, envelope_error, replay_error) <= tolerance and matches,
        check, replay_error, identity_error, envelope_error,
        abs(optimized_objective - approximate), approximate,
    )
