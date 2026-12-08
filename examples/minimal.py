"""Solve a small sampled tree and export all inputs, decisions and verification as JSON."""

from argparse import ArgumentParser
from dataclasses import asdict
import json
from pathlib import Path

from ato_pricing.baseline import SolveOptions, build_model, solve
from ato_pricing.data import Instance, Product, Receipt
from ato_pricing.solution import Decisions
from ato_pricing.tree import ScenarioTree
from ato_pricing.uncertainty import IIDProcess, Seeds, ShockStreams
from ato_pricing.verify import verify

DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "configs/minimal.json"


def load_setup(path):
    config = json.loads(path.read_text(encoding="utf-8"))
    data = dict(config["instance"])
    data["products"] = tuple(Product(**row) for row in data["products"])
    data["initial_pipeline"] = tuple(Receipt(**row) for row in data.get("initial_pipeline", ()))
    instance = Instance(**data)
    process = IIDProcess(**config["process"])
    seeds = Seeds(**config["seeds"])
    options = SolveOptions(**config["solver"])
    return config, instance, process, seeds, options


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    config, instance, process, seeds, options = load_setup(args.config)
    tree = ScenarioTree.sampled(instance.horizon, tuple(config["branching"]), process,
                               ShockStreams(seeds.training))
    with build_model(instance, tree) as formulation:
        result = solve(formulation, options)
    report = {
        "config": config,
        "tree": asdict(tree),
        "solution": asdict(result),
        "verification": None,
    }
    if result.decisions is not None:
        exported = Decisions.from_dict(report["solution"]["decisions"])
        report["verification"] = asdict(verify(instance, tree, exported, result.report.objective))
    print(json.dumps(report, indent=2, allow_nan=False))
    return 0 if report["verification"] and report["verification"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
