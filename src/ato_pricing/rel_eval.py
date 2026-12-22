"""REL-EVAL on the v0 tree and its causal rolling-horizon adaptation."""

from dataclasses import dataclass, replace
from time import perf_counter

from .baseline import SolveOptions, SolveReport, build_model, solve
from .data import finite, nonnegative
from .ms_rh import RollingHorizonController
from .simulation import PreAction, validate_pre_action, validate_sales
from .solution import Decisions, decode_pre_action, encode_pre_action
from .vector_rule import catalog_argmax
from .verify import Verification, verify

REL_EVAL_RH = "REL-EVAL-RH"
TIE_TOLERANCE = 1e-8
CHECK_TOLERANCE = 1e-7


@dataclass(frozen=True)
class LPRecord:
    model: str
    report: SolveReport | None
    checked: bool
    error: str | None
    wall_seconds: float


@dataclass(frozen=True)
class LPStage:
    attempt: LPRecord
    decisions: Decisions | None
    verification: Verification | None


@dataclass(frozen=True)
class RelEvalResult:
    relaxation: LPStage | None
    operations: LPStage | None
    prices: dict[str, tuple[float, ...]]
    relaxed_objective: float | None
    discrete_profit: float | None
    rounding_loss: float | None
    upper_bound: float | None
    absolute_gap: float | None
    relative_gap: float | None
    wall_seconds: float
    rounding_seconds: float = 0.0


@dataclass(frozen=True)
class RelEvalPlanningRecord:
    period: int
    phase: str
    horizon: int
    outcome: str
    attempts: tuple[LPRecord, ...]
    prices: tuple[float, ...]
    used_fallback: bool
    wall_seconds: float
    pricing_seconds: float = 0.0
    operational_seconds: float = 0.0
    joint_seconds: float = 0.0


def round_prices(instance, decisions: Decisions, *, tolerance=TIE_TOLERANCE):
    """Project each product and observable pre-decision node independently."""
    nonnegative(tolerance, "Price tie tolerance")
    result = {}
    for key, row in decisions.pre.items():
        prices = []
        for product, weights in zip(instance.products, row.price_weights, strict=True):
            for value in weights:
                finite(value, "Relaxed price weight")
            price, _ = catalog_argmax(product.prices, weights, tolerance)
            prices.append(price)
        result[key] = tuple(prices)
    return result


def _solve_lp(instance, tree, options, *, commitment=None, schedule=None, remaining=None):
    """Use the existing multistage constraints, optionally pinning the selectors."""
    start = perf_counter()
    label = "relaxation" if schedule is None else "fixed-price-LP"
    try:
        from cplex.exceptions import CplexError
        from docplex.mp.utils import DOcplexException
    except (ImportError, OSError) as exc:
        return LPStage(LPRecord(label, None, False, str(exc), perf_counter() - start), None, None)

    fixed_root = encode_pre_action(instance, commitment) if commitment is not None else None
    try:
        with build_model(instance, tree, continuous_prices=True, fixed_root=fixed_root) as f:
            if schedule is not None:
                for key, rows in f.price_weights.items():
                    for product, row, chosen in zip(instance.products, rows, schedule[key], strict=True):
                        for variable, price in zip(row, product.prices, strict=True):
                            variable.lb = variable.ub = float(chosen == price)
            if f.model.number_of_binary_variables or f.model.number_of_integer_variables:
                raise RuntimeError("REL-EVAL requires two continuous LPs")
            if remaining is not None:
                budget = remaining()
                if budget <= 0:
                    record = LPRecord(label, None, False, None, perf_counter() - start)
                    return LPStage(record, None, None)
                options = replace(options, time_limit=min(budget, options.time_limit))
            result = solve(f, options, construction_seconds=perf_counter() - start)
    except (CplexError, DOcplexException, OSError) as exc:
        return LPStage(LPRecord(label, None, False, str(exc), perf_counter() - start), None, None)

    decisions = result.decisions
    check = None if decisions is None else verify(instance, tree, decisions, result.report.objective,
                                                   relaxed_prices=schedule is None)
    passed = check is not None and check.passed
    if passed and commitment is not None:
        actual = decisions.pre[tree.pre[0].id]
        passed = all(abs(a - b) <= CHECK_TOLERANCE
                     for a, b in zip(actual.orders, commitment.orders, strict=True))
        passed &= all(abs(w - target) <= CHECK_TOLERANCE
                      for row, fixed in zip(actual.price_weights, fixed_root.price_weights, strict=True)
                      for w, target in zip(row, fixed, strict=True))
    if passed and schedule is not None:
        passed = all(decode_pre_action(instance, decisions.pre[key], CHECK_TOLERANCE).prices == prices
                     for key, prices in schedule.items())
    return LPStage(LPRecord(label, result.report, passed, None, perf_counter() - start), decisions, check)


