"""H4.2 fixed RH with one continuous, fixed-price recourse problem."""

from dataclasses import asdict, dataclass, replace
from math import fsum, sqrt
from time import perf_counter

from .baseline import SolveOptions, build_model, solve
from .data import Instance, Shock, demand, finite, nonnegative
from .ms_rh import _outcome
from .rh_fixed import Attempt, DeadlineExceeded, FixedRH, PhaseBudget, digest
from .simulation import validate_sales
from .solution import Decisions, FormulationKind, PostDecision, decode_pre_action, encode_pre_action
from .tree import ScenarioTree
from .uncertainty import IIDProcess
from .verify import verify

VERSION = "h42-subtree-rh-v1"


@dataclass(frozen=True)
class ShockMetric:
    epsilon: float
    delta: tuple[float, ...]
    lead: tuple[float, ...]
    weights: tuple[float, float, float] = (1., 1., 1.)

    @classmethod
    def from_iid(cls, process, weights=(1., 1., 1.)):
        if not isinstance(process, IIDProcess):
            raise ValueError("Reusing the selected continuation requires an IID process")
        low, high = process.epsilon_bounds

        def lead_sd(distribution):
            average = fsum(x * p for x, p in distribution)
            return sqrt(fsum(p * (x - average)**2 for x, p in distribution))

        return cls((high - low) / sqrt(12), tuple(s for _, s in process.delta_parameters),
                   tuple(lead_sd(d) for d in process.lead_distributions), tuple(weights))

    def __post_init__(self):
        if len(self.weights) != 3 or not self.delta or not self.lead:
            raise ValueError("Expected three block weights and nonempty delta and lead scales")
        for value in (self.epsilon, *self.delta, *self.lead, *self.weights):
            nonnegative(value, "Distance scale or block weight")
        if not any(self.weights):
            raise ValueError("At least one block must have positive weight")

    def squared(self, actual: Shock, planned: Shock):
        def difference(a, b, scale):
            return ((a - b) / scale)**2 if scale else 0.

        def block(actual, planned, scales):
            return fsum(difference(a, b, s) for a, b, s in zip(actual, planned, scales, strict=True)) / len(scales)

        return fsum(w * v for w, v in zip(self.weights, (
            difference(actual.epsilon, planned.epsilon, self.epsilon),
            block(actual.delta, planned.delta, self.delta),
            block(actual.lead_times, planned.lead_times, self.lead),
        ), strict=True))


def nearest_child(tree, observed, metric):
    """The first minimum in original root-child order resolves exact ties."""
    children = (node for node in tree.post if node.parent == tree.pre[0].id)
    return min(((node, metric.squared(observed, node.shock)) for node in children), key=lambda row: row[1])


@dataclass(frozen=True)
class Conditioned:
    tree: ScenarioTree
    selected_id: str
    distance: float
    original_pre: dict[str, str]
    original_post: dict[str, str]


def condition_tree(tree, observed, metric):
    selected, distance_squared = nearest_child(tree, observed, metric)
    original_shock = selected.shock

    def original_history(history):
        return (original_shock, *history[1:]) if history else ()

    pre_by_history = {n.history: n.id for n in tree.pre}
    post_by_history = {n.history: n.id for n in tree.post}
    children = {}
    for node in tree.post:
        if node.history[0] == original_shock:
            children.setdefault(node.history[:-1], []).append((node.shock, node.conditional_probability))

    conditional = ScenarioTree(tree.horizon, lambda h: children[original_history(h)], observed_current=observed)
    return Conditioned(conditional, selected.id, sqrt(distance_squared),
                       {n.id: pre_by_history[original_history(n.history)] for n in conditional.pre},
                       {n.id: post_by_history[original_history(n.history)] for n in conditional.post})


def fixed_schedule(window, conditioned, decisions, commitment, tolerance):
    root = conditioned.tree.pre[0].id
    original = conditioned.original_pre
    schedule = {key: decode_pre_action(window, decisions.pre[old], tolerance).prices
                for key, old in original.items()}
    if schedule[root] != commitment.prices:
        raise ValueError("The archived plan differs from the executed root prices")
    return schedule


