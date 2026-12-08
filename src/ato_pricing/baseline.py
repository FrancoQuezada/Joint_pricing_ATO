"""Node-based MILP for the finite v0 tree. CPLEX is loaded only on use."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from platform import python_version
from time import perf_counter
from typing import TYPE_CHECKING

from .data import Instance, demand, finite, nonnegative, positive_int
from .solution import Decisions, PostDecision, PreDecision
from .tree import ScenarioTree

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

    def __enter__(self) -> Formulation:
        return self

    def __exit__(self, *exc):
        self.model.end()


def build_model(instance: Instance, tree: ScenarioTree, *,
                fixed_root: PreDecision | None = None) -> Formulation:
    """Build the same finite-tree MILP for a full instance or a remaining window."""
    tree.validate_for(instance)
    from docplex.mp.model import Model

    model = Model("ato_pricing_v0")
    components = range(len(instance.bom))
    products = range(len(instance.products))

    def continuous_vector(name, node, indices):
        return tuple(model.continuous_var(lb=0, name=f"{name}_{node}_{i}") for i in indices)

    orders, weights, sales, by_price, inventory = {}, {}, {}, {}, {}
    try:
        # M2 and variable domains at pre-event nodes.
        for node in tree.pre:
            orders[node.id] = continuous_vector("x", node.id, components)
            weights[node.id] = tuple(
                tuple(model.binary_var(name=f"w_{node.id}_{j}_{k}") for k in range(len(p.prices)))
                for j, p in enumerate(instance.products)
            )
            for row in weights[node.id]:
                model.add_constraint(model.sum(row) == 1)

        if fixed_root is not None:
            root = tree.pre[0].id
            for variable, value in zip(orders[root], fixed_root.orders, strict=True):
                nonnegative(value, "Fixed root order")
                model.add_constraint(variable == value)
            for row, fixed_row in zip(weights[root], fixed_root.price_weights, strict=True):
                if any(weight not in (0, 1) for weight in fixed_row) or sum(fixed_row) != 1:
                    raise ValueError("Fixed root prices require one-hot weights")
                for variable, value in zip(row, fixed_row, strict=True):
                    model.add_constraint(variable == value)

        for node in tree.post:
            sales[node.id] = continuous_vector("y", node.id, products)
            inventory[node.id] = continuous_vector("I", node.id, components)
            by_price[node.id] = tuple(
                continuous_vector(f"ybar_{j}", node.id, range(len(p.prices)))
                for j, p in enumerate(instance.products)
            )

        # R1 and R2 from previously announced lead times on the ancestor chain.
        pre_nodes = {node.id: node for node in tree.pre}
        post_nodes = {node.id: node for node in tree.post}
        availability = {}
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
            starting = instance.initial_inventory if node.previous is None else inventory[node.previous]
            availability[node.id] = tuple(starting[i] + model.sum(arrivals[i]) for i in components)

        # M3, M4 and M5 after the hazard.
        for node in tree.post:
            y = sales[node.id]
            for j, product in enumerate(instance.products):
                row = by_price[node.id][j]
                for k, price in enumerate(product.prices):
                    bound = demand(product, price, node.shock.epsilon, node.shock.delta[j])
                    model.add_constraint(row[k] <= bound * weights[node.parent][j][k])
                model.add_constraint(y[j] == model.sum(row))
            for i, bom_row in enumerate(instance.bom):
                consumption = model.sum(bom_row[j] * y[j] for j in products)
                model.add_constraint(inventory[node.id][i] + consumption == availability[node.parent][i])

        # M1 uses node masses, charging each order when issued.
        purchases = model.sum(
            node.probability * model.dot(orders[node.id], instance.purchase_cost) for node in tree.pre
        )
        operating = model.sum(
            node.probability * (
                model.sum(model.dot(by_price[node.id][j], p.prices)
                          for j, p in enumerate(instance.products))
                - model.dot(inventory[node.id], instance.holding_cost)
            )
            for node in tree.post
        )
        model.maximize(operating - purchases)
    except Exception:
        model.end()
        raise
    leaves = sum(node.period == tree.horizon for node in tree.post)
    return Formulation(model, orders, weights, sales, by_price, inventory, leaves)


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


@dataclass(frozen=True)
class SolveResult:
    report: SolveReport
    decisions: Decisions | None


def solve(formulation: Formulation, options: SolveOptions = SolveOptions()) -> SolveResult:
    import cplex
    import docplex

    model = formulation.model
    params = model.parameters
    params.timelimit = options.time_limit
    params.threads = options.threads
    params.randomseed = options.random_seed
    params.mip.tolerances.mipgap = options.mip_gap
    params.mip.tolerances.absmipgap = options.absolute_mip_gap
    params.simplex.tolerances.feasibility = options.feasibility_tolerance
    params.mip.tolerances.integrality = options.integrality_tolerance

    engine = model.get_cplex()
    start = perf_counter()
    incumbent = model.solve(log_output=False)
    elapsed = perf_counter() - start
    details = model.solve_details
    objective = incumbent.objective_value if incumbent is not None else None
    status = engine.solution.status
    bound = details.best_bound
    # CPLEX also returns +/- 1e75 before finding a useful dual bound.
    best_bound = bound if isfinite(bound) and abs(bound) < 1e75 else None
    gap = details.mip_relative_gap
    report = SolveReport(
        status=details.status,
        status_code=details.status_code,
        has_incumbent=incumbent is not None,
        optimal=incumbent is not None and details.status_code == status.MIP_optimal,
        objective=objective,
        best_bound=best_bound,
        relative_gap=gap if incumbent is not None and isfinite(gap) else None,
        solver_seconds=details.time,
        deterministic_ticks=details.dettime,
        wall_seconds=elapsed,
        nodes_processed=details.nb_nodes_processed,
        variable_count=model.number_of_variables,
        constraint_count=model.number_of_constraints,
        pre_nodes=len(formulation.orders),
        post_nodes=len(formulation.sales),
        leaves=formulation.leaves,
        python=python_version(),
        docplex=docplex.__version__,
        cplex_api=cplex.__version__,
        cplex_runtime=engine.get_version(),
        options=options,
    )
    if incumbent is None:
        return SolveResult(report, None)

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
    return SolveResult(report, Decisions(pre, post))
