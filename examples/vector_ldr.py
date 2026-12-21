"""Small W-model pilot for training and projected replay of vector price rules."""

from argparse import ArgumentParser
from contextlib import redirect_stdout
from dataclasses import asdict
import json
from pathlib import Path
import sys

from ato_pricing.baseline import build_model, solve
from ato_pricing.tree import ScenarioTree
from ato_pricing.uncertainty import ShockStreams, sample_path
from ato_pricing.vector_ldr import free_relaxation, project_e, train_e, train_sd
from ato_pricing.vector_rule import VectorRule
from ato_pricing.verify import verify
from minimal import load_setup

DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "configs/vector_ldr_w.json"


def experiment(config, instance, process, seeds, options, max_iterations):
    tree = ScenarioTree.sampled(instance.horizon, tuple(config["branching"]), process,
                               ShockStreams(seeds.training))
    with build_model(instance, tree) as model:
        reference = solve(model, options)
    reference_check = (verify(instance, tree, reference.decisions, reference.report.objective)
                       if reference.decisions is not None else None)
    free = free_relaxation(instance, tree, options)
    exogenous = train_e(instance, tree, options)
    report = {
        "config": config,
        "tree": asdict(tree),
        "MS-TREE": {"solution": asdict(reference), "verification": (
            asdict(reference_check) if reference_check is not None else None)},
        "free_relaxation": asdict(free),
        "E-LDR-V": asdict(exogenous),
        "SD_causal_execution": "pending_H3.3.5",
    }
    if exogenous.rule is None or not exogenous.verification.passed:
        return report, False
    restored = VectorRule.from_dict(json.loads(json.dumps(asdict(exogenous.rule), allow_nan=False)))
    projected, selections = project_e(instance, tree, restored, options)
    sd = train_sd(instance, tree, exogenous, options, max_iterations=max_iterations)
    test_streams = ShockStreams(seeds.test)
    diagnostics = []
    outside_counts = []
    residuals = []
    for _ in range(3):
        path = sample_path(process, instance.horizon, test_streams)
        periods = []
        for t in range(1, instance.horizon + 1):
            selection = restored.select(t, path[:t - 1])
            outside_counts.extend(selection.outside_simplex)
            residuals.extend(selection.simplex_residuals)
            periods.append(dict(asdict(selection), outside_simplex=selection.outside_simplex))
        diagnostics.append({"shocks": [asdict(event) for event in path], "periods": periods})
    report.update({
        "E_projected_tree": {"fit": asdict(projected),
                             "selections": {key: asdict(value) for key, value in selections.items()}},
        "SD-LDR-V": asdict(sd),
        "E_out_of_tree_selector_only": diagnostics,
        "E_out_of_tree_simplex_summary": {
            "product_decisions": len(outside_counts),
            "violations": sum(outside_counts),
            "max_residual": max(residuals),
        },
    })
    fits = (free, exogenous, projected, *(step.result for step in sd.steps))
    valid = (reference_check is not None and reference_check.passed and reference.report.optimal
             and restored == exogenous.rule
             and all(fit.verification is not None and fit.verification.passed
                     and fit.solution.report.optimal for fit in fits)
             and all(step.accepted for step in sd.steps))
    if valid:
        upper = free.solution.report.objective + 1e-7
        valid = all(fit.solution.report.objective <= upper for fit in (exogenous, sd.best))
    return report, valid


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--max-iterations", type=int, default=5)
    args = parser.parse_args()
    with redirect_stdout(sys.stderr):
        report, valid = experiment(*load_setup(args.config), args.max_iterations)
    print(json.dumps(report, indent=2, allow_nan=False))
    return 0 if valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
