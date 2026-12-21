"""Conditional sampling given observable histories, with local random streams."""

from dataclasses import dataclass
from hashlib import sha256
from math import fsum, isclose
from random import Random
from typing import Iterable, Protocol

from .data import Shock, finite, nonnegative, positive_int

History = tuple[Shock, ...]
PROBABILITY_TOLERANCE = 1e-12


def indexed_seed(seed: int, *indices: int | str) -> int:
    """Derive a stable seed from a role seed and an explicit tuple of indices."""
    digest = sha256(repr(("ato-pricing-indexed-v0", seed, indices)).encode()).digest()
    return int.from_bytes(digest, "big")


@dataclass(frozen=True)
class Seeds:
    instance: int
    training: int
    validation: int
    test: int
    planning: int

    def __post_init__(self):
        seeds = (self.instance, self.training, self.validation, self.test, self.planning)
        if any(type(seed) is not int for seed in seeds) or len(set(seeds)) != len(seeds):
            raise ValueError("Seed roles require distinct integer seeds")


def _stream(seed: int, name: str) -> Random:
    digest = sha256(f"ato-pricing-v0:{seed}:{name}".encode()).digest()
    return Random(int.from_bytes(digest, "big"))


class ShockStreams:
    def __init__(self, seed: int):
        if type(seed) is not int:
            raise ValueError("The sampling seed must be an integer")
        self.epsilon = _stream(seed, "epsilon")
        self.delta = _stream(seed, "delta")
        self.lead_times = _stream(seed, "lead_times")
        self.joint = _stream(seed, "joint")


def probability_table(rows: Iterable[tuple]) -> tuple:
    """Aggregate equal outcomes and exclude zero mass after checking the input law."""
    masses = {}
    for value, probability in rows:
        nonnegative(probability, "Probability")
        if probability > 1:
            raise ValueError("Individual probabilities cannot exceed one")
        if probability:
            masses.setdefault(value, []).append(probability)
    table = tuple((value, fsum(parts)) for value, parts in masses.items())
    if not isclose(fsum(q for _, q in table), 1.0, abs_tol=PROBABILITY_TOLERANCE, rel_tol=0):
        raise ValueError("Probabilities must sum to one")
    return table


class Process(Protocol):
    def sample(self, history: History, streams: ShockStreams) -> Shock: ...


@dataclass(frozen=True)
class FiniteProcess:
    """Independent stages with explicit joint outcomes (epsilon, delta and L)."""

    stages: tuple[tuple[tuple[Shock, float], ...], ...]

    def __post_init__(self):
        if not self.stages:
            raise ValueError("A finite process needs at least one stage")
        object.__setattr__(self, "stages", tuple(probability_table(stage) for stage in self.stages))

    def outcomes(self, history: History) -> tuple[tuple[Shock, float], ...]:
        if len(history) >= len(self.stages):
            raise ValueError("History extends beyond the finite process")
        return self.stages[len(history)]

    def sample(self, history: History, streams: ShockStreams) -> Shock:
        shocks, weights = zip(*self.outcomes(history))
        return streams.joint.choices(shocks, weights=weights, k=1)[0]


@dataclass(frozen=True)
class IIDProcess:
    """Common uniform epsilon, independent unrectified normals and discrete lead times."""

    epsilon_bounds: tuple[float, float]
    delta_parameters: tuple[tuple[float, float], ...]
    lead_distributions: tuple[tuple[tuple[int, float], ...], ...]

    def __post_init__(self):
        low, high = self.epsilon_bounds
        finite(low, "Lower epsilon")
        finite(high, "Upper epsilon")
        if not 0 < low <= high:
            raise ValueError("Epsilon bounds must be positive and ordered")
        delta = tuple(tuple(parameters) for parameters in self.delta_parameters)
        leads = tuple(tuple(law) for law in self.lead_distributions)
        if not delta or not leads:
            raise ValueError("At least one product and component distribution is required")
        for mean, deviation in delta:
            finite(mean, "Delta mean")
            nonnegative(deviation, "Delta standard deviation")
        for law in leads:
            for lead, _ in law:
                positive_int(lead, "Lead time")
        object.__setattr__(self, "epsilon_bounds", (low, high))
        object.__setattr__(self, "delta_parameters", delta)
        object.__setattr__(self, "lead_distributions", tuple(probability_table(law) for law in leads))

    def sample(self, history: History, streams: ShockStreams) -> Shock:
        leads = []
        for distribution in self.lead_distributions:
            values, weights = zip(*distribution)
            leads.append(streams.lead_times.choices(values, weights=weights, k=1)[0])
        return Shock(
            streams.epsilon.uniform(*self.epsilon_bounds),
            tuple(streams.delta.gauss(mean, deviation) for mean, deviation in self.delta_parameters),
            tuple(leads),
        )


def sample_path(process: Process, horizon: int, streams: ShockStreams) -> History:
    positive_int(horizon, "Horizon")
    history = ()
    for _ in range(horizon):
        history += (process.sample(history, streams),)
    return history
