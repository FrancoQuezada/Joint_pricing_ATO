"""Algorithm 2 pricing and ATO steps adapted to the v0 information structure."""

from dataclasses import dataclass
from math import fsum
from time import perf_counter

from .baseline import SolveOptions, SolveReport, solve_model
from .data import nonnegative, positive_int
from .solve_context import guard_build, solve_context, start_iteration
from .vector_ldr import VectorFit, _affine_variables, _extract_rule, _fit, _link_weights
from .vector_rule import VectorRule, catalog_argmax


METHOD = "IH-V-MANUSCRIPT-v0"


@dataclass(frozen=True)
class PricingStep:
    report: SolveReport
    rule: VectorRule | None
    weights: dict
    fixed_availability: dict
    weighted_revenue: float | None
    analytic_upper_bound: float
    passed: bool


@dataclass(frozen=True)
class IHStep:
    pricing: PricingStep
    operations: VectorFit
    net_improvement: float
    updated_state_weight_residual: float


@dataclass(frozen=True)
class IHResult:
    initial: VectorFit
    steps: tuple[IHStep, ...]
    stop_reason: str
    projected: VectorFit | None
    wall_seconds: float
    interrupted_pricing: PricingStep | None = None
    interrupted_operations: VectorFit | None = None


def price_step(tree, rule, decisions, available, options=SolveOptions()):
    """Maximize weighted revenue of fixed sales, with no demand bounds in this step."""
    from docplex.mp.model import Model

    guard_build()
    start = perf_counter()
    upper = fsum(m.probability * sales * catalog[-1]
                 for m in tree.post
                 for sales, catalog in zip(decisions.post[m.id].sales, rule.prices, strict=True))
    with Model(METHOD + "_pricing") as model:
        coefficients = _affine_variables(model, rule, fixed_gamma=False)
        weights = {}
        for node in tree.pre:
            rows = tuple(tuple(model.continuous_var(lb=0) for _ in catalog) for catalog in rule.prices)
            weights[node.id] = rows
            phi = rule.scales.history_features(node.period, node.history)
            normalized = tuple(b / s for b, s in zip(available[node.id], rule.scales.inventory, strict=True))
            _link_weights(model, rows, coefficients[node.period - 1], phi, normalized)
        model.maximize(model.sum(
            m.probability * sales * model.dot(row, catalog)
            for m in tree.post
            for sales, row, catalog in zip(decisions.post[m.id].sales, weights[m.parent],
                                           rule.prices, strict=True)
        ))
        incumbent, report = solve_model(model, options, pre_nodes=len(tree.pre),
                                        post_nodes=0, leaves=sum(m.period == tree.horizon for m in tree.post),
                                        construction_seconds=perf_counter() - start)
        if incumbent is None:
            return PricingStep(report, None, {}, available, None, upper, False)
        rule = _extract_rule(rule, coefficients, incumbent)
        values = {key: tuple(tuple(incumbent.get_value(w) for w in row) for row in rows)
                  for key, rows in weights.items()}

    replay = fsum(m.probability * sales * fsum(w * p for w, p in zip(row, prices, strict=True))
                  for m in tree.post
                  for sales, row, prices in zip(decisions.post[m.id].sales, values[m.parent],
                                                rule.prices, strict=True))
    passed = rule.simplex_identities().passed and abs(replay - report.objective) <= 1e-7
    passed &= replay <= upper + 1e-7 and (not report.optimal or abs(replay - upper) <= 1e-7)
    for node in tree.pre:
        selection = rule.select(node.period, node.history, available[node.id])
        passed &= not any(selection.outside_simplex)
        for actual, predicted in zip(values[node.id], selection.weights, strict=True):
            passed &= max(abs(a - b) for a, b in zip(actual, predicted, strict=True)) <= 1e-7
    return PricingStep(report, rule, values, available, replay, upper, passed)


def train_ih(instance, tree, initial, options=SolveOptions(), *, max_iterations=5,
             improvement_tolerance=1e-7, retain_partial=False, project=True):
    """Alternate the two LPs and project the last prices as in Algorithm 2."""
    positive_int(max_iterations, "Maximum iterations")
    nonnegative(improvement_tolerance, "Improvement tolerance")
    if (initial.rule is None or initial.rule.state_dependent or
            initial.verification is None or not initial.verification.passed):
        raise ValueError("IH needs a verified exogenous initialization")
    start = perf_counter()
    operations = initial
    rule = initial.rule.with_zero_inventory_coefficients()
    steps = []
    reason = "iteration_limit"
    interrupted_pricing = interrupted_operations = None
    for _ in range(max_iterations):
        start_iteration()
        pricing = price_step(tree, rule, operations.solution.decisions, operations.availability, options)
        if not retain_partial and not (pricing.passed and pricing.report.optimal):
            raise RuntimeError(f"IH pricing did not reach a verified LP optimum: {pricing.report.status}")
        if not pricing.passed:
            interrupted_pricing, reason = pricing, "pricing_unverified"
            break
        candidate = _fit(instance, tree, options, fixed_weights=pricing.weights)
        if candidate.verification is None or not candidate.verification.passed:
            if not retain_partial:
                raise RuntimeError(f"IH operations has no verified solution: {candidate.solution.report.status}")
            interrupted_pricing, interrupted_operations = pricing, candidate
            reason = "operations_unverified"
            break
        improvement = candidate.solution.report.objective - operations.solution.report.objective
        rule = pricing.rule
        residual = max(
            abs(a - b) for n in tree.pre
            for old, new in zip(pricing.weights[n.id],
                                rule.select(n.period, n.history, candidate.availability[n.id]).weights)
            for a, b in zip(old, new)
        )
        steps.append(IHStep(pricing, candidate, improvement, residual))
        context = solve_context.get()
        if context is not None:
            context.on_ih_step(steps[-1])
        operations = candidate
        if not pricing.report.optimal:
            reason = "pricing_not_optimal"
            break
        if not candidate.solution.report.optimal:
            reason = "operations_not_optimal"
            break
        if improvement < improvement_tolerance:
            reason = "operational_improvement_below_tolerance"
            break
    projected = None
    if steps and project:
        prices = {key: tuple(catalog_argmax(catalog, row, rule.tie_tolerance)[0]
                             for catalog, row in zip(rule.prices, weights, strict=True))
                  for key, weights in steps[-1].pricing.weights.items()}
        projected = _fit(instance, tree, options, projected=prices)
    return IHResult(initial, tuple(steps), reason, projected, perf_counter() - start,
                    interrupted_pricing, interrupted_operations)
