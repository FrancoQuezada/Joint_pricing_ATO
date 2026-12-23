"""Independent physical and economic replay of exported node decisions."""

from dataclasses import dataclass, replace
from math import fsum, isclose

from .solve_context import timed_verification
from .data import FEASIBILITY_TOLERANCE, Instance, Receipt, demand, finite
from .simulation import TrajectoryResult
from .solution import Decisions, FormulationKind, PostDecision, encode_pre_action, leaf_event_key
from .tree import ScenarioTree


@dataclass(frozen=True)
class PeriodLedger:
    period: int
    pre_node: str
    probability: float
    prices: tuple[float, ...] | None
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


@timed_verification
def verify(instance: Instance, tree: ScenarioTree, decisions: Decisions, objective: float,
           *, feasibility_tolerance: float = FEASIBILITY_TOLERANCE, objective_absolute_tolerance: float = 1e-7,
           objective_relative_tolerance: float = 1e-9,
           kind: FormulationKind = FormulationKind.MS_TREE,
           relaxed_prices: bool = False,
           scalar_prices: dict[str, tuple[float, ...]] | None = None) -> Verification:
    """Replay each leaf and check decision sharing under the specified information regime."""
    tree.validate_for(instance)
    kind = FormulationKind(kind)
    finite(objective, "Reported objective")
    for value in (feasibility_tolerance, objective_absolute_tolerance, objective_relative_tolerance):
        finite(value, "Verification tolerance")
        if value < 0:
            raise ValueError("Verification tolerances must be nonnegative")

    pre = {node.id: node for node in tree.pre}
    post = {node.id: node for node in tree.post}
    if set(decisions.pre) != pre.keys():
        raise ValueError("Decisions must cover exactly the pre- and post-event nodes")
    if scalar_prices is not None and (kind is not FormulationKind.MS_TREE or relaxed_prices
                                      or scalar_prices.keys() != pre.keys()):
        raise ValueError("Scalar prices require one price vector per causal pre-decision node")
    information_consistent = (
        len(pre) == len(tree.pre) == len({node.history for node in tree.pre})
        and len(post) == len(tree.post) == len({node.history for node in tree.post})
    )
    residuals = dict(nonnegativity=0.0, price=0.0, demand=0.0, disaggregation=0.0, balance=0.0)
    if kind is not FormulationKind.MS_TREE:
        residuals["open_loop"] = 0.0

    def record(kind, *errors):
        residuals[kind] = max(residuals[kind], *errors)

    components = range(len(instance.bom))
    products = instance.products
    selections = {}
    first_by_period = {}
    for key, action in decisions.pre.items():
        _check_vector(action.orders, len(components), "Orders")
        record("nonnegativity", *(-value for value in action.orders))
        if scalar_prices is not None:
            _check_vector(scalar_prices[key], len(products), "Scalar prices")
            for price, product in zip(scalar_prices[key], products):
                record("price", product.prices[0] - price, price - product.prices[-1])
            if action.price_weights:
                raise ValueError("Scalar decisions have no price weights")
            continue
        if len(action.price_weights) != len(products):
            raise ValueError("Price weights must have one row per product")
        selected = []
        for weights, product in zip(action.price_weights, products):
            _check_vector(weights, len(product.prices), "Price weights")
            index = max(range(len(weights)), key=weights.__getitem__)
            selected.append(index)
            if relaxed_prices:
                record("price", abs(fsum(weights) - 1), *(-value for value in weights))
            else:
                record("price", abs(fsum(weights) - 1),
                       *(abs(value - (k == index)) for k, value in enumerate(weights)))
        selections[key] = selected
        if kind is not FormulationKind.MS_TREE:
            first = first_by_period.setdefault(pre[key].period, action)
            record("open_loop", *(abs(a - b) for a, b in zip(action.orders, first.orders)))
            for row, first_row in zip(action.price_weights, first.price_weights):
                record("open_loop", *(abs(a - b) for a, b in zip(row, first_row)))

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
            key = leaf_event_key(leaf.id, event.id) if kind is FormulationKind.TS_CLAIRVOYANT else event.id
            if key not in decisions.post:
                raise ValueError("Decisions must cover exactly the pre- and post-event nodes")
            after = decisions.post[key]
            _check_vector(after.sales, len(products), "Sales")
            _check_vector(after.inventory, len(components), "Inventory")
            expected_rows = len(products) if scalar_prices is None else 0
            if len(after.sales_by_price) != expected_rows:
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
                sold = after.sales[j]
                if scalar_prices is not None:
                    price = scalar_prices[before.id][j]
                    cap = demand(product, price, event.shock.epsilon, event.shock.delta[j])
                    record("nonnegativity", -sold)
                    record("demand", sold - cap)
                    prices.append(price)
                    demands.append(cap)
                    lost.append(cap - sold)
                    continue
                selected = selections[before.id][j]
                price = product.prices[selected]
                row = after.sales_by_price[j]
                _check_vector(row, len(product.prices), "Sales by price")
                record("nonnegativity", -sold, *(-value for value in row))
                record("disaggregation", abs(sold - fsum(row)))
                if relaxed_prices:
                    caps = tuple(demand(product, p, event.shock.epsilon, event.shock.delta[j]) * weight
                                 for p, weight in zip(product.prices, action.price_weights[j]))
                    cap = fsum(caps)
                    record("demand", sold - cap, *(y - d for y, d in zip(row, caps)))
                else:
                    cap = demand(product, price, event.shock.epsilon, event.shock.delta[j])
                    record("disaggregation", abs(row[selected] - sold))
                    record("demand", sold - cap, row[selected] - cap,
                           *(value for k, value in enumerate(row) if k != selected))
                prices.append(price)
                demands.append(cap)
                lost.append(cap - sold)

            stock = tuple(available[i] - fsum(a * y for a, y in zip(row, after.sales))
                          for i, row in enumerate(instance.bom))
            record("nonnegativity", *(-value for value in stock + after.inventory))
            record("balance", *(abs(a - b) for a, b in zip(stock, after.inventory)))
            if relaxed_prices:
                revenue = fsum(p * y for product, row in zip(products, after.sales_by_price)
                               for p, y in zip(product.prices, row))
            else:
                revenue = fsum(p * y for p, y in zip(prices, after.sales))
            purchases = fsum(c * x for c, x in zip(instance.purchase_cost, action.orders))
            holding = fsum(h * quantity for h, quantity in zip(instance.holding_cost, stock))
            profit.append(revenue - purchases - holding)
            mass = leaf.probability if kind is FormulationKind.TS_CLAIRVOYANT else event.probability
            ledger[key] = PeriodLedger(
                event.period, before.id, mass, None if relaxed_prices else tuple(prices), action.orders,
                receipts, available, tuple(demands), after.sales, tuple(lost), stock,
                tuple(sorted(pipeline, key=lambda receipt: (receipt.period, receipt.component))),
                revenue, purchases, holding,
            )
        weighted_profit.append(leaf.probability * fsum(profit))

    if set(decisions.post) != ledger.keys():
        raise ValueError("Decisions must cover exactly the pre- and post-event nodes")
    information_consistent &= residuals.get("open_loop", 0.0) <= feasibility_tolerance
    recomputed = fsum(weighted_profit)
    objective_matches = isclose(recomputed, objective, abs_tol=objective_absolute_tolerance,
                                rel_tol=objective_relative_tolerance)
    passed = information_consistent and objective_matches and max(residuals.values()) <= feasibility_tolerance
    return Verification(
        passed, recomputed, abs(recomputed - objective), residuals, ledger,
        information_consistent, feasibility_tolerance,
        objective_absolute_tolerance, objective_relative_tolerance,
    )


