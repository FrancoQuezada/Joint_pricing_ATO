"""An alternating pre/post-event tree with canonical observable histories."""

from dataclasses import dataclass
from math import fsum, isclose
from typing import Callable, Iterable

from .data import Instance, Shock, positive_int
from .uncertainty import (
    PROBABILITY_TOLERANCE, History, Process, ShockStreams, probability_table,
)

OutcomeLaw = Callable[[History], Iterable[tuple[Shock, float]]]


@dataclass(frozen=True)
class PreNode:
    id: str
    period: int
    previous: str | None
    probability: float
    history: History


@dataclass(frozen=True)
class PostNode:
    id: str
    period: int
    parent: str
    conditional_probability: float
    probability: float
    history: History

    @property
    def shock(self) -> Shock:
        return self.history[-1]


@dataclass(frozen=True, init=False)
class ScenarioTree:
    horizon: int
    pre: tuple[PreNode, ...]
    post: tuple[PostNode, ...]

    def __init__(self, horizon: int, outcomes: OutcomeLaw, *, prefix: History = (),
                 observed_current: Shock | None = None):
        """Use full histories for the law and window-relative histories for nodes."""
        positive_int(horizon, "Horizon")
        prefix = tuple(prefix)
        pre, post = [], []
        previous = [(None, 1.0, ())]
        for period in range(1, horizon + 1):
            layer = []
            for previous_id, mass, history in previous:
                node = PreNode(f"n{len(pre)}", period, previous_id, mass, history)
                pre.append(node)
                if period == 1 and observed_current is not None:
                    conditional_law = ((observed_current, 1.0),)
                else:
                    conditional_law = outcomes(prefix + history)
                for shock, conditional in probability_table(conditional_law):
                    probability = mass * conditional
                    if probability <= 0:
                        raise ValueError("Positive path probability underflowed")
                    child = PostNode(
                        f"m{len(post)}", period, node.id, conditional,
                        probability, history + (shock,),
                    )
                    post.append(child)
                    layer.append((child.id, probability, child.history))
            if not isclose(fsum(mass for _, mass, _ in layer), 1.0,
                           abs_tol=PROBABILITY_TOLERANCE, rel_tol=0):
                raise ValueError(f"Unconditional probabilities must sum to one at stage {period}")
            previous = layer
        object.__setattr__(self, "horizon", horizon)
        object.__setattr__(self, "pre", tuple(pre))
        object.__setattr__(self, "post", tuple(post))

    @classmethod
    def from_paths(cls, horizon: int, paths: Iterable[tuple[History, float]]) -> "ScenarioTree":
        """Build from leaf masses, retaining the conditional mixture at shared prefixes."""
        layers = {}
        for history, probability in probability_table((tuple(path), q) for path, q in paths):
            if len(history) != horizon:
                raise ValueError("Each path must have exactly horizon observations")
            for t, shock in enumerate(history):
                layers.setdefault(history[:t], {}).setdefault(shock, []).append(probability)

        def outcomes(history):
            masses = {shock: fsum(parts) for shock, parts in layers[history].items()}
            total = fsum(masses.values())
            return ((shock, mass / total) for shock, mass in masses.items())

        return cls(horizon, outcomes)

    @classmethod
    def sampled(cls, horizon: int, branching: tuple[int, ...], process: Process,
                streams: ShockStreams, *, prefix: History = (),
                observed_current: Shock | None = None) -> "ScenarioTree":
        prefix = tuple(prefix)
        if len(branching) != horizon:
            raise ValueError("Branching must specify one factor for each period, including t=1")
        for factor in branching:
            positive_int(factor, "Branching factor")

        def outcomes(history):
            count = branching[len(history) - len(prefix)]
            return ((process.sample(history, streams), 1 / count) for _ in range(count))

        return cls(horizon, outcomes, prefix=prefix, observed_current=observed_current)

    def validate_for(self, instance: Instance) -> None:
        if self.horizon != instance.horizon:
            raise ValueError("Tree and instance horizons must match")
        for node in self.post:
            node.shock.validate_for(instance)
