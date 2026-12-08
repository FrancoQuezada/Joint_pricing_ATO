"""Causal multistage rolling-horizon policy using the finite-tree CPLEX model."""

from dataclasses import dataclass, replace
from time import perf_counter

from .baseline import SolveOptions, SolveReport, build_model, solve
from .data import Instance, Receipt, finite, positive_int
from .simulation import (
    PostState, PreAction, PreState, validate_pre_action, validate_sales,
)
from .solution import Decisions, PreDecision
from .tree import OutcomeLaw, ScenarioTree
from .uncertainty import Process, ShockStreams


@dataclass(frozen=True)
class PlanningRecord:
    period: int
    phase: str
    horizon: int
    outcome: str
    solver: SolveReport | None
    used_fallback: bool
    error: str | None
    wall_seconds: float


class SolverFailure(RuntimeError):
    """Failure to obtain a result from the local CPLEX runtime."""


def _optimize(instance, tree, options, fixed_root):
    try:
        from cplex.exceptions import CplexError
        from docplex.mp.utils import DOcplexException
    except (ImportError, OSError) as exc:
        raise SolverFailure(f"CPLEX or DOcplex unavailable: {exc}") from exc
    try:
        with build_model(instance, tree, fixed_root=fixed_root) as formulation:
            return solve(formulation, options)
    except (CplexError, DOcplexException, OSError) as exc:
        raise SolverFailure(str(exc)) from exc


def _window(instance: Instance, state: PreState) -> Instance:
    offset = state.period - 1
    return replace(
        instance, horizon=instance.horizon - offset, initial_inventory=state.available,
        initial_pipeline=tuple(Receipt(receipt.period - offset, receipt.component, receipt.quantity)
                               for receipt in state.pending),
    )


def _outcome(report: SolveReport) -> str:
    if report.optimal:
        return "optimal"
    if report.has_incumbent:
        return "feasible_incumbent"
    # CPLEX MIP time limits without an incumbent (wall and deterministic clocks).
    if report.status_code in (108, 132):
        return "time_limit_no_incumbent"
    if report.status_code == 103:
        return "infeasible"
    if report.status_code == 118:
        return "unbounded"
    if report.status_code == 119:
        return "infeasible_or_unbounded"
    # DOcplex can return an error in solve_details instead of raising it.
    if report.status_code < 0 or report.status_code >= 1000 or report.status_code in (110, 117):
        return "solver_error"
    return "no_incumbent"


class MSRollingHorizon:
    """Use either an exact conditional law or a privately sampled planning tree."""

    def __init__(self, *, planning_seed: int, outcomes: OutcomeLaw | None = None,
                 process: Process | None = None, branching: tuple[int, ...] | None = None,
                 options: SolveOptions = SolveOptions()):
        if outcomes is None:
            if process is None or branching is None:
                raise ValueError("Sampled planning requires a process and branching")
        elif process is not None or branching is not None:
            raise ValueError("Exact planning accepts only a conditional outcome law")
        self._outcomes = outcomes
        self._process = process
        self._branching = None if branching is None else tuple(branching)
        if self._branching is not None:
            for factor in self._branching:
                positive_int(factor, "Branching factor")
        self._streams = ShockStreams(planning_seed)
        self._options = options
        self._planning_log: list[PlanningRecord] = []

    @property
    def planning_log(self) -> tuple[PlanningRecord, ...]:
        return tuple(self._planning_log)

    def pre_decision(self, instance: Instance, state: PreState) -> PreAction:
        def extract(tree: ScenarioTree, decisions: Decisions) -> PreAction:
            root = decisions.pre[tree.pre[0].id]
            prices = []
            for product, row in zip(instance.products, root.price_weights, strict=True):
                if len(row) != len(product.prices):
                    raise ValueError("The price selector has the wrong dimension")
                for weight in row:
                    finite(weight, "Price selector")
                index = max(range(len(row)), key=row.__getitem__)
                if any(abs(weight - (k == index)) > self._options.integrality_tolerance
                       for k, weight in enumerate(row)):
                    raise ValueError("The incumbent price selector is not integral")
                prices.append(product.prices[index])
            action = PreAction(tuple(prices), root.orders)
            validate_pre_action(instance, action, state.action_tolerance)
            return action

        fallback = PreAction(tuple(p.prices[0] for p in instance.products), (0.0,) * len(instance.bom))
        return self._plan(instance, state, extract, fallback)

    def post_decision(self, instance: Instance, state: PostState) -> tuple[float, ...]:
        fixed = PreDecision(
            state.action.orders,
            tuple(tuple(int(price == chosen) for price in product.prices)
                  for product, chosen in zip(instance.products, state.action.prices)),
        )

        def extract(tree: ScenarioTree, decisions: Decisions) -> tuple[float, ...]:
            sales = decisions.post[tree.post[0].id].sales
            validate_sales(instance, state, sales, state.before.action_tolerance)
            return sales

        return self._plan(instance, state.before, extract, (0.0,) * len(instance.products),
                          observed=state.shock, fixed=fixed)

    def _plan(self, instance, before, extract, fallback, *, observed=None, fixed=None):
        start = perf_counter()
        window = _window(instance, before)
        if self._outcomes is not None:
            tree = ScenarioTree(window.horizon, self._outcomes,
                                prefix=before.history, observed_current=observed)
        else:
            if len(self._branching) != instance.horizon:
                raise ValueError("Planning branching must specify every period of the economic horizon")
            tree = ScenarioTree.sampled(
                window.horizon, self._branching[before.period - 1:], self._process, self._streams,
                prefix=before.history, observed_current=observed,
            )

        report = None
        error = None
        action = None
        try:
            result = _optimize(window, tree, self._options, fixed)
        except SolverFailure as exc:
            outcome, error = "solver_error", str(exc)
        else:
            report = result.report
            outcome = _outcome(report)
            if outcome == "solver_error":
                error = report.status
            if result.decisions is not None:
                try:
                    action = extract(tree, result.decisions)
                except ValueError as exc:
                    outcome, error = "invalid_incumbent_action", str(exc)
        self._planning_log.append(PlanningRecord(
            before.period, "pre" if observed is None else "post", window.horizon, outcome,
            report, action is None, error, perf_counter() - start,
        ))
        return fallback if action is None else action
