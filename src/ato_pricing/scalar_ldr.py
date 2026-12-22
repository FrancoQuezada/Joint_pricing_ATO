"""E-LDR-S global QP, convex revenue bounds and alternating LP training."""

from dataclasses import dataclass, replace
from math import fsum
from time import perf_counter

from .solve_context import guard_build, start_iteration, verified_fit
from .baseline import SolveOptions, SolveResult, build_model, solve
from .data import Instance, demand, nonnegative, positive_int
from .scalar_rule import ScalarCoefficients, ScalarRule, ScalarSelection
from .scalar_verify import ScalarVerification, verify_scalar
from .tree import ScenarioTree
from .vector_rule import FeatureScales


@dataclass(frozen=True)
class IntervalCheck:
    compatible: bool
    minimum_raw_demand: float
    post_node: str
    product: int
    upper_price: float


@dataclass(frozen=True)
class ScalarFit:
    method: str
    solution: SolveResult
    rule: ScalarRule | None
    prices: dict[str, tuple[float, ...]]
    lost_sales: dict[str, tuple[float, ...]] | None
    verification: ScalarVerification | None
    integer_variables: int
    binary_variables: int
    quadratic_constraints: int
    optimality_target: int | None
    cplex_problem_type: str
    wall_seconds: float

    @property
    def real_profit(self) -> float | None:
        return self.verification.physical.recomputed_objective if self.verification is not None else None


@dataclass(frozen=True)
class ScalarStep:
    iteration: int
    block: ScalarFit
    previous_profit: float
    fixed_residual: float | None
    accepted: bool


@dataclass(frozen=True)
class ScalarRun:
    initialization: str
    initial: ScalarFit
    best: ScalarFit | None
    steps: tuple[ScalarStep, ...]
    stop_reason: str
    wall_seconds: float


def _demand_terms(product, event, index):
    return event.shock.epsilon * product.a + event.shock.delta[index], event.shock.epsilon * product.b


def check_price_interval(instance: Instance, tree: ScenarioTree) -> IntervalCheck:
    tree.validate_for(instance)
    candidates = []
    for m in tree.post:
        for j, product in enumerate(instance.products):
            intercept, slope = _demand_terms(product, m, j)
            upper = product.prices[-1]
            candidates.append((intercept - slope * upper, m.id, j, upper))
    minimum, node, product, upper = min(candidates)
    return IntervalCheck(minimum >= 0, minimum, node, product, upper)


def constant_rule(instance: Instance, scales: FeatureScales, position: str) -> ScalarRule:
    fractions = {"min": 0.0, "mid": 0.5, "max": 1.0}
    catalogs = tuple(p.prices for p in instance.products)
    width = 1 + len(scales.delta) + len(scales.lead)
    rule = ScalarRule(tuple(
        tuple(ScalarCoefficients(row[0] + fractions[position] * (row[-1] - row[0]),
                                 (0.0,) * (width * t)) for row in catalogs)
        for t in range(instance.horizon)
    ), catalogs, scales)
    rule.validate_for(instance)
    return rule


