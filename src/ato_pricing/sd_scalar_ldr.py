"""State-dependent scalar training through alternating continuous blocks."""

from dataclasses import dataclass, replace
from random import Random
from time import perf_counter

from .solve_context import start_iteration
from .baseline import SolveOptions
from .data import Instance, nonnegative, positive_int
from .scalar_ldr import ScalarFit, _fit, check_price_interval
from .scalar_rule import ScalarRule
from .scalar_verify import verify_scalar
from .tree import ScenarioTree

FEASIBILITY_TOLERANCE = 1e-7
OPERATIONAL_BLOCKS = {"AO-LP": ("operation",), "AO-QP": ("QP",), "AO-CVX": ("LB", "UB")}


@dataclass(frozen=True)
class SDInitialization:
    name: str
    proposed_rule: ScalarRule
    fit: ScalarFit
    recovery_seconds: float


@dataclass(frozen=True)
class SDBlock:
    fit: ScalarFit
    admissible: bool
    fixed_residual: float | None
    availability_change: float | None


@dataclass(frozen=True)
class SDIteration:
    iteration: int
    input_profit: float
    operational: tuple[SDBlock, ...]
    selected_operation: str | None
    pricing: SDBlock
    accepted_pricing: bool
    output_profit: float
    linked_pre_nodes_in_lp: int


@dataclass(frozen=True)
class SDRun:
    method: str
    initialization: str
    best: ScalarFit | None
    iterations: tuple[SDIteration, ...]
    stop_reason: str
    wall_seconds: float


@dataclass(frozen=True)
class SDTraining:
    seed: int
    perturbation: float
    block_time_limit: float
    max_iterations: int
    improvement_tolerance: float
    initializations: tuple[SDInitialization, ...]
    runs: tuple[SDRun, ...]


def _verified(fit: ScalarFit) -> bool:
    return fit.verification is not None and fit.verification.passed


def _with_inventory(rule, get_gamma):
    count = len(rule.scales.inventory)
    return replace(rule, coefficients=tuple(
        tuple(replace(c, gamma=tuple(get_gamma() for _ in range(count))) for c in row)
        for row in rule.coefficients
    ))


def recover_initialization(instance: Instance, tree: ScenarioTree, name: str, initial: ScalarFit,
                           proposed: ScalarRule, options: SolveOptions) -> SDInitialization:
    """Hold operations and proposed gamma fixed while repairing intercepts and exogenous slopes."""
    if not _verified(initial) or not proposed.state_dependent:
        raise ValueError("Recovery requires verified operations and proposed inventory coefficients")
    proposed.validate_for(instance)
    fit = _fit(instance, tree, options, "pricing", rule=proposed, fixed_gamma=True,
               fixed_operations=initial.solution.decisions,
               fixed_availability=initial.verification.availability)
    return SDInitialization(name, proposed, fit, fit.wall_seconds)


def _distance(before, after):
    return max(abs(a - b) for key, row in before.items()
               for a, b in zip(row, after[key], strict=True))


def _assess(incumbent, candidate, tolerance, *, pricing=False, fixed_prices=False):
    if not _verified(candidate):
        return SDBlock(candidate, False, None, None)
    movement = _distance(incumbent.verification.availability, candidate.verification.availability)
    residual = 0.0
    if pricing:
        first = incumbent.solution.decisions
        second = candidate.solution.decisions
        orders = _distance({key: row.orders for key, row in first.pre.items()},
                           {key: row.orders for key, row in second.pre.items()})
        closing = _distance({key: row.inventory for key, row in first.post.items()},
                            {key: row.inventory for key, row in second.post.items()})
        sales = _distance({key: row.sales for key, row in first.post.items()},
                          {key: row.sales for key, row in second.post.items()})
        residual = max(movement, orders, closing, sales)
    elif incumbent.rule != candidate.rule:
        raise RuntimeError("An operational block changed the fixed rule")
    elif fixed_prices:
        residual = _distance(incumbent.prices, candidate.prices)
    admissible = (residual <= FEASIBILITY_TOLERANCE
                  and candidate.real_profit + tolerance >= incumbent.real_profit)
    return SDBlock(candidate, admissible, residual, movement)


