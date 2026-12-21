"""Frozen vector price rules and causal features, independent of the solver."""

from dataclasses import dataclass, replace
from math import fsum

from .data import Instance, finite, nonnegative, positive_int
from .simulation import PreState
from .uncertainty import History


@dataclass(frozen=True)
class FeatureScales:
    epsilon: float
    delta: tuple[float, ...]
    lead: tuple[float, ...]
    inventory: tuple[float, ...]

    def __post_init__(self):
        for field in ("delta", "lead", "inventory"):
            object.__setattr__(self, field, tuple(getattr(self, field)))
        for scale in (self.epsilon, *self.delta, *self.lead, *self.inventory):
            finite(scale, "Feature scale")
            if scale <= 0:
                raise ValueError("Feature scales must be positive")
        if len(self.lead) != len(self.inventory):
            raise ValueError("Lead and inventory scales must cover the same components")

    @classmethod
    def unit(cls, instance: Instance) -> "FeatureScales":
        components = (1.0,) * len(instance.bom)
        return cls(1.0, (1.0,) * len(instance.products), components, components)

    def history_features(self, period: int, history: History) -> tuple[float, ...]:
        positive_int(period, "Period")
        if len(history) != period - 1:
            raise ValueError("Features require exactly the history before the decision")
        return tuple(
            value
            for event in history
            for value in (event.epsilon / self.epsilon,
                          *(d / scale for d, scale in zip(event.delta, self.delta, strict=True)),
                          *(lead / scale for lead, scale in zip(event.lead_times, self.lead, strict=True)))
        )


@dataclass(frozen=True)
class VectorCoefficients:
    alpha: float
    beta: tuple[float, ...]
    gamma: tuple[float, ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "beta", tuple(self.beta))
        object.__setattr__(self, "gamma", tuple(self.gamma))
        for value in (self.alpha, *self.beta, *self.gamma):
            finite(value, "Rule coefficient")


@dataclass(frozen=True)
class PriceSelection:
    prices: tuple[float, ...]
    weights: tuple[tuple[float, ...], ...]
    simplex_residuals: tuple[float, ...]
    tied: tuple[bool, ...]
    simplex_tolerance: float

    @property
    def outside_simplex(self) -> tuple[bool, ...]:
        return tuple(value > self.simplex_tolerance for value in self.simplex_residuals)


@dataclass(frozen=True)
class VectorRule:
    # Period, product, catalog price.
    coefficients: tuple[tuple[tuple[VectorCoefficients, ...], ...], ...]
    prices: tuple[tuple[float, ...], ...]
    scales: FeatureScales
    state_dependent: bool = False
    tie_tolerance: float = 1e-8
    simplex_tolerance: float = 1e-7

    def __post_init__(self):
        prices = tuple(tuple(row) for row in self.prices)
        coefficients = tuple(tuple(tuple(row) for row in stage) for stage in self.coefficients)
        object.__setattr__(self, "prices", prices)
        object.__setattr__(self, "coefficients", coefficients)
        nonnegative(self.tie_tolerance, "Tie tolerance")
        nonnegative(self.simplex_tolerance, "Simplex tolerance")
        if not coefficients or not prices or len(prices) != len(self.scales.delta):
            raise ValueError("Rules require a horizon and matching nonempty product catalogs")
        for row in prices:
            for price in row:
                nonnegative(price, "Catalog price")
            if not row or tuple(sorted(set(row))) != row:
                raise ValueError("Catalog prices must be sorted and distinct")
        width = 1 + len(prices) + len(self.scales.lead)
        gamma_size = len(self.scales.inventory) if self.state_dependent else 0
        for offset, stage in enumerate(coefficients):
            for row, catalog in zip(stage, prices, strict=True):
                if len(row) != len(catalog):
                    raise ValueError("Coefficient count must match the catalog")
                for c in row:
                    if len(c.beta) != width * offset or len(c.gamma) != gamma_size:
                        raise ValueError("Coefficient dimensions must match admissible features")

    @classmethod
    def from_dict(cls, data: dict) -> "VectorRule":
        return cls(**dict(data, scales=FeatureScales(**data["scales"]), coefficients=tuple(
            tuple(tuple(VectorCoefficients(**c) for c in row) for row in stage)
            for stage in data["coefficients"]
        )))

    def with_zero_inventory_coefficients(self) -> "VectorRule":
        zero = (0.0,) * len(self.scales.inventory)
        return replace(self, state_dependent=True, coefficients=tuple(
            tuple(tuple(replace(c, gamma=zero) for c in row) for row in stage)
            for stage in self.coefficients
        ))

    def select(self, period: int, history: History,
               available: tuple[float, ...] | None = None) -> PriceSelection:
        phi = self.scales.history_features(period, history)
        if period > len(self.coefficients):
            raise ValueError("Period is outside the trained horizon")
        state = ()
        if self.state_dependent:
            if available is None:
                raise ValueError("SD selection requires own pre-decision availability")
            for value in available:
                nonnegative(value, "Available inventory")
            state = tuple(b / scale for b, scale in zip(available, self.scales.inventory, strict=True))
        prices, weights, residuals, tied = [], [], [], []
        for catalog, row in zip(self.prices, self.coefficients[period - 1]):
            values = tuple(fsum((c.alpha, *(a * b for a, b in zip(c.beta, phi)),
                                 *(a * b for a, b in zip(c.gamma, state)))) for c in row)
            for value in values:
                finite(value, "Predicted weight")
            best = max(values)
            ties = [price for price, weight in zip(catalog, values)
                    if best - weight <= self.tie_tolerance]
            prices.append(min(ties))
            weights.append(values)
            tied.append(len(ties) > 1)
            residuals.append(max(abs(fsum(values) - 1), -min(values), max(values) - 1))
        return PriceSelection(tuple(prices), tuple(weights), tuple(residuals), tuple(tied),
                              self.simplex_tolerance)

    def select_state(self, state: PreState) -> PriceSelection:
        return self.select(state.period, state.history, state.available)
