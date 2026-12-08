"""Solver-independent, JSON-compatible decision records."""

from dataclasses import dataclass


@dataclass(frozen=True)
class PreDecision:
    orders: tuple[float, ...]
    price_weights: tuple[tuple[float, ...], ...]

    def __post_init__(self):
        object.__setattr__(self, "orders", tuple(self.orders))
        object.__setattr__(self, "price_weights", tuple(tuple(row) for row in self.price_weights))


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