def run_sd(instance: Instance, tree: ScenarioTree, method: str, initialization: SDInitialization,
           options: SolveOptions, *, max_iterations: int = 3,
           improvement_tolerance: float = 1e-7) -> SDRun:
    positive_int(max_iterations, "Maximum iterations")
    nonnegative(improvement_tolerance, "Improvement tolerance")
    if method not in OPERATIONAL_BLOCKS:
        raise ValueError("Choose AO-LP, AO-QP or AO-CVX")
    start = perf_counter()
    incumbent = initialization.fit
    if not _verified(incumbent):
        return SDRun(method, initialization.name, None, (), "invalid_initialization", perf_counter() - start)
    if method != "AO-LP" and not check_price_interval(instance, tree).compatible:
        return SDRun(method, initialization.name, incumbent, (), "inapplicable_clipped_demand",
                     perf_counter() - start)
    verified = verify_scalar(instance, tree, incumbent.solution.decisions, incumbent.prices,
                             incumbent.real_profit, rule=incumbent.rule)
    if not verified.passed or not incumbent.rule.state_dependent:
        raise ValueError("SD starting operations and coefficients must pass independent replay")
    best = incumbent
    iterations = []
    reason = "iteration_limit"
    for iteration in range(1, max_iterations + 1):
        start_iteration()
        previous = incumbent
        lp = method == "AO-LP"
        linked = sum(any(any(c.gamma) for c in previous.rule.coefficients[n.period - 1])
                     for n in tree.pre) if lp else 0
        operational = []
        for block in OPERATIONAL_BLOCKS[method]:
            result = _fit(instance, tree, options, block, rule=previous.rule, fixed_coefficients=True,
                          fixed_prices=previous.prices if lp else None)
            operational.append(_assess(previous, result, improvement_tolerance, fixed_prices=lp))
        # A surrogate may change operations while reporting a spurious gain at
        # numerical tolerance. Retain the incumbent on such surrogate ties.
        if method == "AO-CVX":
            candidates = [b.fit for b in operational if b.admissible
                          and b.fit.real_profit - previous.real_profit > improvement_tolerance]
        else:
            candidates = [b.fit for b in operational if b.admissible and b.fit.real_profit >= previous.real_profit]
        chosen = max(candidates, key=lambda fit: fit.real_profit, default=None)
        incumbent = chosen if chosen is not None else previous
        if incumbent.real_profit > best.real_profit:
            best = incumbent
        pricing = _fit(instance, tree, options, "pricing", rule=incumbent.rule,
                       fixed_operations=incumbent.solution.decisions,
                       fixed_availability=incumbent.verification.availability)
        price_step = _assess(incumbent, pricing, improvement_tolerance, pricing=True)
        if price_step.admissible:
            incumbent = pricing
            if pricing.real_profit >= best.real_profit:
                best = pricing
        iterations.append(SDIteration(iteration, previous.real_profit, tuple(operational),
                                      chosen.method if chosen is not None else None,
                                      price_step, price_step.admissible, incumbent.real_profit, linked))
        if not price_step.admissible or not pricing.solution.report.optimal:
            reason = "pricing_rejected" if pricing.solution.report.optimal else "pricing_incomplete"
            break
        if incumbent.real_profit - previous.real_profit <= improvement_tolerance:
            limited = any(not b.fit.solution.report.optimal for b in operational)
            reason = "stagnation_with_incomplete_operation" if limited else "stagnation"
            break
    return SDRun(method, initialization.name, best, tuple(iterations), reason, perf_counter() - start)


def train_sd_scalar(instance: Instance, tree: ScenarioTree, initial_e: ScalarFit,
                    options: SolveOptions, *, seed: int = 317, perturbation: float = .05,
                    max_iterations: int = 3, improvement_tolerance: float = 1e-7,
                    methods: tuple[str, ...] = tuple(OPERATIONAL_BLOCKS),
                    initializations: tuple[str, ...] = ("E-gamma-zero", "negative", "perturbed")) -> SDTraining:
    positive_int(max_iterations, "Maximum iterations")
    nonnegative(perturbation, "Inventory coefficient perturbation")
    nonnegative(improvement_tolerance, "Improvement tolerance")
    if not _verified(initial_e) or initial_e.rule is None or initial_e.rule.state_dependent:
        raise ValueError("SD training requires a verified E-LDR-S solution")
    if type(seed) is not int:
        raise ValueError("Initialization seed must be an integer")
    zero_rule = _with_inventory(initial_e.rule, lambda: 0.0)
    zero_check = verify_scalar(instance, tree, initial_e.solution.decisions, initial_e.prices,
                               initial_e.real_profit, rule=zero_rule)
    if not zero_check.passed:
        raise ValueError("The zero-gamma embedding failed verification")
    zero = SDInitialization("E-gamma-zero", zero_rule,
                            replace(initial_e, rule=zero_rule, verification=zero_check), 0.0)
    rng = Random(seed)
    negative = _with_inventory(initial_e.rule, lambda: -perturbation)
    random = _with_inventory(initial_e.rule, lambda: rng.uniform(-perturbation, perturbation))
    proposals = {"negative": negative, "perturbed": random}
    starts = (zero, *(recover_initialization(instance, tree, name, zero.fit, proposals[name], options)
                      for name in initializations if name != zero.name))
    runs = tuple(run_sd(instance, tree, method, init, options, max_iterations=max_iterations,
                        improvement_tolerance=improvement_tolerance)
                 for method in methods for init in starts)
    return SDTraining(seed, perturbation, options.time_limit, max_iterations, improvement_tolerance,
                      starts, runs)
