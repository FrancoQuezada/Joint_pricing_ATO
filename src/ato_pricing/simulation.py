"""Solver-independent execution of one causal policy on one realized path."""

from dataclasses import dataclass
from math import fsum
from typing import Callable, Protocol

from .data import Instance, Receipt, Shock, demand, finite, nonnegative
from .uncertainty import History

ACTION_TOLERANCE = 1e-7


@dataclass(frozen=True)
class PreState:
    period: int
    opening_inventory: tuple[float, ...]
    receipts: tuple[float, ...]
    available: tuple[float, ...]
    pending: tuple[Receipt, ...]
    history: History
    action_tolerance: float


@dataclass(frozen=True)
class PreAction:
    prices: tuple[float, ...]
    orders: tuple[float, ...]


@dataclass(frozen=True)
class PostState:
    before: PreState
    action: PreAction
    shock: Shock
    demand: tuple[float, ...]
    pending: tuple[Receipt, ...]

    @property
    def history(self) -> History:
        return self.before.history + (self.shock,)


class Policy(Protocol):
    def pre_decision(self, instance: Instance, state: PreState) -> PreAction: ...

    def post_decision(self, instance: Instance, state: PostState) -> tuple[float, ...]: ...


@dataclass(frozen=True)
class PeriodRecord:
    state: PostState
    sales: tuple[float, ...]
    lost_sales: tuple[float, ...]
    consumption: tuple[float, ...]
    ending_inventory: tuple[float, ...]
    order_adjustments: tuple[float, ...]
    sales_adjustments: tuple[float, ...]
    revenue: float
    purchases: float
    holding: float
    profit: float


@dataclass(frozen=True)
class TrajectoryResult:
    periods: tuple[PeriodRecord, ...]
    profit: float
    action_tolerance: float


def _check_vector(values, dimension, name):
    if len(values) != dimension:
        raise ValueError(f"{name} must have {dimension} entries")
    for value in values:
        finite(value, name)


def validate_pre_action(instance: Instance, action: PreAction, tolerance: float) -> PreAction:
    _check_vector(action.prices, len(instance.products), "Prices")
    _check_vector(action.orders, len(instance.bom), "Orders")
    for price, product in zip(action.prices, instance.products):
        if price not in product.prices:
            raise ValueError(f"Price {price} is outside the product's catalog")
    if any(quantity < -tolerance for quantity in action.orders):
        raise ValueError("Orders must be nonnegative")
    return PreAction(tuple(action.prices), tuple(max(0.0, quantity) for quantity in action.orders))


def validate_sales(instance: Instance, state: PostState, requested: tuple[float, ...],
                   tolerance: float) -> tuple[tuple[float, ...], tuple[float, ...]]:
    _check_vector(requested, len(instance.products), "Sales")
    if any(quantity < -tolerance for quantity in requested):
        raise ValueError("Sales must be nonnegative")
    if any(quantity - cap > tolerance for quantity, cap in zip(requested, state.demand)):
        raise ValueError("Sales exceed realized demand")

    sales = tuple(min(cap, max(0.0, quantity)) for quantity, cap in zip(requested, state.demand))
    consumption = tuple(fsum(a * y for a, y in zip(row, sales)) for row in instance.bom)
    factor = 1.0
    for used, available in zip(consumption, state.before.available):
        if used - available > tolerance:
            raise ValueError("Assembly consumes more than the available components")
        if used > available:
            factor = min(factor, available / used)
    if factor < 1:
        sales = tuple(factor * quantity for quantity in sales)
        if any(abs(executed - proposed) > tolerance for executed, proposed in zip(sales, requested)):
            raise ValueError("Feasibility would require a material sales adjustment")
        consumption = tuple(fsum(a * y for a, y in zip(row, sales)) for row in instance.bom)
        if any(used - available > tolerance for used, available in
               zip(consumption, state.before.available)):
            raise ValueError("Adjusted sales still exceed the available components")
    return sales, consumption


def _pipeline(receipts) -> tuple[Receipt, ...]:
    due = {}
    for receipt in receipts:
        if receipt.quantity:
            due.setdefault((receipt.period, receipt.component), []).append(receipt.quantity)
    return tuple(Receipt(period, component, fsum(due[period, component]))
                 for period, component in sorted(due))


def simulate(instance: Instance, path: History, policy: Policy, *,
             tolerance: float = ACTION_TOLERANCE, committed: tuple[PeriodRecord, ...] = (),
             on_period: Callable[[PeriodRecord], None] | None = None) -> TrajectoryResult:
    """Apply current shocks after predecision, optionally continuing a verified committed prefix.

    The caller verifies the integrity and accounting of the archived prefix before passing it in.
    A period callback receives the new ledger after both actions have been implemented.
    """
    nonnegative(tolerance, "Action tolerance")
    if len(path) != instance.horizon:
        raise ValueError("The simulation path must have one shock per economic period")

    if len(committed) > len(path) or any(row.state.before.period != t or row.state.shock != path[t - 1]
                                       or row.state.before.action_tolerance != tolerance
                                       for t, row in enumerate(committed, 1)):
        raise ValueError("Committed prefix does not match the simulation path")
    last = committed[-1] if committed else None
    history = last.state.history if last else ()
    inventory = last.ending_inventory if last else instance.initial_inventory
    pending = last.state.pending if last else _pipeline(instance.initial_pipeline)
    records = list(committed)
    for period in range(len(records) + 1, instance.horizon + 1):
        deliveries = tuple(receipt for receipt in pending if receipt.period == period)
        received = tuple(fsum(r.quantity for r in deliveries if r.component == i)
                         for i in range(len(instance.bom)))
        available = tuple(fsum((stock, arrival)) for stock, arrival in zip(inventory, received))
        pending = tuple(receipt for receipt in pending if receipt.period > period)
        before = PreState(period, inventory, received, available, pending, history, tolerance)
        proposed = policy.pre_decision(instance, before)
        action = validate_pre_action(instance, proposed, tolerance)
        order_adjustments = tuple(new - old for new, old in zip(action.orders, proposed.orders))

        shock = path[period - 1]
        shock.validate_for(instance)
        demand_now = tuple(demand(product, price, shock.epsilon, delta)
                           for product, price, delta in zip(instance.products, action.prices, shock.delta))
        new_receipts = tuple(Receipt(period + lead, i, quantity)
                             for i, (lead, quantity) in enumerate(zip(shock.lead_times, action.orders))
                             if quantity > 0)
        pending = _pipeline(pending + new_receipts)
        after = PostState(before, action, shock, demand_now, pending)
        requested = tuple(policy.post_decision(instance, after))
        sales, consumption = validate_sales(instance, after, requested, tolerance)

        # The scaling in validate_sales can leave roundoff below zero at a binding resource.
        inventory = tuple(max(0.0, stock - used) for stock, used in zip(available, consumption))
        revenue = fsum(price * sale for price, sale in zip(action.prices, sales))
        purchases = fsum(cost * order for cost, order in zip(instance.purchase_cost, action.orders))
        holding = fsum(cost * stock for cost, stock in zip(instance.holding_cost, inventory))
        records.append(PeriodRecord(
            after, sales, tuple(cap - sale for cap, sale in zip(demand_now, sales)), consumption,
            inventory, order_adjustments,
            tuple(new - old for new, old in zip(sales, requested)),
            revenue, purchases, holding, fsum((revenue, -purchases, -holding)),
        ))
        history = after.history
        if on_period is not None:
            on_period(records[-1])
    return TrajectoryResult(tuple(records), fsum(row.profit for row in records), tolerance)
