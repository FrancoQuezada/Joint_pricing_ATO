"""Independent checks for vector LP solutions using the shared physical replay."""

from dataclasses import dataclass
from math import fsum

from .solve_context import timed_verification
from .data import Instance, finite
from .solution import Decisions
from .tree import ScenarioTree
from .vector_rule import SimplexIdentities, VectorRule
from .verify import Verification, verify


@dataclass(frozen=True)
class VectorVerification:
    passed: bool
    physical: Verification
    availability_residual: float
    affine_residual: float
    probability_residual: float
    identities: SimplexIdentities | None
    training_sum_residual: float
    training_nonnegativity_residual: float


@timed_verification
def verify_vector(instance: Instance, tree: ScenarioTree, decisions: Decisions, objective: float,
                  availability: dict[str, tuple[float, ...]], rule: VectorRule | None,
                  *, tolerance: float = 1e-7, relaxed: bool = True,
                  require_identities: bool = True) -> VectorVerification:
    physical = verify(instance, tree, decisions, objective, feasibility_tolerance=tolerance,
                      relaxed_prices=relaxed)
    if availability.keys() != decisions.pre.keys():
        raise ValueError("Availability must cover every pre-decision node")
    if rule is not None and (len(rule.coefficients) != instance.horizon
                             or rule.prices != tuple(product.prices for product in instance.products)):
        raise ValueError("Rule horizon and catalogs must match the instance")
    rebuilt = {row.pre_node: row.available for row in physical.ledger.values()}
    parents = {node.id: node for node in tree.pre}
    post_mass = {node.id: node.probability for node in tree.post}
    conditional_by_parent = {node.id: [] for node in tree.pre}
    probability_error = 0.0
    for event in tree.post:
        conditional_by_parent[event.parent].append(event.conditional_probability)
        expected = parents[event.parent].probability * event.conditional_probability
        probability_error = max(probability_error, abs(event.probability - expected))
    state_error = affine_error = sum_error = nonnegativity_error = 0.0
    for node in tree.pre:
        expected = 1.0 if node.previous is None else post_mass[node.previous]
        probability_error = max(probability_error, abs(expected - node.probability),
                                abs(1 - fsum(conditional_by_parent[node.id])))
        values = availability[node.id]
        for actual, expected in zip(values, rebuilt[node.id], strict=True):
            finite(actual, "Model availability")
            state_error = max(state_error, -actual, abs(actual - expected))
        if rule is not None:
            # Replay from reconstructed inventory. Only tiny negative numerical residues
            # can be rounded here, and they remain measured by the physical check.
            state = tuple(max(0.0, value) for value in rebuilt[node.id])
            selection = rule.select(node.period, node.history, state)
            sum_error = max(sum_error, *selection.sum_residuals)
            nonnegativity_error = max(nonnegativity_error, *selection.nonnegativity_residuals)
            for predicted, recorded in zip(selection.weights, decisions.pre[node.id].price_weights, strict=True):
                for weight, actual in zip(predicted, recorded, strict=True):
                    affine_error = max(affine_error, abs(weight - actual))
    identities = None if rule is None else rule.simplex_identities(tolerance)
    passed = (physical.passed and max(state_error, affine_error, sum_error, nonnegativity_error) <= tolerance
              and probability_error <= 1e-12
              and (not require_identities or identities is None or identities.passed))
    return VectorVerification(passed, physical, state_error, affine_error, probability_error,
                              identities, sum_error, nonnegativity_error)
