"""Node-based MILP for the finite v0 tree. CPLEX is loaded only on use."""

from __future__ import annotations

from dataclasses import dataclass, replace
from math import isfinite
from platform import python_version
from time import perf_counter
from typing import TYPE_CHECKING

from .data import Instance, demand, finite, nonnegative, positive_int
from .solution import Decisions, FormulationKind, PostDecision, PreDecision, leaf_event_key
from .tree import PostNode, ScenarioTree
from .solve_context import guard_build, solve_context

if TYPE_CHECKING:
    from docplex.mp.dvar import Var
    from docplex.mp.model import Model


@dataclass
class Formulation:
    model: Model
    orders: dict[str, tuple[Var, ...]]
    price_weights: dict[str, tuple[tuple[Var, ...], ...]]
    sales: dict[str, tuple[Var, ...]]
    sales_by_price: dict[str, tuple[tuple[Var, ...], ...]]
    inventory: dict[str, tuple[Var, ...]]
    leaves: int
    available: dict[str, tuple]
    costs: object
    construction_seconds: float = 0.0

    def __enter__(self) -> Formulation:
        return self

    def __exit__(self, *exc):
        self.model.end()


@dataclass(frozen=True)
class _RecourseNode:
    key: str
    observation: PostNode
    previous: str | None
    probability: float


def _recourse_nodes(tree: ScenarioTree, kind: FormulationKind):
    if kind is not FormulationKind.TS_CLAIRVOYANT:
        previous = {node.id: node.previous for node in tree.pre}
        for event in tree.post:
            yield _RecourseNode(event.id, event, previous[event.parent], event.probability)
        return

    observations = {node.history: node for node in tree.post}
    for leaf in tree.post:
        if leaf.period == tree.horizon:
            previous = None
            for period in range(1, tree.horizon + 1):
                event = observations[leaf.history[:period]]
                key = leaf_event_key(leaf.id, event.id)
                yield _RecourseNode(key, event, previous, leaf.probability)
                previous = key


