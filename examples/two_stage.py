"""Train TS-COMMIT once and exercise it and MS-RH on shared external W-model paths."""

from argparse import ArgumentParser
from contextlib import redirect_stdout
from dataclasses import asdict
import json
from math import fsum
from pathlib import Path
import sys
from time import perf_counter

from ato_pricing.baseline import build_model, solve
from ato_pricing.ms_rh import MSRollingHorizon
from ato_pricing.simulation import ACTION_TOLERANCE, simulate
from ato_pricing.solution import FormulationKind
from ato_pricing.tree import ScenarioTree
from ato_pricing.two_stage import TSCommitPolicy, train_ts_commit
from ato_pricing.uncertainty import ShockStreams, sample_path
from ato_pricing.verify import verify, verify_trajectory
from minimal import DEFAULT_CONFIG, load_setup


def reference(instance, tree, kind, options, objective_role):
    start = perf_counter()
    with build_model(instance, tree, kind=kind) as formulation:
        result = solve(formulation, options)
    check = None
    if result.decisions is not None:
        check = verify(instance, tree, result.decisions, result.report.objective, kind=kind)
    return {
        "objective_role": objective_role,
        "solver": asdict(result.report),
        "verification": asdict(check) if check is not None else None,
        "wall_seconds": perf_counter() - start,
    }


def run_policy(instance, path, policy, tolerance):
    start = perf_counter()
    result = simulate(instance, path, policy, tolerance=tolerance)
    elapsed = perf_counter() - start
    check = verify_trajectory(instance, result)
    periods = result.periods
    return {
        "profit": result.profit,
        "revenue": fsum(row.revenue for row in periods),
        "purchase_cost": fsum(row.purchases for row in periods),
        "holding_cost": fsum(row.holding for row in periods),
        "demand": tuple(fsum(row.state.demand[j] for row in periods) for j in range(len(instance.products))),
        "sales": tuple(fsum(row.sales[j] for row in periods) for j in range(len(instance.products))),
        "lost_sales": tuple(fsum(row.lost_sales[j] for row in periods) for j in range(len(instance.products))),
        "final_inventory": periods[-1].ending_inventory,
        "final_pipeline": [asdict(r) for r in periods[-1].state.pending],
        "execution_seconds": elapsed,
        "fallbacks": sum(r.used_fallback for r in policy.planning_log),
        "simulation": asdict(result),
        "planning": [asdict(r) for r in policy.planning_log],
        "verification": asdict(check),
    }


def experiment(config, instance, process, seeds, options, path_count, tolerance):
    branching = tuple(config["branching"])
    start = perf_counter()
    tree = ScenarioTree.sampled(instance.horizon, branching, process, ShockStreams(seeds.training))
    tree_seconds = perf_counter() - start
    trained = train_ts_commit(instance, tree, training_seed=seeds.training, options=options)
    training = {
        FormulationKind.TS_COMMIT.value: {
            **asdict(trained), "objective_role": "causal_expected_profit_on_training_tree",
        },
    }
    report = {
        "config": config,
        "training_tree_seconds": tree_seconds,
        "in_sample": training,
        "training_ordering": None,
        "out_of_sample": [],
    }
    if trained.solver is None:
        return report, False
    training[FormulationKind.MS_TREE.value] = reference(
        instance, tree, FormulationKind.MS_TREE, options, "causal_expected_profit_on_training_tree",
    )
    training[FormulationKind.TS_CLAIRVOYANT.value] = reference(
        instance, tree, FormulationKind.TS_CLAIRVOYANT, options,
        "expected_profit_with_anticipative_assembly_on_training_tree",
    )
    if trained.plan is None:
        return report, False

    verified = all(row["verification"] and row["verification"]["passed"] for row in training.values())
    if verified and all(row["solver"]["optimal"] for row in training.values()):
        commit_value = trained.solver.objective
        ordering = {
            f"{kind.value} >= TS-COMMIT": training[kind.value]["solver"]["objective"] + 1e-7 >= commit_value
            for kind in (FormulationKind.MS_TREE, FormulationKind.TS_CLAIRVOYANT)
        }
        report["training_ordering"] = ordering
        verified = all(ordering.values())

    test_streams = ShockStreams(seeds.test)
    common_planning = dict(process=process, branching=branching, planning_seed=seeds.planning, options=options)
    for _ in range(path_count):
        path = sample_path(process, instance.horizon, test_streams)
        ms_rh = run_policy(instance, path, MSRollingHorizon(**common_planning), tolerance)
        ts_commit = run_policy(instance, path, TSCommitPolicy(trained.plan, **common_planning), tolerance)
        report["out_of_sample"].append({
            "shocks": [asdict(shock) for shock in path],
            "MS-RH": ms_rh,
            FormulationKind.TS_COMMIT.value: ts_commit,
        })
        verified &= ms_rh["verification"]["passed"] and ts_commit["verification"]["passed"]
    return report, verified


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--paths", type=int, default=3)
    parser.add_argument("--action-tolerance", type=float, default=ACTION_TOLERANCE)
    args = parser.parse_args()
    if args.paths < 1:
        parser.error("--paths must be positive")
    with redirect_stdout(sys.stderr):
        report, verified = experiment(*load_setup(args.config), args.paths, args.action_tolerance)
    print(json.dumps(report, indent=2, allow_nan=False))
    return 0 if verified else 1


if __name__ == "__main__":
    raise SystemExit(main())
