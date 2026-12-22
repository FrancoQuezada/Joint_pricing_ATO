"""Offline TS-COMMIT training and causal execution of an immutable plan."""

from dataclasses import dataclass
from time import perf_counter

from .baseline import SolveOptions, SolveReport
from .data import Instance, nonnegative
from .ms_rh import RollingHorizonController, SolverFailure, _optimize, _outcome
from .simulation import ACTION_TOLERANCE, PostState, PreAction, PreState, validate_pre_action
from .solution import FormulationKind, decode_pre_action
from .tree import OutcomeLaw, ScenarioTree
from .uncertainty import Process
from .verify import Verification, verify


@dataclass(frozen=True)
class CommitmentPlan:
    actions: tuple[PreAction, ...]

    def __post_init__(self):
        frozen_actions = tuple(PreAction(tuple(a.prices), tuple(a.orders)) for a in self.actions)
        if not frozen_actions:
            raise ValueError("A commitment must include at least one period")
        for action in frozen_actions:
            for quantity in action.orders:
                nonnegative(quantity, "Committed order")
        object.__setattr__(self, "actions", frozen_actions)


@dataclass(frozen=True)
class CommitTraining:
    instance: Instance
    training_tree: ScenarioTree
    training_seed: int | None
    options: SolveOptions
    plan: CommitmentPlan | None
    solver: SolveReport | None
    verification: Verification | None
    outcome: str
    error: str | None
    wall_seconds: float


def train_ts_commit(instance: Instance, tree: ScenarioTree, *, training_seed: int | None = None,
                    options: SolveOptions = SolveOptions()) -> CommitTraining:
    """Verify an offline incumbent before making its period commitments executable."""
    if training_seed is not None and type(training_seed) is not int:
        raise ValueError("Training seed must be an integer")
    start = perf_counter()
    plan = report = check = error = None
    try:
        result = _optimize(instance, tree, options, None, kind=FormulationKind.TS_COMMIT)
    except SolverFailure as exc:
        outcome, error = "solver_error", str(exc)
    else:
        report = result.report
        outcome = _outcome(report)
        if outcome == "solver_error":
            error = report.status
        if report.has_incumbent:
            try:
                if result.decisions is None or report.objective is None:
                    raise ValueError("The reported incumbent is missing decisions or objective")
                check = verify(instance, tree, result.decisions, report.objective,
                               kind=FormulationKind.TS_COMMIT, feasibility_tolerance=ACTION_TOLERANCE)
                if not check.passed:
                    raise ValueError("The training incumbent failed independent verification")

                by_period = {}
                for node in tree.pre:
                    if node.period not in by_period:
                        decoded = decode_pre_action(instance, result.decisions.pre[node.id],
                                                    options.integrality_tolerance)
                        by_period[node.period] = validate_pre_action(instance, decoded, ACTION_TOLERANCE)
                plan = CommitmentPlan(tuple(by_period[t] for t in range(1, instance.horizon + 1)))
            except ValueError as exc:
                outcome, error = "invalid_incumbent", str(exc)
    return CommitTraining(
        instance, tree, training_seed, options, plan, report, check, outcome, error,
        perf_counter() - start,
    )


class TSCommitPolicy(RollingHorizonController):
    """Execute a frozen price/purchase schedule and optimize causal assembly only."""

    def __init__(self, plan: CommitmentPlan, *, planning_seed: int,
                 outcomes: OutcomeLaw | None = None, process: Process | None = None,
                 branching: tuple[int, ...] | None = None, options: SolveOptions = SolveOptions(),
                 indexed_planning: bool = False):
        if not isinstance(plan, CommitmentPlan):
            raise ValueError("TS-COMMIT execution requires a validated commitment plan")
        super().__init__(planning_seed=planning_seed, outcomes=outcomes, process=process,
                         branching=branching, options=options, indexed_planning=indexed_planning)
        self._commitment = plan
        self.direct_pricing_seconds = 0.0

    @property
    def plan(self) -> CommitmentPlan:
        return self._commitment

    def pre_decision(self, instance: Instance, state: PreState) -> PreAction:
        start = perf_counter()
        if len(self.plan.actions) != instance.horizon:
            raise ValueError("The commitment must cover the entire economic horizon")
        action = self.plan.actions[state.period - 1]
        self.direct_pricing_seconds += perf_counter() - start
        return action

    def post_decision(self, instance: Instance, state: PostState) -> tuple[float, ...]:
        remaining = self.plan.actions[state.before.period - 1:]
        return self.assemble(instance, state, committed=remaining)