def build_model(instance: Instance, tree: ScenarioTree, *,
                fixed_root: PreDecision | None = None,
                fixed_plan: tuple[PreDecision, ...] | None = None,
                continuous_prices: bool = False,
                operations_only: bool = False,
                kind: FormulationKind = FormulationKind.MS_TREE) -> Formulation:
    """Build the v0 MILP with the requested information and commitments."""
    guard_build()
    start = perf_counter()
    tree.validate_for(instance)
    kind = FormulationKind(kind)
    if fixed_plan is not None and (fixed_root is not None or len(fixed_plan) != instance.horizon):
        raise ValueError("A fixed plan must cover every period and replaces any fixed root")
    if operations_only and (fixed_root is not None or fixed_plan is not None):
        raise ValueError("An operations model has no catalog price selectors to fix")
    from docplex.mp.model import Model

    model = Model("ato_pricing_v0" if kind is FormulationKind.MS_TREE else kind.value)
    components = range(len(instance.bom))
    products = range(len(instance.products))

    def continuous_vector(name, node, indices):
        return tuple(model.continuous_var(lb=0, name=f"{name}_{node}_{i}") for i in indices)

    orders, weights, sales, by_price, inventory = {}, {}, {}, {}, {}
    try:
        # M2. A two-stage decision is shared by all nodes of its period.
        by_period = {}
        for node in tree.pre:
            if kind is not FormulationKind.MS_TREE and node.period in by_period:
                first = by_period[node.period]
                orders[node.id], weights[node.id] = orders[first], weights[first]
                continue
            by_period[node.period] = node.id
            orders[node.id] = continuous_vector("x", node.id, components)
            if operations_only:
                weights[node.id] = ()
                continue
            price_var = model.continuous_var if continuous_prices else model.binary_var
            weights[node.id] = tuple(
                tuple(price_var(name=f"w_{node.id}_{j}_{k}") for k in range(len(p.prices)))
                for j, p in enumerate(instance.products)
            )
            for row in weights[node.id]:
                model.add_constraint(model.sum(row) == 1)

            pin = fixed_root if node.period == 1 else None
            if fixed_plan is not None:
                pin = fixed_plan[node.period - 1]
            if pin is None:
                continue
            for variable, value in zip(orders[node.id], pin.orders, strict=True):
                nonnegative(value, "Fixed order")
                model.add_constraint(variable == value)
            for row, fixed_row in zip(weights[node.id], pin.price_weights, strict=True):
                if any(weight not in (0, 1) for weight in fixed_row) or sum(fixed_row) != 1:
                    raise ValueError("Fixed prices require one-hot weights")
                for variable, value in zip(row, fixed_row, strict=True):
                    model.add_constraint(variable == value)

        recourse = tuple(_recourse_nodes(tree, kind))
        for node in recourse:
            sales[node.key] = continuous_vector("y", node.key, products)
            inventory[node.key] = continuous_vector("I", node.key, components)
            by_price[node.key] = () if operations_only else tuple(
                continuous_vector(f"ybar_{j}", node.key, range(len(p.prices)))
                for j, p in enumerate(instance.products)
            )

        # R1 and R2 from previously announced lead times on the ancestor chain.
        pre_nodes = {node.id: node for node in tree.pre}
        post_nodes = {node.id: node for node in tree.post}
        receipts = {}
        for node in tree.pre:
            arrivals = [[] for _ in components]
            for receipt in instance.initial_pipeline:
                if receipt.period == node.period:
                    arrivals[receipt.component].append(receipt.quantity)
            ancestor_id = node.previous
            while ancestor_id is not None:
                ancestor = post_nodes[ancestor_id]
                for i, lead in enumerate(ancestor.shock.lead_times):
                    if ancestor.period + lead == node.period:
                        arrivals[i].append(orders[ancestor.parent][i])
                ancestor_id = pre_nodes[ancestor.parent].previous
            receipts[node.id] = tuple(model.sum(row) for row in arrivals)

        # M3, M4 and M5 after the hazard.
        available_by_pre = {}
        for node in recourse:
            event = node.observation
            y = sales[node.key]
            for j, row in enumerate(by_price[node.key]):
                product = instance.products[j]
                for k, price in enumerate(product.prices):
                    bound = demand(product, price, event.shock.epsilon, event.shock.delta[j])
                    model.add_constraint(row[k] <= bound * weights[event.parent][j][k])
                model.add_constraint(y[j] == model.sum(row))
            starting = instance.initial_inventory if node.previous is None else inventory[node.previous]
            available = tuple(starting[i] + receipts[event.parent][i] for i in components)
            if kind is not FormulationKind.TS_CLAIRVOYANT:
                available_by_pre[event.parent] = available
            for i, bom_row in enumerate(instance.bom):
                consumption = model.sum(bom_row[j] * y[j] for j in products)
                model.add_constraint(inventory[node.key][i] + consumption == available[i])

        # M1 uses node masses, charging each order when issued.
        purchases = model.sum(
            node.probability * model.dot(orders[node.id], instance.purchase_cost) for node in tree.pre
        )
        holding = model.sum(node.probability * model.dot(inventory[node.key], instance.holding_cost)
                            for node in recourse)
        costs = purchases + holding
        operating = model.sum(
            node.probability * (
                model.sum(model.dot(row, instance.products[j].prices)
                          for j, row in enumerate(by_price[node.key]))
                - model.dot(inventory[node.key], instance.holding_cost)
            )
            for node in recourse
        )
        model.maximize(operating - purchases)
    except Exception:
        model.end()
        raise
    leaves = sum(node.period == tree.horizon for node in tree.post)
    return Formulation(model, orders, weights, sales, by_price, inventory, leaves, available_by_pre,
                       costs, perf_counter() - start)


@dataclass(frozen=True)
class SolveOptions:
    time_limit: float = 60.0
    threads: int = 1
    random_seed: int = 13
    mip_gap: float = 0.0
    absolute_mip_gap: float = 0.0
    feasibility_tolerance: float = 1e-8
    integrality_tolerance: float = 1e-8

    def __post_init__(self):
        positive_int(self.threads, "Threads")
        if type(self.random_seed) is not int or self.random_seed < 0:
            raise ValueError("Solver random seed must be a nonnegative integer")
        for value in (self.mip_gap, self.absolute_mip_gap, self.integrality_tolerance):
            nonnegative(value, "Solver tolerance")
        for value in (self.time_limit, self.feasibility_tolerance):
            finite(value, "Time limit or feasibility tolerance")
            if value <= 0:
                raise ValueError("Time limit and feasibility tolerance must be positive")


@dataclass(frozen=True)
class SolveReport:
    status: str
    status_code: int
    has_incumbent: bool
    optimal: bool
    objective: float | None
    best_bound: float | None
    relative_gap: float | None
    solver_seconds: float
    deterministic_ticks: float
    wall_seconds: float
    nodes_processed: int
    variable_count: int
    constraint_count: int
    pre_nodes: int
    post_nodes: int
    leaves: int
    python: str
    docplex: str
    cplex_api: str
    cplex_runtime: str
    options: SolveOptions
    construction_seconds: float = 0.0
    binary_variables: int = 0
    integer_variables: int = 0
    nodes_remaining: int | None = None
    branch_and_bound: bool = False

@dataclass(frozen=True)
class SolveResult:
    report: SolveReport
    decisions: Decisions | None


