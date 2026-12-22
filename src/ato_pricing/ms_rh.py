"""Causal multistage rolling-horizon policy using the finite-tree CPLEX model."""

from dataclasses import dataclass, replace
from time import perf_counter

from .baseline import SolveOptions, SolveReport, build_model, solve
from .data import Instance, Receipt, positive_int
from .simulation import (
    PostState, PreAction, PreState, validate_pre_action, validate_sales,
)
from .solution import Decisions, FormulationKind, decode_pre_action, encode_pre_action
from .tree import OutcomeLaw, ScenarioTree
from .uncertainty import Process, ShockStreams, indexed_seed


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
    pricing_seconds: float | None = None
    operational_seconds: float | None = None
    joint_seconds: float = 0.0


class SolverFailure(RuntimeError):
    """Failure to obtain a result from the local CPLEX runtime."""


def _optimize(instance, tree, options, fixed_root, *, fixed_plan=None,
              kind=FormulationKind.MS_TREE):
    try:
        from cplex.exceptions import CplexError
        from docplex.mp.utils import DOcplexException
    except (ImportError, OSError) as exc:
        raise SolverFailure(f"CPLEX or DOcplex unavailable: {exc}") from exc
    try:
        with build_model(instance, tree, fixed_root=fixed_root, fixed_plan=fixed_plan,
                         kind=kind) as formulation:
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


class RollingHorizonController:
    """Solve remaining windows under an exact law or a privately sampled tree."""

    def __init__(self, *, planning_seed: int, outcomes: OutcomeLaw | None = None,
                 process: Process | None = None, branching: tuple[int, ...] | None = None,
                 options: SolveOptions = SolveOptions(), indexed_planning: bool = False):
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
        self._planning_seed = planning_seed
        self._indexed_planning = indexed_planning
        self._options = options
        self._planning_log: list[PlanningRecord] = []

    @property
    def planning_log(self) -> tuple[PlanningRecord, ...]:
        return tuple(self._planning_log)

    def assemble(self, instance: Instance, state: PostState, *,
                 committed: tuple[PreAction, ...] | None = None) -> tuple[float, ...]:
        if committed is None:
            fixed_root = encode_pre_action(instance, state.action)
            fixed_plan = None
        else:
            if not committed or committed[0] != state.action:
                raise ValueError("The executed action differs from the current commitment")
            fixed_root = None
            fixed_plan = tuple(encode_pre_action(instance, action) for action in committed)

        def extract(tree: ScenarioTree, decisions: Decisions) -> tuple[float, ...]:
            sales = decisions.post[tree.post[0].id].sales
            validate_sales(instance, state, sales, state.before.action_tolerance)
            return sales

        return self._plan(instance, state.before, extract, (0.0,) * len(instance.products),
                          observed=state.shock, fixed_root=fixed_root, fixed_plan=fixed_plan)

    def planning_window(self, instance, before, observed=None):
        window = _window(instance, before)
        if self._outcomes is not None:
            tree = ScenarioTree(window.horizon, self._outcomes,
                                prefix=before.history, observed_current=observed)
        else:
            if len(self._branching) != instance.horizon:
                raise ValueError("Planning branching must specify every period of the economic horizon")
            streams = self._streams
            if self._indexed_planning:
                phase = "pre" if observed is None else "post"
                streams = ShockStreams(indexed_seed(self._planning_seed, before.period, phase))
            tree = ScenarioTree.sampled(
                window.horizon, self._branching[before.period - 1:], self._process, streams,
                prefix=before.history, observed_current=observed,
            )
        return window, tree

    def _plan(self, instance, before, extract, fallback, *,
              observed=None, fixed_root=None, fixed_plan=None):
        start = perf_counter()
        window, tree = self.planning_window(instance, before, observed)

        report = None
        error = None
        action = None
        optimization_start = perf_counter()
        try:
            if fixed_plan is None:
                result = _optimize(window, tree, self._options, fixed_root)
            else:
                result = _optimize(window, tree, self._options, None, fixed_plan=fixed_plan,
                                   kind=FormulationKind.TS_COMMIT)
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
        optimization_seconds = perf_counter() - optimization_start
        self._planning_log.append(PlanningRecord(
            before.period, "pre" if observed is None else "post", window.horizon, outcome,
            report, action is None, error, perf_counter() - start,
            0.0 if fixed_plan is not None else None,
            optimization_seconds if fixed_plan is not None else None,
            optimization_seconds if fixed_plan is None else 0.0,
        ))
        return fallback if action is None else action


class MSRollingHorizon(RollingHorizonController):
    """Optimize the current price, purchase and causal assembly decisions."""

    def pre_decision(self, instance: Instance, state: PreState) -> PreAction:
        def extract(tree: ScenarioTree, decisions: Decisions) -> PreAction:
            action = decode_pre_action(instance, decisions.pre[tree.pre[0].id],
                                       self._options.integrality_tolerance)
            validate_pre_action(instance, action, state.action_tolerance)
            return action

        fallback = PreAction(tuple(p.prices[0] for p in instance.products), (0.0,) * len(instance.bom))
        return self._plan(instance, state, extract, fallback)

    def post_decision(self, instance: Instance, state: PostState) -> tuple[float, ...]:
        return self.assemble(instance, state)
