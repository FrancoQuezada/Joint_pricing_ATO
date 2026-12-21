"""Compare vector and scalar training on the same sampled W-model tree."""

from argparse import ArgumentParser
from contextlib import redirect_stdout
from dataclasses import asdict
import json
from pathlib import Path
import sys

from ato_pricing.scalar_ldr import check_price_interval, project_scalar, train_ao, train_qp
from ato_pricing.scalar_rule import ScalarRule
from ato_pricing.tree import ScenarioTree
from ato_pricing.uncertainty import ShockStreams
from minimal import load_setup
from vector_ldr import experiment as vector_experiment

DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "configs/vector_ldr_w.json"


def vector_summary(report):
    results = {}
    sd = report["SD-LDR-V"]
    rows = (
        ("MS-TREE", "MILP", report["MS-TREE"]),
        ("free_relaxation", "LP", report["free_relaxation"]),
        ("E-LDR-V", "LP", report["E-LDR-V"]),
        ("SD-LDR-V", "alternating LP", sd["best"]),
    )
    for name, kind, value in rows:
        counts = value.get("rule")
        metadata = value["solution"]["report"]
        results[name] = {
            "class": kind,
            "report": metadata,
            "integer_variables": value.get("integer_variables", 0),
            "binary_variables": value.get("binary_variables", sum(
                len(row) for action in value["solution"]["decisions"]["pre"].values()
                for row in action["price_weights"]
            )),
            "nominal_coefficients": (sum(1 + len(c["beta"]) + len(c["gamma"])
                                         for stage in counts["coefficients"] for row in stage for c in row)
                                     if counts else 0),
            "iterations": sd["steps"][-1]["iteration"] if name == "SD-LDR-V" else None,
            "projected_profit": (report["E_projected_tree"]["fit"]["solution"]["report"]["objective"]
                                 if name == "E-LDR-V" else None),
            "total_solver_seconds": (sd["initial"]["solution"]["report"]["solver_seconds"] +
                                     sum(s["result"]["solution"]["report"]["solver_seconds"] for s in sd["steps"])
                                     if name == "SD-LDR-V" else metadata["solver_seconds"]),
        }
    return results


def with_projection(instance, tree, fit, options, model_class, iterations=None):
    if fit is None:
        return None
    data = {"training": asdict(fit), "class": model_class, "iterations": iterations,
            "real_profit": fit.real_profit, "projection": None}
    if fit.rule is not None:
        data["nominal_coefficients"] = sum(1 + len(c.beta) for row in fit.rule.coefficients for c in row)
    if fit.verification is not None and fit.verification.passed:
        restored = ScalarRule.from_dict(json.loads(json.dumps(asdict(fit.rule))))
        projected, selections = project_scalar(instance, tree, restored, options)
        data["projection"] = {
            "fit": asdict(projected),
            "selections": {key: asdict(value) for key, value in selections.items()},
            "projected_minus_continuous_profit": (
                projected.real_profit - fit.real_profit if projected.real_profit is not None else None
            ),
        }
    return data


def experiment(config, instance, process, seeds, options, max_iterations):
    tree = ScenarioTree.sampled(instance.horizon, tuple(config["branching"]), process,
                               ShockStreams(seeds.training))
    vectors, vector_valid = vector_experiment(config, instance, process, seeds, options, 5)
    assert vectors["tree"] == asdict(tree), "The vector and scalar scenario trees must coincide"
    interval = check_price_interval(instance, tree)
    ao = train_ao(instance, tree, options, max_iterations=max_iterations)
    eligible = [r for r in ao if r.best is not None]
    chosen = max(eligible, key=lambda r: r.best.real_profit) if eligible else None
    report = {
        "config": config,
        "tree": asdict(tree),
        "vector_references": vector_summary(vectors),
        "interval": asdict(interval),
        "scalar": {"E-LDR-S-AO": with_projection(
            instance, tree, chosen.best if chosen is not None else None, options, "alternating LP",
            chosen.steps[-1].iteration if chosen and chosen.steps else 0,
        )},
        "AO_initializations": [asdict(r) for r in ao],
        "AO_chosen_start": chosen.initialization if chosen else None,
        "AO_settings": {"max_iterations": max_iterations, "improvement_tolerance": 1e-7},
    }
    valid = (vector_valid and len(eligible) == 3 and
             all(r.stop_reason in ("stagnation", "iteration_limit") for r in ao))
    if interval.compatible:
        scalar = {method: train_qp(instance, tree, method, options) for method in ("QP", "LB", "UB")}
        for method, fit in scalar.items():
            report["scalar"][f"E-LDR-S-{method}"] = with_projection(
                instance, tree, fit, options, "nonconvex QP" if method == "QP" else "convex QP",
            )
            valid &= fit.verification is not None and fit.verification.passed
        lb, ub, qp = (scalar[method] for method in ("LB", "UB", "QP"))
        lower_candidates = [fit.real_profit for fit in (lb, ub, qp) if fit.verification and fit.verification.passed]
        lower_candidates.extend(r.best.real_profit for r in eligible)
        best_lower = max(lower_candidates, default=None)
        surrogate_upper = ub.solution.report.best_bound
        solver_upper = qp.solution.report.best_bound
        bounds = [x for x in (surrogate_upper, solver_upper) if x is not None]
        upper = min(bounds, default=None)
        check_global = None
        if qp.solution.report.optimal and lb.solution.report.optimal and ub.solution.report.optimal:
            optimum = qp.real_profit
            tolerance = max(1e-7, 1e-9 * abs(optimum))
            check_global = (lb.solution.report.objective - tolerance <= optimum
                            <= ub.solution.report.objective + tolerance)
            valid &= check_global
        report["bounds"] = {
            "LB_approximation_objective": lb.solution.report.objective,
            "UB_approximation_objective": ub.solution.report.objective,
            "LB_real_profit": lb.real_profit, "UB_real_profit": ub.real_profit,
            "best_feasible_profit": best_lower, "best_upper_bound": upper,
            "convex_upper_bound": surrogate_upper, "global_qp_upper_bound": solver_upper,
            "convex_gap_from_best_feasible": (
                surrogate_upper - best_lower if surrogate_upper is not None and best_lower is not None else None),
            "absolute_gap": max(0.0, upper - best_lower) if upper is not None and best_lower is not None else None,
            "global_optimum_between_surrogates": check_global,
        }
    else:
        for method in ("QP", "LB", "UB"):
            report["scalar"][f"E-LDR-S-{method}"] = {
                "status": "inapplicable_negative_raw_demand", "interval": asdict(interval)
            }
    for model in report["scalar"].values():
        if model and model.get("projection"):
            check = model["projection"]["fit"]["verification"]
            valid &= check is not None and check["passed"]
    return report, valid


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--max-iterations", type=int, default=12)
    args = parser.parse_args()
    with redirect_stdout(sys.stderr):
        report, valid = experiment(*load_setup(args.config), args.max_iterations)
    print(json.dumps(report, indent=2, allow_nan=False))
    return 0 if valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
