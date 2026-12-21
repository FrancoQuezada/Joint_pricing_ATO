"""Vector LDR training and exogenous-price replay on a finite tree."""

from dataclasses import dataclass, replace
from time import perf_counter

from .baseline import SolveOptions, SolveResult, build_model, solve
from .data import Instance, nonnegative, positive_int
from .tree import ScenarioTree
from .vector_rule import FeatureScales, PriceSelection, VectorCoefficients, VectorRule
from .vector_verify import VectorVerification, verify_vector


@dataclass(frozen=True)
class VectorFit:
    solution: SolveResult
    rule: VectorRule | None
    availability: dict[str, tuple[float, ...]]
    verification: VectorVerification | None
    integer_variables: int
    binary_variables: int
    wall_seconds: float


@dataclass(frozen=True)
class BlockResult:
    iteration: int
    block: str
    input_objective: float
    input_check: VectorVerification
    result: VectorFit
    fixed_residual: float | None
    accepted: bool


@dataclass(frozen=True)
class Alternation:
    best: VectorFit
    initial: VectorFit
    steps: tuple[BlockResult, ...]
    stop_reason: str
    improvement_tolerance: float
    max_iterations: int


def _fit(instance, tree, options, *, template=None, fixed_gamma=False, fixed_state=None,
         projected=None):
    """Use one physical LP for free weights, either affine block, or projected prices."""
    if template is not None and template.state_dependent and not fixed_gamma and fixed_state is None:
        raise ValueError("An SD block must fix either inventory coefficients or availability")
    start = perf_counter()
    with build_model(instance, tree, continuous_prices=True) as formulation:
        model = formulation.model
        coefficients = None
        if template is not None:
            def free():
                return model.continuous_var(lb=-model.infinity)

            coefficients = tuple(
                tuple(
                    tuple((free(), tuple(free() for _ in c.beta),
                           c.gamma if fixed_gamma else tuple(free() for _ in c.gamma))
                          for c in row)
                    for row in stage
                )
                for stage in template.coefficients
            )
            for node in tree.pre:
                phi = template.scales.history_features(node.period, node.history)
                available = formulation.available[node.id]
                if fixed_state is not None:
                    for variable, target in zip(available, fixed_state[node.id], strict=True):
                        model.add_constraint(variable == target)
                    available = fixed_state[node.id]
                normalized = tuple(value / scale for value, scale in
                                   zip(available, template.scales.inventory, strict=True))
                for weights, row in zip(formulation.price_weights[node.id],
                                        coefficients[node.period - 1]):
                    for weight, (alpha, beta, gamma) in zip(weights, row):
                        value = alpha + model.dot(beta, phi)
                        value += model.sum(g * b for g, b in zip(gamma, normalized))
                        model.add_constraint(weight == value)
        if projected is not None:
            for node in tree.pre:
                for weights, product, price in zip(formulation.price_weights[node.id],
                                                   instance.products, projected[node.id].prices):
                    for variable, candidate in zip(weights, product.prices):
                        variable.lb = variable.ub = float(candidate == price)

        integers, binaries = model.number_of_integer_variables, model.number_of_binary_variables
        if integers or binaries:
            raise RuntimeError("Vector LDR training and projected replay require a pure LP")
        solution = solve(formulation, options)
        rule = check = None
        availability = {}
        if solution.decisions is not None:
            def value(expr):
                return expr if isinstance(expr, (float, int)) else model.solution.get_value(expr)

            availability = {key: tuple(value(expr) for expr in row)
                            for key, row in formulation.available.items()}
            if coefficients is not None:
                rule = replace(template, coefficients=tuple(
                    tuple(tuple(VectorCoefficients(value(a), tuple(map(value, b)), tuple(map(value, g)))
                                for a, b, g in row) for row in stage)
                    for stage in coefficients
                ))
            check = verify_vector(instance, tree, solution.decisions, solution.report.objective,
                                  availability, rule, relaxed=projected is None)
    return VectorFit(solution, rule, availability, check, integers, binaries, perf_counter() - start)


def free_relaxation(instance: Instance, tree: ScenarioTree,
                    options: SolveOptions = SolveOptions()) -> VectorFit:
    return _fit(instance, tree, options)


