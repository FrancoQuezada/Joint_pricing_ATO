"""Independent physical and economic replay of exported node decisions."""

from dataclasses import dataclass
from math import fsum, isclose

from .data import Instance, Receipt, demand, finite
from .solution import Decisions
from .tree import ScenarioTree


@dataclass(frozen=True)
class PeriodLedger:
    period: int
    pre_node: str
    probability: float
    prices: tuple[float, ...]
    orders: tuple[float, ...]
    receipts: tuple[float, ...]
    available: tuple[float, ...]
    demand: tuple[float, ...]
    sales: tuple[float, ...]
    lost_sales: tuple[float, ...]
    ending_inventory: tuple[float, ...]
    pending: tuple[Receipt, ...]
    revenue: float
    purchases: float
    holding: float


@dataclass(frozen=True)
class Verification:
    passed: bool
    recomputed_objective: float
    objective_residual: float
    residuals: dict[str, float]
    ledger: dict[str, PeriodLedger]
    information_consistent: bool
    feasibility_tolerance: float
    objective_absolute_tolerance: float
    objective_relative_tolerance: float


def _check_vector(values, dimension, name):
    if len(values) != dimension:
        raise ValueError(f"{name} has the wrong dimension")
    for value in values:
        finite(value, name)


def verify(instance: Instance, tree: ScenarioTree, decisions: Decisions, objective: float,
           *, feasibility_tolerance: float = 1e-7, objective_absolute_tolerance: float = 1e-7,
           objective_relative_tolerance: float = 1e-9) -> Verification:
    """Replay each leaf chronologically with a dated receipt ledger and weight its profit."""
    tree.validate_for(instance)
    finite(objective, "Reported objective")
    for value in (feasibility_tolerance, objective_absolute_tolerance, objective_relative_tolerance):
        finite(value, "Verification tolerance")
        if value < 0:
            raise ValueError("Verification tolerances must be nonnegative")

    pre = {node.id: node for node in tree.pre}
    post = {node.id: node for node in tree.post}
    if set(decisions.pre) != pre.keys() or set(decisions.post) != post.keys():
        raise ValueError("Decisions must cover exactly the pre- and post-event nodes")
    information_consistent = (
        len(pre) == len(tree.pre) == len({node.history for node in tree.pre})
        and len(post) == len(tree.post) == len({node.history for node in tree.post})
    )
    residuals = dict(nonnegativity=0.0, price=0.0, demand=0.0, disaggregation=0.0, balance=0.0)

    def record(kind, *errors):
        residuals[kind] = max(residuals[kind], *errors)

    components = range(len(instance.bom))
    products = instance.products
    selections = {}
    for key, action in decisions.pre.items():
        _check_vector(action.orders, len(components), "Orders")
        if len(action.price_weights) != len(products):
            raise ValueError("Price weights must have one row per product")
        record("nonnegativity", *(-value for value in action.orders))
        selected = []
        for weights, product in zip(action.price_weights, products):
            _check_vector(weights, len(product.prices), "Price weights")
            index = max(range(len(weights)), key=weights.__getitem__)
            selected.append(index)
            record("price", abs(fsum(weights) - 1),
                   *(abs(value - (k == index)) for k, value in enumerate(weights)))
        selections[key] = selected

    ledger = {}
    weighted_profit = []
    for leaf in tree.post:
        if leaf.period != tree.horizon:
            continue
        path = [leaf]
        while pre[path[-1].parent].previous is not None:
            path.append(post[pre[path[-1].parent].previous])
        stock = instance.initial_inventory
        pipeline = list(instance.initial_pipeline)
        profit = []
        for event in reversed(path):
            before = pre[event.parent]
            information_consistent &= before.history == event.history[:-1]
            action = decisions.pre[before.id]
            after = decisions.post[event.id]
            _check_vector(after.sales, len(products), "Sales")
            _check_vector(after.inventory, len(components), "Inventory")
            if len(after.sales_by_price) != len(products):
                raise ValueError("Sales by price must have one row per product")

            receipts = tuple(fsum(r.quantity for r in pipeline
                                  if r.period == event.period and r.component == i)
                             for i in components)
            available = tuple(stock[i] + receipts[i] for i in components)
            pipeline = [r for r in pipeline if r.period > event.period]
            for i, quantity in enumerate(action.orders):
                if quantity > 0:
                    pipeline.append(Receipt(event.period + event.shock.lead_times[i], i, quantity))

            prices, demands, lost = [], [], []
            for j, product in enumerate(products):
                selected = selections[before.id][j]
                price = product.prices[selected]
                cap = demand(product, price, event.shock.epsilon, event.shock.delta[j])
                sold = after.sales[j]
                row = after.sales_by_price[j]
                _check_vector(row, len(product.prices), "Sales by price")
                record("nonnegativity", -sold, *(-value for value in row))
                record("disaggregation", abs(sold - fsum(row)), abs(row[selected] - sold))
                record("demand", sold - cap, row[selected] - cap,
                       *(value for k, value in enumerate(row) if k != selected))
                prices.append(price)
                demands.append(cap)
                lost.append(cap - sold)

            stock = tuple(available[i] - fsum(a * y for a, y in zip(row, after.sales))
                          for i, row in enumerate(instance.bom))
            record("nonnegativity", *(-value for value in stock + after.inventory))
            record("balance", *(abs(a - b) for a, b in zip(stock, after.inventory)))
            revenue = fsum(p * y for p, y in zip(prices, after.sales))
            purchases = fsum(c * x for c, x in zip(instance.purchase_cost, action.orders))
            holding = fsum(h * quantity for h, quantity in zip(instance.holding_cost, stock))
            profit.append(revenue - purchases - holding)
            ledger[event.id] = PeriodLedger(
                event.period, before.id, event.probability, tuple(prices), action.orders,
                receipts, available, tuple(demands), after.sales, tuple(lost), stock,
                tuple(sorted(pipeline, key=lambda receipt: (receipt.period, receipt.component))),
                revenue, purchases, holding,
            )
        weighted_profit.append(leaf.probability * fsum(profit))

    recomputed = fsum(weighted_profit)
    objective_matches = isclose(recomputed, objective, abs_tol=objective_absolute_tolerance,
                                rel_tol=objective_relative_tolerance)
    passed = information_consistent and objective_matches and max(residuals.values()) <= feasibility_tolerance
    return Verification(
        passed, recomputed, abs(recomputed - objective), residuals, ledger,
        information_consistent, feasibility_tolerance,
        objective_absolute_tolerance, objective_relative_tolerance,
    )
