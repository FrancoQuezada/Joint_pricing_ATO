"""H4.1 rolling horizon. Only the first pre- and post-action of each window is used."""

from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
import json
from math import prod
from time import perf_counter

from .baseline import SolveOptions, SolveReport, build_model, solve
from .data import Receipt, finite, positive_int
from .ms_rh import _outcome
from .rel_eval import REL_EVAL_RH, round_prices
from .simulation import PreAction, validate_pre_action, validate_sales
from .solution import FormulationKind, decode_pre_action, encode_pre_action
from .solve_context import solve_context
from .tree import ScenarioTree
from .uncertainty import ShockStreams, indexed_seed
from .verify import verify

VERSION = "h41-fixed-rh-v2"
METHODS = ("MS-RH", "TS-RH", REL_EVAL_RH)


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def balanced_branching(stages, leaves):
    """Distribute prime factors across stages, assigning ties to earlier stages."""
    positive_int(stages, "Uncertain stages")
    positive_int(leaves, "Planning leaves")
    factors = []
    divisor = 2
    while divisor * divisor <= leaves:
        while leaves % divisor == 0:
            factors.append(divisor)
            leaves //= divisor
        divisor += 1
    if leaves > 1:
        factors.append(leaves)
    branching = [1] * stages
    for factor in reversed(factors):
        index = min(range(stages), key=branching.__getitem__)
        branching[index] *= factor
    return tuple(branching)


@dataclass(frozen=True)
class Protocol:
    horizon: int
    simulation_periods: int
    leaves: int
    seconds: float
    implementation_periods: int = 1
    pre_branching: tuple[int, ...] | None = None
    post_branching: tuple[int, ...] | None = None

    def __post_init__(self):
        positive_int(self.horizon, "Planning horizon")
        positive_int(self.simulation_periods, "Simulation periods")
        positive_int(self.leaves, "Planning leaves")
        positive_int(self.implementation_periods, "Implementation window")
        finite(self.seconds, "Phase budget")
        if self.implementation_periods != 1 or self.seconds <= 0:
            raise ValueError("H4.1 requires W=1 and a positive phase budget")
        for field in ("pre_branching", "post_branching"):
            branching = getattr(self, field)
            post = field == "post_branching"
            if branching is None:
                branching = ((1,) if self.horizon == 1 else
                             (1, *balanced_branching(self.horizon - 1, self.leaves))) if post else (
                                 balanced_branching(self.horizon, self.leaves))
            branching = tuple(branching)
            for factor in branching:
                positive_int(factor, "Branching factor")
            expected = 1 if post and self.horizon == 1 else self.leaves
            if len(branching) != self.horizon or prod(branching) != expected or (post and branching[0] != 1):
                raise ValueError(f"{field} must encode {expected} leaves over {self.horizon} periods")
            object.__setattr__(self, field, branching)


@dataclass(frozen=True)
class TreeRecord:
    seed: int
    branching: tuple[int, ...]
    leaves: int
    pre_nodes: int
    post_nodes: int
    pre_by_stage: tuple[int, ...]
    post_by_stage: tuple[int, ...]
    tree_hash: str


def planning_window(instance, protocol, process, planning_seed, state, observed=None):
    """Shift known receipts once, and redraw a full conditional window from observed history."""
    if instance.horizon != protocol.simulation_periods or len(state.history) != state.period - 1:
        raise ValueError("Economic horizon or history does not match the fixed RH protocol")
    if not 1 <= state.period <= protocol.simulation_periods or any(r.period <= state.period for r in state.pending):
        raise ValueError("The opening state must already include all receipts through the current period")
    phase = "pre" if observed is None else "post"
    branching = protocol.pre_branching if observed is None else protocol.post_branching
    seed = indexed_seed(planning_seed, state.period, phase)
    tree = ScenarioTree.sampled(protocol.horizon, branching, process, ShockStreams(seed),
                                prefix=state.history, observed_current=observed)
    stages = range(1, protocol.horizon + 1)
    pre_counts = tuple(sum(n.period == stage for n in tree.pre) for stage in stages)
    post_counts = tuple(sum(n.period == stage for n in tree.post) for stage in stages)
    if post_counts[-1] != prod(branching):
        raise ValueError("Planning law produced duplicate observable histories and fewer effective leaves")
    metadata = TreeRecord(seed, branching, post_counts[-1], len(tree.pre), len(tree.post), pre_counts,
                          post_counts, digest(asdict(tree)))
    window = replace(instance, horizon=protocol.horizon, initial_inventory=state.available,
                     initial_pipeline=tuple(Receipt(r.period - state.period + 1, r.component, r.quantity)
                                            for r in state.pending))
    return window, tree, metadata