def train_e(instance: Instance, tree: ScenarioTree, options: SolveOptions = SolveOptions(),
            *, scales: FeatureScales | None = None, tie_tolerance: float = 1e-8) -> VectorFit:
    scales = FeatureScales.unit(instance) if scales is None else scales
    prices = tuple(product.prices for product in instance.products)
    if len(scales.delta) != len(prices) or len(scales.lead) != len(instance.bom):
        raise ValueError("Feature scales must match the instance dimensions")
    block_width = len(scales.delta) + len(scales.lead) + 1
    template = VectorRule(
        tuple(tuple(tuple(VectorCoefficients(0.0, (0.0,) * (block_width * t))
                          for _ in catalog) for catalog in prices)
              for t in range(instance.horizon)),
        prices, scales, tie_tolerance=tie_tolerance,
    )
    return _fit(instance, tree, options, template=template, fixed_gamma=True)


def project_e(instance: Instance, tree: ScenarioTree, rule: VectorRule,
              options: SolveOptions = SolveOptions()) -> tuple[VectorFit, dict[str, PriceSelection]]:
    if rule.state_dependent:
        raise ValueError("An SD selector requires endogenous states throughout the continuation")
    if rule.prices != tuple(product.prices for product in instance.products):
        raise ValueError("Rule catalogs do not match the instance")
    selections = {node.id: rule.select(node.period, node.history) for node in tree.pre}
    return _fit(instance, tree, options, projected=selections), selections


def train_sd(instance: Instance, tree: ScenarioTree, initial_e: VectorFit,
             options: SolveOptions = SolveOptions(), *, max_iterations: int = 5,
             improvement_tolerance: float = 1e-7) -> Alternation:
    positive_int(max_iterations, "Maximum iterations")
    nonnegative(improvement_tolerance, "Improvement tolerance")
    if (initial_e.rule is None or initial_e.rule.state_dependent
            or initial_e.solution.decisions is None):
        raise ValueError("SD initialization requires an E-LDR-V incumbent")
    current = replace(initial_e, rule=initial_e.rule.with_zero_inventory_coefficients())
    seed = current
    best = current
    steps = []
    reason = "iteration_limit"
    for iteration in range(1, max_iterations + 1):
        previous = current.solution.report.objective
        for block in ("A", "B"):
            incumbent = current.solution
            input_check = verify_vector(instance, tree, incumbent.decisions, incumbent.report.objective,
                                        current.availability, current.rule)
            if not input_check.passed:
                raise ValueError("The SD incumbent violates the joint rule or physical constraints")
            candidate = _fit(instance, tree, options, template=current.rule, fixed_gamma=block == "A",
                             fixed_state=current.availability if block == "B" else None)
            objective = candidate.solution.report.objective
            fixed_residual = None
            if candidate.rule is not None:
                if block == "A":
                    fixed_residual = max(
                        abs(g - old_g)
                        for stage, old_stage in zip(candidate.rule.coefficients, current.rule.coefficients)
                        for row, old_row in zip(stage, old_stage)
                        for c, old_c in zip(row, old_row)
                        for g, old_g in zip(c.gamma, old_c.gamma)
                    )
                else:
                    fixed_residual = max(
                        abs(b - old_b)
                        for key, row in candidate.availability.items()
                        for b, old_b in zip(row, current.availability[key])
                    )
            accepted = (candidate.verification is not None and candidate.verification.passed
                        and fixed_residual is not None and fixed_residual <= 1e-7
                        and objective + improvement_tolerance >= incumbent.report.objective)
            steps.append(BlockResult(iteration, block, incumbent.report.objective, input_check,
                                     candidate, fixed_residual, accepted))
            if not accepted or not candidate.solution.report.optimal:
                reason = "incomplete_block" if not candidate.solution.report.optimal else "rejected_block"
            if accepted:
                current = candidate
                if objective >= best.solution.report.objective:
                    best = candidate
            if reason != "iteration_limit":
                return Alternation(best, seed, tuple(steps), reason, improvement_tolerance, max_iterations)
        if current.solution.report.objective - previous <= improvement_tolerance:
            reason = "stagnation"
            break
    return Alternation(best, seed, tuple(steps), reason, improvement_tolerance, max_iterations)