def _fit(instance, tree, options, method, *, rule=None, fixed_prices=None, fixed_operations=None,
         fixed_coefficients=False, fixed_gamma=False, fixed_availability=None, free_prices=False):
    sd = rule is not None and rule.state_dependent
    if sd and not fixed_coefficients and fixed_availability is None:
        raise ValueError("An SD block must fix the coefficients or availability")
    if fixed_availability is not None and fixed_operations is None:
        raise ValueError("Fixed availability requires the matching operational decisions")
    if sd and method in ("QP", "LB", "UB") and not check_price_interval(instance, tree).compatible:
        raise ValueError("This SD QP requires nonnegative raw demand on the full price interval")
    target = {"QP": 3, "LB": 1, "UB": 1}.get(method)
    bound = method if method in ("LB", "UB") else None
    guard_build()
    start = perf_counter()
    with build_model(instance, tree, operations_only=True) as formulation:
        model = formulation.model
        coefficients = None
        prices = fixed_prices
        if free_prices:
            prices = {n.id: tuple(model.continuous_var(lb=p.prices[0], ub=p.prices[-1])
                                  for p in instance.products) for n in tree.pre}
        elif prices is None or sd:
            def free():
                return model.continuous_var(lb=-model.infinity)

            coefficients = tuple(tuple(
                (c.alpha, c.beta, c.gamma) if fixed_coefficients else
                (free(), tuple(free() for _ in c.beta),
                 c.gamma if fixed_gamma else tuple(free() for _ in c.gamma))
                for c in row
            ) for row in rule.coefficients)
            prices = {}
            for n in tree.pre:
                phi = rule.scales.history_features(n.period, n.history)
                row = tuple(model.continuous_var(lb=p.prices[0], ub=p.prices[-1])
                            for p in instance.products)
                state = ()
                if sd:
                    available = formulation.available[n.id]
                    if fixed_availability is not None:
                        for expr, value in zip(available, fixed_availability[n.id], strict=True):
                            model.add_constraint(expr == value)
                        available = fixed_availability[n.id]
                    state = tuple(value / scale for value, scale
                                  in zip(available, rule.scales.inventory, strict=True))
                for j, (price, (alpha, beta, gamma)) in enumerate(zip(row, coefficients[n.period - 1])):
                    exogenous = (fsum(b * x for b, x in zip(beta, phi, strict=True))
                                 if fixed_coefficients else model.dot(beta, phi))
                    inventory_term = model.sum(g * b for g, b in zip(gamma, state, strict=True))
                    model.add_constraint(price == alpha + exogenous + inventory_term)
                    if fixed_prices is not None:
                        model.add_constraint(price == fixed_prices[n.id][j])
                prices[n.id] = row

        lost_vars = {} if bound else None
        revenues = []
        for m in tree.post:
            if bound:
                lost_vars[m.id] = tuple(model.continuous_var() for _ in instance.products)
            for j, product in enumerate(instance.products):
                price = prices[m.parent][j]
                sale = formulation.sales[m.id][j]
                intercept, slope = _demand_terms(product, m, j)
                if method in ("operation", "projected"):
                    realized_price = fixed_prices[m.parent][j]
                    sale.ub = demand(product, realized_price, m.shock.epsilon, m.shock.delta[j])
                    revenue = realized_price * sale
                elif method == "pricing":
                    quantity = fixed_operations.post[m.id].sales[j]
                    if quantity > 0:
                        model.add_constraint(quantity <= intercept - slope * price)
                    revenue = quantity * price
                elif bound:
                    lost = lost_vars[m.id][j]
                    model.add_constraint(sale + lost == intercept - slope * price)
                    multiplier = product.prices[-1] if bound == "LB" else product.prices[0]
                    revenue = intercept * price - slope * price * price - multiplier * lost
                else:
                    model.add_constraint(sale <= intercept - slope * price)
                    revenue = price * sale
                revenues.append(m.probability * revenue)

        if fixed_operations is not None:
            for n in tree.pre:
                for variable, value in zip(formulation.orders[n.id], fixed_operations.pre[n.id].orders):
                    model.add_constraint(variable == value)
            for m in tree.post:
                action = fixed_operations.post[m.id]
                for variables, values in ((formulation.sales[m.id], action.sales),
                                          (formulation.inventory[m.id], action.inventory)):
                    for variable, value in zip(variables, values):
                        model.add_constraint(variable == value)
        model.maximize(model.sum(revenues) - formulation.costs)
        integers, binaries = model.number_of_integer_variables, model.number_of_binary_variables
        quadratic = model.number_of_quadratic_constraints
        if integers or binaries or quadratic:
            raise RuntimeError("Scalar training requires continuous variables and linear constraints")
        result = solve(formulation, options, optimality_target=target,
                       construction_seconds=perf_counter() - start)
        engine = model.get_cplex()
        problem_type = engine.problem_type[engine.get_problem_type()]
        applied_target = model.parameters.optimalitytarget.get() if target is not None else None
        check, lost_values, price_values = None, None, {}
        solved_rule = rule
        if result.decisions is not None:
            def value(expr):
                return expr if isinstance(expr, (float, int)) else model.solution.get_value(expr)

            price_values = {key: tuple(value(p) for p in row) for key, row in prices.items()}
            if coefficients is not None:
                solved_rule = replace(rule, coefficients=tuple(
                    tuple(ScalarCoefficients(value(a), tuple(map(value, b)), tuple(map(value, g)))
                          for a, b, g in row)
                    for row in coefficients
                ))
            if bound:
                lost_values = {key: tuple(map(value, row)) for key, row in lost_vars.items()}
                real = fsum(m.probability * p * y for m in tree.post
                            for p, y in zip(price_values[m.parent], result.decisions.post[m.id].sales))
                real -= value(formulation.costs)
            else:
                real = result.report.objective
            check = verify_scalar(instance, tree, result.decisions, price_values, real,
                                  rule=solved_rule, bound=bound, lost_sales=lost_values,
                                  optimized_objective=result.report.objective)
    return verified_fit(ScalarFit(method, result, solved_rule, price_values, lost_values, check,
                     integers, binaries, quadratic, applied_target, problem_type, perf_counter() - start))