class DeadlineExceeded(RuntimeError):
    pass


class PhaseBudget:
    """One clock from tree construction through verified root-action extraction."""

    on_incumbent = None
    verifying = False

    def __init__(self, seconds):
        self.start = perf_counter()
        self.seconds = seconds
        self.verification_seconds = 0.0
        self.rounding_seconds = 0.0
        self.construction_seconds = 0.0
        self.solve_reports = []
        self.keep_seconds = min(1.0, seconds / 10)
        self.stage_deadline = self.start + seconds

    def elapsed(self):
        return perf_counter() - self.start

    def require_time(self):
        remaining = self.stage_deadline - perf_counter() - self.keep_seconds
        if remaining <= 1e-4:
            raise DeadlineExceeded("No wall-clock allowance remains for CPLEX within this phase")
        return remaining

    def on_solve(self, report):
        self.solve_reports.append(report)

    @contextmanager
    def scope(self):
        token = solve_context.set(self)
        try:
            yield
        finally:
            solve_context.reset(token)


@dataclass(frozen=True)
class Attempt:
    model: str
    report: SolveReport | None
    outcome: str
    verified_objective: float | None = None
    objective_residual: float | None = None
    error: str | None = None


@dataclass(frozen=True)
class PhaseRecord:
    period: int
    phase: str
    window_end: int
    horizon: int
    tree: TreeRecord
    budget_seconds: float
    tree_seconds: float
    construction_seconds: float
    solve_wall_seconds: float
    solver_seconds: float
    verification_seconds: float
    rounding_seconds: float
    total_seconds: float
    overrun_seconds: float
    outcome: str
    fallback: bool
    attempts: tuple[Attempt, ...]


def _solve_window(instance, tree, options, budget, kind, attempts, *, commitment=None,
                  relaxed=False, schedule=None):
    """Call the original formulations and independently certify an incumbent."""
    from cplex.exceptions import CplexError
    from docplex.mp.utils import DOcplexException

    label = "fixed-price-LP" if schedule is not None else "relaxation" if relaxed else kind.value
    report = None
    root = tree.pre[0].id
    fixed = encode_pre_action(instance, commitment) if commitment is not None else None
    construction_start = perf_counter()
    fixed_lp = schedule is not None
    try:
        try:
            form = build_model(instance, tree, fixed_root=fixed, continuous_prices=relaxed or fixed_lp, kind=kind)
        except Exception:
            budget.construction_seconds += perf_counter() - construction_start
            raise
        with form:
            try:
                if fixed_lp:
                    if fixed is not None and schedule[root] != commitment.prices:
                        raise ValueError("Projection cannot change the implemented root prices")
                    for key, rows in form.price_weights.items():
                        for row, product, price in zip(rows, instance.products, schedule[key], strict=True):
                            if price not in product.prices:
                                raise ValueError("Projected price outside catalog")
                            for variable, candidate in zip(row, product.prices, strict=True):
                                variable.lb = variable.ub = float(candidate == price)
            finally:
                construction = perf_counter() - construction_start
                budget.construction_seconds += construction
            result = solve(form, options, construction_seconds=construction)
            report = result.report
    except DeadlineExceeded as exc:
        attempts.append(Attempt(label, report, "budget_exhausted", error=str(exc)))
        return None
    except (CplexError, DOcplexException, OSError) as exc:
        attempts.append(Attempt(label, report, "solver_error", error=str(exc)))
        return None
    if result.decisions is None:
        outcome = "time_limit_no_incumbent" if "time limit" in report.status.lower() else _outcome(report)
        attempts.append(Attempt(label, report, outcome))
        return None

    decisions = result.decisions
    previous_verification = budget.verification_seconds
    started = perf_counter()
    try:
        check = verify(instance, tree, decisions, report.objective, kind=kind, relaxed_prices=relaxed)
        tolerance = check.feasibility_tolerance
        valid = check.passed
        if fixed is not None:
            action = decisions.pre[root]
            valid &= all(abs(a - b) <= tolerance for a, b in zip(action.orders, fixed.orders, strict=True))
            valid &= all(abs(a - b) <= tolerance for row, target in zip(action.price_weights, fixed.price_weights,
                                                                       strict=True)
                         for a, b in zip(row, target, strict=True))
        if fixed_lp:
            valid &= all(decode_pre_action(instance, decisions.pre[key], tolerance).prices == prices
                         for key, prices in schedule.items())
    except ValueError as exc:
        attempts.append(Attempt(label, report, "invalid_incumbent", error=str(exc)))
        return None
    finally:
        # The existing verifier times its own replay in the solve context.
        # Measure the complete check here, including pins and schedule.
        budget.verification_seconds = previous_verification + perf_counter() - started
    outcome = _outcome(report) if valid else "invalid_incumbent"
    attempts.append(Attempt(label, report, outcome, check.recomputed_objective if valid else None,
                            check.objective_residual))
    return decisions if valid else None


