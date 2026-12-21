"""Frozen scalar price rules and catalog projection."""

from bisect import bisect_left
from dataclasses import dataclass, replace
from math import fsum

from .data import Instance, finite, nonnegative
from .simulation import PreState
from .uncertainty import History
from .vector_rule import FeatureScales


@dataclass(frozen=True)
class ScalarCoefficients:
    alpha: float
    beta: tuple[float, ...]
    gamma: tuple[float, ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "beta", tuple(self.beta))
        object.__setattr__(self, "gamma", tuple(self.gamma))
        for value in (self.alpha, *self.beta, *self.gamma):
            finite(value, "Scalar coefficient")


@dataclass(frozen=True)
class ScalarSelection:
    latent: tuple[float, ...]
    prices: tuple[float, ...]
    distances: tuple[float, ...]
    saturated: tuple[bool, ...]


@dataclass(frozen=True)
class ScalarRule:
    coefficients: tuple[tuple[ScalarCoefficients, ...], ...]
    prices: tuple[tuple[float, ...], ...]
    scales: FeatureScales

    def __post_init__(self):
        object.__setattr__(self, "coefficients", tuple(tuple(row) for row in self.coefficients))
        object.__setattr__(self, "prices", tuple(tuple(row) for row in self.prices))
        if not self.coefficients or not self.prices or len(self.prices) != len(self.scales.delta):
            raise ValueError("Scalar rules need a horizon and matching catalogs")
        for catalog in self.prices:
            if not catalog or tuple(sorted(set(catalog))) != catalog:
                raise ValueError("Catalog prices must be sorted and distinct")
            for price in catalog:
                nonnegative(price, "Catalog price")
        width = 1 + len(self.prices) + len(self.scales.lead)
        gamma_size = len(self.scales.inventory) if self.state_dependent else 0
        for offset, row in enumerate(self.coefficients):
            if len(row) != len(self.prices) or any(
                len(c.beta) != width * offset or len(c.gamma) != gamma_size for c in row
            ):
                raise ValueError("Scalar coefficients must match admissible features")

    @property
    def state_dependent(self) -> bool:
        return any(c.gamma for stage in self.coefficients for c in stage)

    @classmethod
    def from_dict(cls, data: dict) -> "ScalarRule":
        return cls(tuple(tuple(ScalarCoefficients(**c) for c in stage)
                         for stage in data["coefficients"]), data["prices"],
                   FeatureScales(**data["scales"]))

    def with_zero_inventory_coefficients(self) -> "ScalarRule":
        zero = (0.0,) * len(self.scales.inventory)
        return replace(self, coefficients=tuple(tuple(replace(c, gamma=zero) for c in row)
                                                 for row in self.coefficients))

    def validate_for(self, instance: Instance) -> None:
        if (len(self.coefficients) != instance.horizon or len(self.scales.lead) != len(instance.bom)
                or self.prices != tuple(product.prices for product in instance.products)):
            raise ValueError("Scalar rule must match instance horizon, components and catalogs")

    def evaluate(self, period: int, history: History,
                 available: tuple[float, ...] | None = None) -> tuple[float, ...]:
        phi = self.scales.history_features(period, history)
        if period > len(self.coefficients):
            raise ValueError("Period is outside the trained horizon")
        state = ()
        if self.state_dependent:
            if available is None:
                raise ValueError("SD pricing requires own pre-decision availability")
            for value in available:
                nonnegative(value, "Available inventory")
            state = tuple(value / scale for value, scale in zip(available, self.scales.inventory, strict=True))
        latent = tuple(
            fsum((c.alpha, *(b * x for b, x in zip(c.beta, phi, strict=True)),
                  *(g * b for g, b in zip(c.gamma, state, strict=True))))
            for c in self.coefficients[period - 1]
        )
        for value in latent:
            finite(value, "Latent price")
        return latent

    def select(self, period: int, history: History,
               available: tuple[float, ...] | None = None) -> ScalarSelection:
        latent = self.evaluate(period, history, available)
        projected = []
        for value, catalog in zip(latent, self.prices):
            index = bisect_left(catalog, value)
            if index == 0:
                price = catalog[0]
            elif index == len(catalog):
                price = catalog[-1]
            else:
                low, high = catalog[index - 1], catalog[index]
                price = low if value <= low + (high - low) / 2 else high
            projected.append(price)
        return ScalarSelection(latent, tuple(projected),
                               tuple(abs(a - b) for a, b in zip(latent, projected)),
                               tuple(x < row[0] or x > row[-1] for x, row in zip(latent, self.prices)))

    def select_state(self, state: PreState) -> ScalarSelection:
        return self.select(state.period, state.history, state.available)