def train_qp(instance: Instance, tree: ScenarioTree, method: str,
             options: SolveOptions = SolveOptions(), *, scales: FeatureScales | None = None) -> ScalarFit:
    if method not in ("QP", "LB", "UB"):
        raise ValueError("Use QP, LB or UB")
    check = check_price_interval(instance, tree)
    if not check.compatible:
        raise ValueError(f"{method}: negative raw demand at {check.post_node}, product {check.product}, "
                         f"price {check.upper_price}: {check.minimum_raw_demand}")
    rule = constant_rule(instance, scales or FeatureScales.unit(instance), "mid")
    return _fit(instance, tree, options, method, rule=rule)


def train_free_scalar(instance: Instance, tree: ScenarioTree, method: str,
                      options: SolveOptions = SolveOptions()) -> ScalarFit:
    """Scalar price per observable node with the same physical constraints and interval."""
    if method not in ("QP", "UB"):
        raise ValueError("The unrestricted scalar reference supports QP and UB")
    interval = check_price_interval(instance, tree)
    if not interval.compatible:
        raise ValueError(f"{method}: demand is negative on the price interval at {interval.post_node}")
    return _fit(instance, tree, options, method, free_prices=True)


def train_ao(instance: Instance, tree: ScenarioTree, options: SolveOptions = SolveOptions(),
             *, scales: FeatureScales | None = None, max_iterations: int = 12,
             improvement_tolerance: float = 1e-7,
             positions: tuple[str, ...] = ("min", "mid", "max")) -> tuple[ScalarRun, ...]:
    positive_int(max_iterations, "Maximum iterations")
    nonnegative(improvement_tolerance, "Improvement tolerance")
    runs = []
    for position in positions:
        start = perf_counter()
        rule = constant_rule(instance, scales or FeatureScales.unit(instance), position)
        fixed = {n.id: rule.evaluate(n.period, n.history) for n in tree.pre}
        initial = _fit(instance, tree, options, "operation", rule=rule, fixed_prices=fixed)
        if initial.verification is None or not initial.verification.passed:
            runs.append(ScalarRun(position, initial, None, (), "invalid_initialization", perf_counter() - start))
            continue
        best = current = initial
        steps = []
        reason = "iteration_limit" if initial.solution.report.optimal else "incomplete_initialization"
        for iteration in range(1, max_iterations + 1):
            if reason != "iteration_limit":
                break
            start_iteration()
            previous = current.real_profit
            for block in ("pricing", "operation"):
                # The verified current solution embeds in the next LP by fixing its own data.
                if block == "pricing":
                    candidate = _fit(instance, tree, options, block, rule=current.rule,
                                     fixed_operations=current.solution.decisions)
                else:
                    candidate = _fit(instance, tree, options, block, rule=current.rule,
                                     fixed_prices=current.prices)
                fixed_residual = None
                if candidate.solution.decisions is not None:
                    if block == "pricing":
                        before = current.solution.decisions
                        after = candidate.solution.decisions
                        vectors = [(row.orders, after.pre[key].orders) for key, row in before.pre.items()]
                        for key, row in before.post.items():
                            actual = after.post[key]
                            vectors.extend(((row.sales, actual.sales), (row.inventory, actual.inventory)))
                    else:
                        vectors = [(row, candidate.prices[key]) for key, row in current.prices.items()]
                    fixed_residual = max(abs(a - b) for old, new in vectors
                                         for a, b in zip(old, new, strict=True))
                accepted = (candidate.verification is not None and candidate.verification.passed
                            and fixed_residual is not None and fixed_residual <= 1e-7
                            and candidate.real_profit + improvement_tolerance >= current.real_profit)
                steps.append(ScalarStep(iteration, candidate, current.real_profit, fixed_residual, accepted))
                if accepted:
                    current = candidate
                    if candidate.real_profit >= best.real_profit:
                        best = candidate
                if not accepted or not candidate.solution.report.optimal:
                    reason = "incomplete_block" if not candidate.solution.report.optimal else "rejected_block"
                    break
            if reason == "iteration_limit" and current.real_profit - previous <= improvement_tolerance:
                reason = "stagnation"
        runs.append(ScalarRun(position, initial, best, tuple(steps), reason, perf_counter() - start))
    return tuple(runs)


def project_scalar(instance: Instance, tree: ScenarioTree, rule: ScalarRule,
                   options: SolveOptions = SolveOptions()) -> tuple[ScalarFit, dict[str, ScalarSelection]]:
    if rule.state_dependent:
        raise ValueError("Project SD prices from each realized state with a causal controller")
    rule.validate_for(instance)
    selections = {n.id: rule.select(n.period, n.history) for n in tree.pre}
    projected = _fit(instance, tree, options, "projected",
                     fixed_prices={key: entry.prices for key, entry in selections.items()})
    return projected, selections
