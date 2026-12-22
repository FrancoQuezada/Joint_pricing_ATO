"""Check the tree-based REL-EVAL method against a verified discrete optimum."""

from argparse import ArgumentParser
from dataclasses import asdict
import json
from pathlib import Path

from ato_pricing.baseline import build_model, solve
from ato_pricing.rel_eval import CHECK_TOLERANCE, evaluate_rel_eval
from ato_pricing.tree import ScenarioTree
from ato_pricing.uncertainty import ShockStreams
from ato_pricing.verify import verify
from minimal import DEFAULT_CONFIG, load_setup


def experiment(config, instance, process, seeds, options):
    tree = ScenarioTree.sampled(instance.horizon, tuple(config["branching"]), process,
                               ShockStreams(seeds.training))
    evaluated = evaluate_rel_eval(instance, tree, options)
    with build_model(instance, tree) as model:
        reference = solve(model, options)
    checked = (None if reference.decisions is None else
               verify(instance, tree, reference.decisions, reference.report.objective))
    verified = bool(evaluated.operations and evaluated.operations.attempt.checked and
                    evaluated.relaxation and evaluated.relaxation.attempt.checked and checked and checked.passed)
    certified = bool(verified and reference.report.optimal and evaluated.upper_bound is not None
                     and evaluated.operations.attempt.report.optimal)
    holds = None
    if certified:
        middle = checked.recomputed_objective
        holds = (evaluated.discrete_profit <= middle + CHECK_TOLERANCE and
                 middle <= evaluated.upper_bound + CHECK_TOLERANCE)
    return {"config": config, "tree": asdict(tree), "REL-EVAL": asdict(evaluated),
            "MS-TREE": {"solution": asdict(reference), "verification": asdict(checked) if checked else None},
            "order_of_objectives": {"certified": certified, "holds": holds, "tolerance": CHECK_TOLERANCE}}, verified


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    payload, passed = experiment(*load_setup(args.config))
    print(json.dumps(payload, allow_nan=False, indent=2))
    return 0 if passed and payload["order_of_objectives"]["holds"] is not False else 1


if __name__ == "__main__":
    raise SystemExit(main())
