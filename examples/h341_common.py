"""Shared input and result contracts for the W4 factorial design."""

from dataclasses import asdict, replace
import gzip
import json
from pathlib import Path
from time import perf_counter

from ato_pricing.uncertainty import ShockStreams, indexed_seed, sample_path
from ato_pricing.tree import ScenarioTree
from minimal import load_setup

ROOT = Path(__file__).resolve().parents[1]
DESIGN = ROOT / "configs/h3_4_1.json"
RESULTS = ROOT / "results/h3_4_1"
TOLERANCE = 1e-7


def setup(path=DESIGN):
    design = json.loads(path.read_text())
    base, instance, process, seeds, options = load_setup(path.parent / design["base"])
    return design, base, instance, process, seeds, replace(options, time_limit=design["training"]["global_seconds"])


def training_tree(instance, process, seeds, branching):
    return ScenarioTree.sampled(instance.horizon, tuple(branching), process, ShockStreams(seeds.training))


def grid(low, high, size):
    if size < 2 or low >= high:
        raise ValueError("A catalog requires two distinct endpoints")
    return (low, *(low + (high - low) * (i / (size - 1)) for i in range(1, size - 1)), high)


def with_catalog(instance, size):
    return replace(instance, products=tuple(replace(p, prices=grid(p.prices[0], p.prices[-1], size))
                                            for p in instance.products))


def rebind_scalar(rule, instance):
    prices = tuple(p.prices for p in instance.products)
    if tuple((p[0], p[-1]) for p in prices) != tuple((p[0], p[-1]) for p in rule.prices):
        raise ValueError("Reusing scalar coefficients requires the same continuous interval")
    return replace(rule, prices=prices)


def panel(instance, process, seeds, paths):
    test_seed = indexed_seed(seeds.test, "causal-ldr", instance.horizon)
    streams = ShockStreams(test_seed)
    return [{"trajectory": i, "shocks": [asdict(x) for x in sample_path(process, instance.horizon, streams)],
             "planning_seed": indexed_seed(seeds.planning, "trajectory", instance.horizon, i)}
            for i in range(1, paths + 1)]


def write_json(path, payload):
    raw = json.dumps(payload, allow_nan=False, separators=(",", ":"), ensure_ascii=False).encode() + b"\n"
    if path.suffix == ".gz":
        raw = gzip.compress(raw, mtime=0)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(raw)
    temporary.replace(path)


def read_json(path):
    raw = path.read_bytes()
    return json.loads(gzip.decompress(raw) if path.suffix == ".gz" else raw)


def timed(call, *args, **kwargs):
    start = perf_counter()
    result = call(*args, **kwargs)
    return result, perf_counter() - start


def verified(fit):
    return fit is not None and fit.verification is not None and fit.verification.passed


def select(candidates, objective):
    """Use the H3.4.0 convention on independently verified fits."""
    pool = [(name, fit, objective(fit)) for name, fit in candidates if verified(fit)]
    if not pool:
        return None, None
    best = max(item[2] for item in pool)
    name, fit, _ = min((item for item in pool if item[2] >= best - TOLERANCE),
                       key=lambda item: (item[0] != "gamma-zero-reference", item[0]))
    return name, fit


def certificate(lower, upper, source, scope):
    if lower is not None and upper is not None and lower > upper + TOLERANCE:
        raise ValueError(f"{scope}: incumbent {lower} exceeds upper bound {upper}")
    gap = max(0.0, upper - lower) if lower is not None and upper is not None else None
    return {"lower": lower, "upper": upper, "source": source, "scope": scope, "absolute_gap": gap,
            "relative_gap": gap / max(1.0, abs(lower)) if gap is not None else None,
            "certified": gap is not None and gap <= TOLERANCE}


def loss_interval(free, constrained):
    """Bounds for free optimum minus constrained optimum, using set inclusion."""
    lo, hi = free["lower"], free["upper"]
    e_lo, e_hi = constrained["lower"], constrained["upper"]
    if hi is not None and e_hi is not None:
        e_hi = min(hi, e_hi)
    lower = max(0.0, lo - e_hi) if lo is not None and e_hi is not None else 0.0
    upper = max(0.0, hi - e_lo) if hi is not None and e_lo is not None else None
    if upper is not None and lower > upper:
        if lower - upper > TOLERANCE:
            raise ValueError("Incompatible certificates for the restriction loss")
        lower = upper
    if upper is not None and upper <= TOLERANCE:
        lower = upper = 0.0
    return {"lower": lower, "upper": upper,
            "exact": lower if upper is not None and upper - lower <= TOLERANCE else None}