class FixedRH:
    """MS, TS and REL-EVAL under the same phase clock and conditional sampler."""

    def __init__(self, method, protocol, process, planning_seed, options=SolveOptions()):
        if method not in METHODS or options.threads != 1:
            raise ValueError("Expected an H4.1 method and one CPLEX thread")
        self.method, self.protocol, self.process = method, protocol, process
        self.planning_seed = planning_seed
        self.options = replace(options, time_limit=protocol.seconds)
        self.log = []

    def pre_decision(self, instance, state):
        return self._decide(instance, state)

    def post_decision(self, instance, state):
        return self._decide(instance, state.before, state)

    def _plan(self, window, tree, commitment, budget, attempts):
        args = (window, tree, self.options, budget)
        if self.method != REL_EVAL_RH:
            kind = FormulationKind.TS_COMMIT if self.method == "TS-RH" else FormulationKind.MS_TREE
            return _solve_window(*args, kind, attempts, commitment=commitment)
        kind = FormulationKind.MS_TREE
        root = tree.pre[0].id
        if commitment is not None and tree.horizon == 1:
            schedule = {root: commitment.prices}
        else:
            # Reserve the final tenth for rounding and the operational LP.
            budget.stage_deadline = budget.start + .9 * budget.seconds
            try:
                relaxed = _solve_window(*args, kind, attempts, commitment=commitment, relaxed=True)
            finally:
                budget.stage_deadline = budget.start + budget.seconds
            if relaxed is None:
                return None
            started = perf_counter()
            schedule = round_prices(window, relaxed)
            if commitment is not None:
                schedule[root] = commitment.prices
            budget.rounding_seconds = perf_counter() - started
        return _solve_window(*args, kind, attempts, commitment=commitment, schedule=schedule)

    def _decide(self, instance, before, after=None):
        budget = PhaseBudget(self.protocol.seconds)
        observed = None if after is None else after.shock
        window, tree, metadata = planning_window(instance, self.protocol, self.process, self.planning_seed,
                                                 before, observed)
        tree_seconds = budget.elapsed()
        commitment = None if after is None else after.action
        attempts = []
        action = None
        with budget.scope():
            decisions = self._plan(window, tree, commitment, budget, attempts)
        outcome = attempts[-1].outcome
        if decisions is not None:
            started = perf_counter()
            try:
                if after is None:
                    proposed = decode_pre_action(instance, decisions.pre[tree.pre[0].id], before.action_tolerance)
                    action = validate_pre_action(instance, proposed, before.action_tolerance)
                else:
                    proposed = decisions.post[tree.post[0].id].sales
                    action, _ = validate_sales(instance, after, proposed, before.action_tolerance)
            except ValueError:
                outcome = "invalid_root_action"
            finally:
                budget.verification_seconds += perf_counter() - started
        if budget.elapsed() > budget.seconds:
            action = None
            outcome = "deadline_overrun"
        if action is None:
            fallback = (PreAction(tuple(p.prices[0] for p in instance.products), (0.0,) * len(instance.bom))
                        if after is None else (0.0,) * len(instance.products))
        elapsed = budget.elapsed()
        self.log.append(PhaseRecord(before.period, "pre" if after is None else "post",
                                    before.period + tree.horizon - 1, tree.horizon, metadata, budget.seconds,
                                    tree_seconds, budget.construction_seconds,
                                    sum(r.wall_seconds for r in budget.solve_reports),
                                    sum(r.solver_seconds for r in budget.solve_reports),
                                    budget.verification_seconds, budget.rounding_seconds, elapsed,
                                    max(0.0, elapsed - budget.seconds), outcome, action is None, tuple(attempts)))
        return fallback if action is None else action
