"""Solver-independent, JSON-compatible decision records."""

from dataclasses import dataclass
from enum import Enum

from .data import Instance, finite
from .simulation import PreAction


class FormulationKind(str, Enum):
    MS_TREE = "MS-TREE"
    TS_COMMIT = "TS-COMMIT"
    TS_CLAIRVOYANT = "TS-CLAIRVOYANT"


def leaf_event_key(leaf_id: str, event_id: str) -> str:
    """Key a recourse decision by terminal leaf and by event along that leaf."""
    return f"{leaf_id}_{event_id}"


@dataclass(frozen=True)
class PreDecision:
    orders: tuple[float, ...]
    price_weights: tuple[tuple[float, ...], ...]

    def __post_init__(self):
        object.__setattr__(self, "orders", tuple(self.orders))
        object.__setattr__(self, "price_weights", tuple(tuple(row) for row in self.price_weights))


def decode_pre_action(instance: Instance, decision: PreDecision, tolerance: float) -> PreAction:
    prices = []
    for product, row in zip(instance.products, decision.price_weights, strict=True):
        if len(row) != len(product.prices):
            raise ValueError("The price selector has the wrong dimension")
        for weight in row:
            finite(weight, "Price selector")
        index = max(range(len(row)), key=row.__getitem__)
        if any(abs(weight - (k == index)) > tolerance for k, weight in enumerate(row)):
            raise ValueError("The incumbent price selector is not integral")
        prices.append(product.prices[index])
    return PreAction(tuple(prices), decision.orders)


def encode_pre_action(instance: Instance, action: PreAction) -> PreDecision:
    return PreDecision(
        action.orders,
        tuple(tuple(int(price == chosen) for price in product.prices)
              for product, chosen in zip(instance.products, action.prices, strict=True)),
    )


@dataclass(frozen=True)
class PostDecision:
    sales: tuple[float, ...]
    sales_by_price: tuple[tuple[float, ...], ...]
    inventory: tuple[float, ...]

    def __post_init__(self):
        object.__setattr__(self, "sales", tuple(self.sales))
        object.__setattr__(self, "sales_by_price", tuple(tuple(row) for row in self.sales_by_price))
        object.__setattr__(self, "inventory", tuple(self.inventory))


@dataclass(frozen=True)
class Decisions:
    pre: dict[str, PreDecision]
    post: dict[str, PostDecision]

    @classmethod
    def from_dict(cls, data: dict) -> "Decisions":
        return cls(
            {key: PreDecision(**values) for key, values in data["pre"].items()},
            {key: PostDecision(**values) for key, values in data["post"].items()},
        )