def verify_trajectory(instance: Instance, trajectory: TrajectoryResult) -> Verification:
    """Replay executed actions with the independent verifier after simulation."""
    history = tuple(row.state.shock for row in trajectory.periods)
    tree = ScenarioTree.from_paths(instance.horizon, ((history, 1.0),))
    pre, post = {}, {}
    for before, after, row in zip(tree.pre, tree.post, trajectory.periods):
        action = row.state.action
        pre[before.id] = encode_pre_action(instance, action)
        weights = pre[before.id].price_weights
        post[after.id] = PostDecision(
            row.sales, tuple(tuple(y * weight for weight in w) for y, w in zip(row.sales, weights)),
            row.ending_inventory,
        )
    check = verify(instance, tree, Decisions(pre, post), trajectory.profit,
                   feasibility_tolerance=trajectory.action_tolerance)

    def totals_by_date(receipts):
        amounts = {}
        for r in receipts:
            if r.quantity:
                amounts.setdefault((r.period, r.component), []).append(r.quantity)
        return {key: fsum(values) for key, values in amounts.items()}

    physical_residual = accounting_residual = 0.0
    same_history = check.information_consistent
    opening = instance.initial_inventory
    for event, row in zip(tree.post, trajectory.periods):
        actual = row.state
        expected = check.ledger[event.id]
        same_history &= actual.before.period == event.period and actual.history == event.history
        for observed, rebuilt in (
            (actual.before.opening_inventory, opening),
            (actual.before.receipts, expected.receipts),
            (actual.before.available, expected.available),
            (actual.demand, expected.demand),
            (row.lost_sales, expected.lost_sales),
            (row.consumption, tuple(a - b for a, b in zip(expected.available, expected.ending_inventory))),
        ):
            for value, reference in zip(observed, rebuilt, strict=True):
                finite(value, "Quantities in trajectory ledger")
                physical_residual = max(physical_residual, abs(value - reference))
        claimed = totals_by_date(actual.pending)
        rebuilt = totals_by_date(expected.pending)
        for key in claimed.keys() | rebuilt.keys():
            physical_residual = max(physical_residual, abs(claimed.get(key, 0) - rebuilt.get(key, 0)))
        for value, reference in (
            (row.revenue, expected.revenue), (row.purchases, expected.purchases),
            (row.holding, expected.holding), (row.profit, expected.revenue - expected.purchases - expected.holding),
        ):
            finite(value, "Amounts in trajectory ledger")
            accounting_residual = max(accounting_residual, abs(value - reference))
        opening = expected.ending_inventory
    return replace(
        check,
        passed=(check.passed and same_history and physical_residual <= check.feasibility_tolerance
                and accounting_residual <= check.objective_absolute_tolerance),
        information_consistent=same_history,
        residuals=dict(check.residuals, physical_ledger=physical_residual,
                       accounting_ledger=accounting_residual),
    )