def evaluate_rel_eval(instance, tree, options=SolveOptions(), *, commitment=None, deadline=None):
    """Solve the relaxation, project its price weights and reoptimize on the same tree."""
    start = perf_counter()
    root = tree.pre[0].id
    if commitment is not None:
        commitment = validate_pre_action(instance, commitment, CHECK_TOLERANCE)
    remaining = None if deadline is None else lambda: deadline - perf_counter()
    relaxed = fixed = None
    schedule = {}
    rounding_seconds = 0.0
    if commitment is not None and tree.horizon == 1:
        # A terminal post-decision has no future prices to round.
        schedule[root] = commitment.prices
    else:
        relaxed = _solve_lp(instance, tree, options, commitment=commitment, remaining=remaining)
        if relaxed.attempt.checked:
            rounding_start = perf_counter()
            schedule = round_prices(instance, relaxed.decisions)
            rounding_seconds = perf_counter() - rounding_start
        if schedule and commitment is not None:
            schedule[root] = commitment.prices
    if schedule:
        fixed = _solve_lp(instance, tree, options, commitment=commitment, schedule=schedule, remaining=remaining)

    value = relaxed.verification.recomputed_objective if relaxed and relaxed.attempt.checked else None
    profit = fixed.verification.recomputed_objective if fixed and fixed.attempt.checked else None
    bound = value if value is not None and relaxed.attempt.report.optimal else None
    loss = None if bound is None or profit is None or not fixed.attempt.report.optimal else max(0.0, bound - profit)
    if bound is not None and profit is not None and profit > bound + CHECK_TOLERANCE:
        raise RuntimeError("The fixed-price plan exceeds the verified optimum of its relaxation")
    gap = max(0.0, bound - profit) if bound is not None and profit is not None else None
    relative = gap / max(1.0, abs(profit)) if gap is not None else None
    return RelEvalResult(relaxed, fixed, schedule, value, profit, loss, bound, gap, relative,
                         perf_counter() - start, rounding_seconds)


class RelEvalRollingHorizon(RollingHorizonController):
    """Replan over an observable conditional tree and execute only its root action."""

    def __init__(self, *, planning_seconds=6.0, **planning):
        finite(planning_seconds, "Planning budget")
        if planning_seconds <= 0:
            raise ValueError("Planning budget must be positive")
        super().__init__(indexed_planning=True, **planning)
        self._planning_seconds = planning_seconds

    def pre_decision(self, instance, state):
        return self._decide(instance, state)

    def post_decision(self, instance, state):
        return self._decide(instance, state.before, state)

    def _decide(self, instance, state, after=None):
        start = perf_counter()
        window, tree = self.planning_window(instance, state, None if after is None else after.shock)
        commitment = None if after is None else after.action
        result = evaluate_rel_eval(window, tree, self._options, commitment=commitment,
                                   deadline=start + self._planning_seconds)
        attempts = tuple(p.attempt for p in (result.relaxation, result.operations) if p is not None)
        root = tree.pre[0].id
        prices = result.prices.get(root, tuple(p.prices[0] for p in instance.products))
        stage = result.operations
        outcome = "no_verified_plan"
        action = None
        if stage is not None and stage.attempt.checked:
            try:
                if after is None:
                    action = decode_pre_action(instance, stage.decisions.pre[root], CHECK_TOLERANCE)
                    validate_pre_action(instance, action, state.action_tolerance)
                else:
                    action = stage.decisions.post[tree.post[0].id].sales
                    validate_sales(instance, after, action, state.action_tolerance)
            except ValueError:
                action = None
                outcome = "invalid_root_action"
            else:
                outcome = "optimal_fixed_prices" if stage.attempt.report.optimal else "verified_incumbent"
        elif attempts and attempts[-1].error:
            outcome = "solver_error"
        elif attempts and attempts[-1].report is None:
            outcome = "budget_exhausted"

        if after is not None:
            prices = after.action.prices
        self._planning_log.append(RelEvalPlanningRecord(
            state.period, "pre" if after is None else "post", tree.horizon, outcome, attempts, prices,
            action is None, perf_counter() - start, result.rounding_seconds,
            result.operations.attempt.wall_seconds if result.operations else 0.0,
            result.relaxation.attempt.wall_seconds if result.relaxation else 0.0,
        ))
        if action is not None:
            return action
        return (PreAction(prices, (0.0,) * len(instance.bom)) if after is None
                else (0.0,) * len(instance.products))