def solve(formulation: Formulation, options: SolveOptions = SolveOptions(), *,
          optimality_target: int | None = None, construction_seconds: float | None = None) -> SolveResult:
    model = formulation.model
    context = solve_context.get()
    if context is not None and context.on_incumbent is not None and model.number_of_binary_variables:
        from docplex.mp.progress import SolutionListener

        class CheckpointListener(SolutionListener):
            def notify_solution(self, candidate):
                context.on_incumbent(_decisions(formulation, candidate), candidate.objective_value,
                                     self.current_progress_data)

        listener = CheckpointListener()
        model.add_progress_listener(listener)
    else:
        listener = None
    try:
        incumbent, report = solve_model(
            model, options, pre_nodes=len(formulation.orders), post_nodes=len(formulation.sales),
            leaves=formulation.leaves, optimality_target=optimality_target,
            construction_seconds=(formulation.construction_seconds
                                  if construction_seconds is None else construction_seconds),
        )
    finally:
        if listener is not None:
            model.remove_progress_listener(listener)
    return SolveResult(report, None if incumbent is None else _decisions(formulation, incumbent))


def _decisions(formulation, incumbent):
    def values(variables):
        return tuple(incumbent.get_value(variable) for variable in variables)

    pre = {
        key: PreDecision(values(x), tuple(values(row) for row in formulation.price_weights[key]))
        for key, x in formulation.orders.items()
    }
    post = {
        key: PostDecision(
            values(y), tuple(values(row) for row in formulation.sales_by_price[key]),
            values(formulation.inventory[key]),
        )
        for key, y in formulation.sales.items()
    }
    return Decisions(pre, post)


def solve_model(model: Model, options: SolveOptions, *, pre_nodes: int, post_nodes: int,
                leaves: int, optimality_target: int | None = None, construction_seconds: float = 0.0):
    """Configure CPLEX and extract a certificate for a DOcplex model."""
    import cplex
    import docplex

    params = model.parameters
    params.threads = options.threads
    params.randomseed = options.random_seed
    params.mip.tolerances.mipgap = options.mip_gap
    params.mip.tolerances.absmipgap = options.absolute_mip_gap
    params.simplex.tolerances.feasibility = options.feasibility_tolerance
    params.mip.tolerances.integrality = options.integrality_tolerance
    if optimality_target is not None:
        params.optimalitytarget = optimality_target

    engine = model.get_cplex()
    context = solve_context.get()
    if context is not None:
        options = replace(options, time_limit=min(options.time_limit, context.require_time()))
    params.timelimit = options.time_limit
    start = perf_counter()
    incumbent = model.solve(log_output=False)
    elapsed = perf_counter() - start
    details = model.solve_details
    objective = incumbent.objective_value if incumbent is not None else None
    status = engine.solution.status
    # CPLEX 22.1.1 uses its MIQP search backend for a global nonconvex QP
    # even when every input variable is continuous.
    discrete_backend = (bool(model.number_of_integer_variables or model.number_of_binary_variables)
                        or (optimality_target == 3 and engine.get_problem_type() == engine.problem_type.MIQP))
    expected_status = status.MIP_optimal if discrete_backend else status.optimal
    optimal = incumbent is not None and details.status_code == expected_status
    bound = objective if optimal and not discrete_backend else details.best_bound
    # CPLEX also returns +/- 1e75 before finding a useful dual bound.
    best_bound = bound if isfinite(bound) and abs(bound) < 1e75 else None
    gap = details.mip_relative_gap
    nodes_remaining = None
    if discrete_backend:
        try:
            nodes_remaining = engine.solution.progress.get_num_nodes_remaining()
        except (AttributeError, cplex.exceptions.CplexError):
            pass
    report = SolveReport(
        status=details.status,
        status_code=details.status_code,
        has_incumbent=incumbent is not None,
        optimal=optimal,
        objective=objective,
        best_bound=best_bound,
        relative_gap=(0.0 if optimal and not discrete_backend else
                      gap if discrete_backend and incumbent is not None and isfinite(gap) else None),
        solver_seconds=details.time,
        deterministic_ticks=details.dettime,
        wall_seconds=elapsed,
        nodes_processed=details.nb_nodes_processed,
        variable_count=model.number_of_variables,
        constraint_count=model.number_of_constraints,
        pre_nodes=pre_nodes,
        post_nodes=post_nodes,
        leaves=leaves,
        python=python_version(),
        docplex=docplex.__version__,
        cplex_api=cplex.__version__,
        cplex_runtime=engine.get_version(),
        options=options,
        construction_seconds=construction_seconds,
        binary_variables=model.number_of_binary_variables,
        integer_variables=model.number_of_integer_variables,
        nodes_remaining=nodes_remaining,
        branch_and_bound=discrete_backend,
    )
    if context is not None:
        context.on_solve(report)
    return incumbent, report
