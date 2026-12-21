"""Compare the SD-LDR-S blocks on the same W-model trees as H3.3.3."""

from argparse import ArgumentParser
from contextlib import redirect_stdout
from dataclasses import asdict, replace
import json
from pathlib import Path
import sys
from time import perf_counter

from ato_pricing.scalar_ldr import _fit, check_price_interval
from ato_pricing.scalar_rule import ScalarRule
from ato_pricing.sd_scalar_ldr import OPERATIONAL_BLOCKS, train_sd_scalar
from ato_pricing.tree import ScenarioTree
from ato_pricing.uncertainty import ShockStreams
from minimal import load_setup
from scalar_ldr import DEFAULT_CONFIG, experiment as scalar_experiment


def experiment(config, instance, process, seeds, options, *, reference, block_seconds,
               max_iterations, seed, perturbation):
    tree = ScenarioTree.sampled(instance.horizon, tuple(config["branching"]), process,
                               ShockStreams(seeds.training))
    if reference is None:
        reference, valid = scalar_experiment(config, instance, process, seeds, options, 12)
        if not valid:
            raise RuntimeError("The exogenous reference did not pass its validation")
    expected = json.loads(json.dumps(asdict(tree)))
    if reference["config"] != config or json.loads(json.dumps(reference["tree"])) != expected:
        raise ValueError("The exogenous reference must use the exact configuration and scenario tree")

    scalar_refs = {}
    seeds_available = []
    for name, result in reference["scalar"].items():
        if result is None or "training" not in result:
            continue
        training = result["training"]
        check = training["verification"]
        projected = result["projection"]
        scalar_refs[name] = {
            "class": result["class"],
            "report": training["solution"]["report"],
            "real_profit": result["real_profit"],
            "nominal_coefficients": result["nominal_coefficients"],
            "integer_variables": training["integer_variables"],
            "binary_variables": training["binary_variables"],
            "projected_profit": projected["fit"]["verification"]["physical"]["recomputed_objective"]
            if projected else None,
            "iterations": result["iterations"],
        }
        if check is not None and check["passed"]:
            seeds_available.append((name, result))
    if not seeds_available:
        raise RuntimeError("No verified E-LDR-S seed is available")
    seed_name, seed_result = max(seeds_available, key=lambda row: row[1]["real_profit"])
    rule = ScalarRule.from_dict(seed_result["training"]["rule"])
    fixed = {node.id: rule.evaluate(node.period, node.history) for node in tree.pre}
    block_options = replace(options, time_limit=block_seconds)
    initial = _fit(instance, tree, block_options, "operation", rule=rule, fixed_prices=fixed)
    start = perf_counter()
    training = train_sd_scalar(instance, tree, initial, block_options, seed=seed,
                               perturbation=perturbation, max_iterations=max_iterations)
    training_seconds = perf_counter() - start
    summary = {}
    valid = initial.verification is not None and initial.verification.passed
    for method in OPERATIONAL_BLOCKS:
        candidates = [r for r in training.runs if r.method == method and r.best is not None
                      and r.stop_reason != "inapplicable_clipped_demand"]
        if not candidates:
            summary[method] = {"status": "inapplicable_or_no_feasible_initialization"}
            continue
        winner = max(candidates, key=lambda run: run.best.real_profit)
        best = winner.best
        summary[method] = {
            "initialization": winner.initialization,
            "real_profit": best.real_profit,
            "report_of_best_block": asdict(best.solution.report),
            "nominal_coefficients": sum(1 + len(c.beta) + len(c.gamma)
                                        for row in best.rule.coefficients for c in row),
            "binary_variables": best.binary_variables,
            "integer_variables": best.integer_variables,
            "iterations": len(winner.iterations),
            "stop_reason": winner.stop_reason,
            "wall_seconds": winner.wall_seconds,
            "solver_seconds": sum(
                b.fit.solution.report.solver_seconds for step in winner.iterations
                for b in (*step.operational, step.pricing)
            ),
            "continuation": "pending_H3.3.5",
        }
        valid &= best.verification.passed
    return {
        "config": config,
        "tree": expected,
        "interval": asdict(check_price_interval(instance, tree)),
        "vector_references": reference["vector_references"],
        "exogenous_references": scalar_refs,
        "exogenous_bounds": reference.get("bounds"),
        "exogenous_seed_source": seed_name,
        "exogenous_seed_with_reoptimized_operations": asdict(initial),
        "sd_training_seconds": training_seconds,
        "sd_training": asdict(training),
        "sd_summary": summary,
    }, valid


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--reference", type=Path, help="Reuse a matching scalar_ldr.py JSON export")
    parser.add_argument("--block-seconds", type=float, default=2.0)
    parser.add_argument("--max-iterations", type=int, default=3)
    parser.add_argument("--seed", type=int, default=317)
    parser.add_argument("--perturbation", type=float, default=.05)
    args = parser.parse_args()
    reference = json.loads(args.reference.read_text()) if args.reference else None
    with redirect_stdout(sys.stderr):
        report, valid = experiment(*load_setup(args.config), reference=reference,
                                   block_seconds=args.block_seconds,
                                   max_iterations=args.max_iterations, seed=args.seed,
                                   perturbation=args.perturbation)
    print(json.dumps(report, indent=2, allow_nan=False))
    return 0 if valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