def build_operations(window, tree, schedule, commitment, kind):
    """Apply fixed prices to the shared v0 balances without price or disaggregation variables."""
    started = perf_counter()
    if set(schedule) != {node.id for node in tree.pre} or schedule[tree.pre[0].id] != commitment.prices:
        raise ValueError("The fixed schedule must cover the tree and preserve the root action")
    for row in schedule.values():
        for product, price in zip(window.products, row, strict=True):
            if price not in product.prices:
                raise ValueError("Fixed price outside the catalog")
    form = build_model(window, tree, kind=kind, operations_only=True)
    model = form.model
    try:
        for variable, value in zip(form.orders[tree.pre[0].id], commitment.orders, strict=True):
            variable.lb = variable.ub = value
        revenue = []
        for node in tree.post:
            prices = schedule[node.parent]
            for variable, product, price, delta in zip(form.sales[node.id], window.products, prices,
                                                        node.shock.delta, strict=True):
                variable.ub = demand(product, price, node.shock.epsilon, delta)
            revenue.append(node.probability * model.dot(form.sales[node.id], prices))
        model.maximize(model.sum(revenue) - form.costs)
        if (model.number_of_variables != model.number_of_continuous_variables
                or model.number_of_quadratic_constraints or model.objective_expr.is_quad_expr()):
            raise RuntimeError("H4.2 recourse must be a pure LP")
    except Exception:
        model.end()
        raise
    form.construction_seconds = perf_counter() - started
    return form


def verify_operations(window, tree, decisions, objective, schedule, commitment, kind):
    """Use the independent v0 verifier with exact one-hot weights from the fixed schedule."""
    encoded = {key: encode_pre_action(window, replace(commitment, prices=schedule[key], orders=action.orders))
               for key, action in decisions.pre.items()}
    post = {}
    for node in tree.post:
        row = decisions.post[node.id]
        by_price = tuple(tuple(y * selector for selector in weights)
                         for y, weights in zip(row.sales, encoded[node.parent].price_weights, strict=True))
        post[node.id] = PostDecision(row.sales, by_price, row.inventory)
    check = verify(window, tree, Decisions(encoded, post), objective, kind=kind)
    actual = encoded[tree.pre[0].id]
    if any(abs(a - b) > check.feasibility_tolerance for a, b in zip(actual.orders, commitment.orders, strict=True)):
        raise ValueError("The operational LP changed executed purchases")
    return check


def adjusted_sales(instance, state, proposed):
    """Clip to realized demand then proportionally reduce sales to available BOM stock."""
    caps = tuple(min(d, max(0., y)) for d, y in zip(state.demand, proposed, strict=True))
    usage = (fsum(a * y for a, y in zip(row, caps, strict=True)) for row in instance.bom)
    factor = min((stock / used for stock, used in zip(state.before.available, usage, strict=True) if used > 0),
                 default=1.)
    sales, _ = validate_sales(instance, state, tuple(min(1., factor) * y for y in caps),
                              state.before.action_tolerance)
    return sales


@dataclass(frozen=True)
class SavedPlan:
    window: Instance
    tree: ScenarioTree
    decisions: Decisions | None


@dataclass(frozen=True)
class OperationalRecord:
    period: int
    phase: str
    horizon: int
    window_end: int
    budget_seconds: float
    original_tree_hash: str
    conditioned_tree_hash: str
    original_leaves: int
    conditioned_leaves: int
    selected_id: str
    distance: float
    original_pre: dict[str, str]
    original_post: dict[str, str]
    fixed_prices: dict[str, tuple[float, ...]] | None
    conditioning_seconds: float
    construction_seconds: float
    solve_wall_seconds: float
    solver_seconds: float
    verification_seconds: float
    total_seconds: float
    overrun_seconds: float
    outcome: str
    fallback: bool
    attempts: tuple[Attempt, ...]

    @property
    def tree_seconds(self):
        return 0.

    @property
    def rounding_seconds(self):
        return 0.


@dataclass(frozen=True)
class OperationalAttempt(Attempt):
    cplex_problem_type: str | None = None
    quadratic_constraints: int | None = None
    quadratic_objective: bool | None = None


def solve_operations(window, tree, schedule, commitment, kind, budget, options):
    from cplex.exceptions import CplexError
    from docplex.mp.utils import DOcplexException

    label = "fixed-subtree-operational-LP"
    started = perf_counter()
    report = None
    diagnostics = {}
    with budget.scope():
        try:
            try:
                form = build_operations(window, tree, schedule, commitment, kind)
            finally:
                budget.construction_seconds = perf_counter() - started
            with form:
                result = solve(form, options, construction_seconds=budget.construction_seconds)
                report = result.report
                engine = form.model.get_cplex()
                code = engine.get_problem_type()
                if code != engine.problem_type.LP:
                    raise RuntimeError("CPLEX did not receive an LP for H4.2 recourse")
                diagnostics = {"cplex_problem_type": engine.problem_type[code],
                               "quadratic_constraints": form.model.number_of_quadratic_constraints,
                               "quadratic_objective": form.model.objective_expr.is_quad_expr()}
        except DeadlineExceeded as exc:
            return None, OperationalAttempt(label, report, "budget_exhausted", error=str(exc))
        except (CplexError, DOcplexException, OSError) as exc:
            return None, OperationalAttempt(label, report, "solver_error", error=str(exc))

        if result.decisions is None:
            outcome = "time_limit_no_incumbent" if "time limit" in report.status.lower() else _outcome(report)
            return None, OperationalAttempt(label, report, outcome, **diagnostics)
        started = perf_counter()
        previous = budget.verification_seconds
        try:
            check = verify_operations(window, tree, result.decisions, report.objective, schedule, commitment, kind)
        except ValueError as exc:
            return None, OperationalAttempt(label, report, "invalid_incumbent", error=str(exc), **diagnostics)
        finally:
            budget.verification_seconds = previous + perf_counter() - started
        if not check.passed:
            return None, OperationalAttempt(label, report, "invalid_incumbent",
                                            objective_residual=check.objective_residual, **diagnostics)
        return result.decisions, OperationalAttempt(label, report, _outcome(report), check.recomputed_objective,
                                                    check.objective_residual, **diagnostics)


