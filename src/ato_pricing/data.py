"""Physical and economic inputs and the shared v0 demand law."""

from dataclasses import dataclass
from math import isfinite

# Absolute feasibility tolerance of the physical verifier. The pricing rules use the
# same value to absorb solver residues in the own pre-decision availability.
FEASIBILITY_TOLERANCE = 1e-7


def finite(value: float, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(f"{name} must be a finite number")


def nonnegative(value: float, name: str) -> None:
    finite(value, name)
    if value < 0:
        raise ValueError(f"{name} must be nonnegative")


def available_inventory(values: tuple[float, ...],
                        tolerance: float = FEASIBILITY_TOLERANCE) -> tuple[float, ...]:
    """Own availability for a state-dependent rule.

    A value in [-tolerance, 0) is a solver or floating-point residue and becomes 0.
    A value below -tolerance is a physical violation and raises. Nonnegative values
    are returned unchanged.
    """
    checked = []
    for value in values:
        finite(value, "Available inventory")
        if value < -tolerance:
            raise ValueError(f"Available inventory must be nonnegative: {value!r} is below "
                             f"the feasibility tolerance -{tolerance!r}")
        checked.append(value if value >= 0 else 0.0)
    return tuple(checked)


def positive_int(value: int, name: str) -> None:
    if type(value) is not int or value < 1:
        raise ValueError(f"{name} must be a positive integer")


@dataclass(frozen=True)
class Product:
    a: float
    b: float
    prices: tuple[float, ...]

    def __post_init__(self):
        object.__setattr__(self, "prices", tuple(self.prices))
        for value in (self.a, self.b):
            finite(value, "Demand parameter")
            if value <= 0:
                raise ValueError("Demand parameters must be positive")
        if not self.prices:
            raise ValueError("Price grids cannot be empty")
        for price in self.prices:
            nonnegative(price, "Price")
        if any(low >= high for low, high in zip(self.prices, self.prices[1:])):
            raise ValueError("Prices must be in strictly increasing order without duplicates")


@dataclass(frozen=True)
class Receipt:
    """Prepaid initial pipeline, indexed by absolute period and zero-based component."""

    period: int
    component: int
    quantity: float

    def __post_init__(self):
        positive_int(self.period, "Receipt period")
        if type(self.component) is not int or self.component < 0:
            raise ValueError("Receipt component must be a nonnegative integer")
        nonnegative(self.quantity, "Receipt quantity")


@dataclass(frozen=True)
class Instance:
    horizon: int
    bom: tuple[tuple[float, ...], ...]
    products: tuple[Product, ...]
    purchase_cost: tuple[float, ...]
    holding_cost: tuple[float, ...]
    initial_inventory: tuple[float, ...]
    initial_pipeline: tuple[Receipt, ...] = ()

    def __post_init__(self):
        positive_int(self.horizon, "Horizon")
        object.__setattr__(self, "bom", tuple(tuple(row) for row in self.bom))
        for field in ("products", "purchase_cost", "holding_cost", "initial_inventory",
                      "initial_pipeline"):
            object.__setattr__(self, field, tuple(getattr(self, field)))
        if not self.bom or not self.products:
            raise ValueError("At least one component and one product are required")
        if any(len(row) != len(self.products) for row in self.bom):
            raise ValueError("BOM columns must match the products")
        for row in self.bom:
            for quantity in row:
                nonnegative(quantity, "BOM quantity")
        if any(not any(column) for column in zip(*self.bom)):
            raise ValueError("Every product must consume at least one component")
        for field in ("purchase_cost", "holding_cost", "initial_inventory"):
            vector = getattr(self, field)
            if len(vector) != len(self.bom):
                raise ValueError(f"{field} must have one entry per component")
            for value in vector:
                nonnegative(value, field)
        if any(cost == 0 for cost in self.purchase_cost):
            raise ValueError("Purchase costs must be positive")
        if any(receipt.component >= len(self.bom) for receipt in self.initial_pipeline):
            raise ValueError("Initial pipeline references an unknown component")


@dataclass(frozen=True)
class Shock:
    epsilon: float
    delta: tuple[float, ...]
    lead_times: tuple[int, ...]

    def __post_init__(self):
        object.__setattr__(self, "delta", tuple(self.delta))
        object.__setattr__(self, "lead_times", tuple(self.lead_times))
        finite(self.epsilon, "Epsilon")
        if self.epsilon <= 0:
            raise ValueError("Epsilon must be positive")
        for value in self.delta:
            finite(value, "Delta")
        for lead in self.lead_times:
            positive_int(lead, "Lead time")

    def validate_for(self, instance: Instance) -> None:
        if len(self.delta) != len(instance.products) or len(self.lead_times) != len(instance.bom):
            raise ValueError("Shock dimensions must match products and components")


def demand(product: Product, price: float, epsilon: float, delta: float) -> float:
    raw = epsilon * (product.a - product.b * price) + delta
    finite(raw, "Raw demand")
    return max(0.0, raw)