class SubtreeRH(FixedRH):
    """Keep the H4.1 predecision and implement one LP after the observed hazard."""

    def __init__(self, method, protocol, process, planning_seed, options=SolveOptions(), *,
                 lp_seconds=900., distance_weights=(1., 1., 1.), direct=False):
        super().__init__(method, protocol, process, planning_seed, options)
        finite(lp_seconds, "Operational LP budget")
        if lp_seconds <= 0:
            raise ValueError("The LP budget must be positive")
        self.lp_seconds = lp_seconds
        self.metric = ShockMetric.from_iid(process, distance_weights)
        self.direct = direct
        self.saved: SavedPlan | None = None

    def pre_decision(self, instance, state):
        action = super().pre_decision(instance, state)
        if self.log[-1].fallback:
            self.saved = replace(self.saved, decisions=None)
        return action

    def _plan(self, window, tree, commitment, budget, attempts):
        decisions = super()._plan(window, tree, commitment, budget, attempts)
        if commitment is None:
            self.saved = SavedPlan(window, tree, decisions)
        return decisions

    def post_decision(self, instance, state):
        start = perf_counter()
        window, original, plan = self.saved.window, self.saved.tree, self.saved.decisions
        conditioned = condition_tree(original, state.shock, self.metric)
        tree = conditioned.tree
        root = tree.post[0].id
        original_hash = self.log[-1].tree.tree_hash
        conditioned_hash = digest(asdict(tree))
        schedule = (None if plan is None else fixed_schedule(window, conditioned, plan, state.action,
                                                             state.before.action_tolerance))
        conditioning_seconds = perf_counter() - start
        budget = PhaseBudget(self.lp_seconds)
        outcome = "no_predecision_plan"
        attempts = ()
        sales = None
        if plan is not None and self.direct:
            outcome = "direct_adjusted"
        elif plan is not None:
            kind = FormulationKind.TS_COMMIT if self.method == "TS-RH" else FormulationKind.MS_TREE
            options = replace(self.options, time_limit=self.lp_seconds)
            decisions, attempt = solve_operations(window, tree, schedule, state.action, kind, budget, options)
            attempts = (attempt,)
            outcome = attempt.outcome
            if decisions is not None:
                started = perf_counter()
                try:
                    sales, _ = validate_sales(instance, state, decisions.post[root].sales,
                                              state.before.action_tolerance)
                except ValueError:
                    outcome = "invalid_root_action"
                finally:
                    budget.verification_seconds += perf_counter() - started
            if budget.elapsed() > self.lp_seconds:
                sales = None
                outcome = "deadline_overrun"
        overrun = 0. if self.direct or plan is None else max(0., budget.elapsed() - self.lp_seconds)
        fallback = sales is None and outcome != "direct_adjusted"
        if sales is None:
            started = perf_counter()
            proposed = (plan.post[conditioned.selected_id].sales if plan is not None else
                        (0.,) * len(instance.products))
            sales = adjusted_sales(instance, state, proposed)
            budget.verification_seconds += perf_counter() - started
        t = state.before.period
        self.log.append(OperationalRecord(t, "post", tree.horizon, t + tree.horizon - 1, self.lp_seconds,
            original_hash, conditioned_hash, self.log[-1].tree.leaves, sum(n.period == tree.horizon for n in tree.post),
            conditioned.selected_id, conditioned.distance, conditioned.original_pre, conditioned.original_post,
            schedule, conditioning_seconds, budget.construction_seconds, sum(r.wall_seconds for r in budget.solve_reports),
            sum(r.solver_seconds for r in budget.solve_reports), budget.verification_seconds, perf_counter() - start,
            overrun, outcome, fallback, attempts))
        return sales
