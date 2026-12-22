"""Diagnostic out-of-sample evaluation of frozen LDRs with common test paths."""

from argparse import ArgumentParser
from contextlib import redirect_stdout
from dataclasses import asdict, replace
from hashlib import sha256
import json
from math import fsum
from pathlib import Path
import sys

from ato_pricing.data import Shock
from ato_pricing.ldr_rh import LDRRollingHorizon, verify_ldr_trajectory
from ato_pricing.ms_rh import MSRollingHorizon
from ato_pricing.scalar_rule import ScalarRule
from ato_pricing.scalar_verify import verify_scalar
from ato_pricing.simulation import simulate
from ato_pricing.solution import Decisions
from ato_pricing.tree import ScenarioTree
from ato_pricing.two_stage import TSCommitPolicy, train_ts_commit
from ato_pricing.uncertainty import ShockStreams, indexed_seed, sample_path
from ato_pricing.vector_rule import VectorRule
from ato_pricing.vector_verify import verify_vector
from ato_pricing.verify import verify_trajectory
from minimal import load_setup
from scalar_ldr import DEFAULT_CONFIG, experiment as scalar_experiment
from sd_scalar_ldr import experiment as sd_experiment
from vector_ldr import experiment as vector_experiment


def choose_rule(instance, tree, candidates, rule_type, *, historical=False):
    """Select verified training fits, retaining the zero-gamma reference on a tie."""
    eligible = []
    for source, fit in candidates:
        if not fit or fit.get("rule") is None or not (fit.get("verification") or {}).get("passed"):
            continue
        rule = rule_type.from_dict(fit["rule"])
        decisions = Decisions.from_dict(fit["solution"]["decisions"])
        objective = fit["verification"]["physical"]["recomputed_objective"]
        if rule_type is VectorRule:
            check = verify_vector(instance, tree, decisions, objective, fit["availability"], rule,
                                  require_identities=not historical)
            active = any(any(c.gamma) for stage in rule.coefficients for row in stage for c in row)
        else:
            check = verify_scalar(instance, tree, decisions, fit["prices"], objective, rule=rule)
            active = any(any(c.gamma) for stage in rule.coefficients for c in stage)
        if check.passed:
            eligible.append((source, fit, rule, objective, active))
    if not eligible:
        raise RuntimeError("Training produced no independently verified rule")
    best = max(item[3] for item in eligible)
    tied = [item for item in eligible if item[3] >= best - 1e-7]
    if historical:
        chosen = next((item for item in tied if item[4]), max(eligible, key=lambda item: item[3]))
    else:
        chosen = min(tied, key=lambda item: (item[0] != "gamma-zero-reference" or item[4], item[0]))
    source, fit, rule, objective, active = chosen
    return rule, {"source": source, "objective": objective, "active_inventory_slope": active,
                  "selected_fit_seconds": fit["wall_seconds"],
                  "selected_solver_report": fit["solution"]["report"], "rule": asdict(rule)}


def training_rules(instance, tree, vector, scalar, sd, *, historical=False):
    av = vector["SD-LDR-V"]
    vector_candidates = [(f"block-{s['block']}-{s['iteration']}", s["result"])
                         for s in av["steps"] if s["accepted"]]
    vector_candidates.append(("best-verified", av["best"]))
    sv = sd["sd_training"]
    sd_scalar_candidates = [(f"{r['method']}/{r['initialization']}", r["best"]) for r in sv["runs"]]
    sd_scalar_candidates.extend((f"recovery/{r['name']}", r["fit"]) for r in sv["initializations"])
    exog_scalar = [(name, row["training"]) for name, row in scalar["scalar"].items()
                   if row and "training" in row]
    exog_scalar.append(("E-reoptimized-for-SD", sd["exogenous_seed_with_reoptimized_operations"]))
    if not historical:
        vector_candidates.insert(0, ("gamma-zero-reference", av["initial"]))
        reference = sd["exogenous_seed_with_reoptimized_operations"]
        rule = ScalarRule.from_dict(reference["rule"]).with_zero_inventory_coefficients()
        sd_scalar_candidates.insert(0, ("gamma-zero-reference", dict(reference, rule=asdict(rule))))
    candidates = {
        "E-LDR-V": ([("E-LDR-V", vector["E-LDR-V"])], VectorRule, vector["E-LDR-V"]["wall_seconds"]),
        "SD-LDR-V": (vector_candidates, VectorRule, av["initial"]["wall_seconds"]
                     + fsum(s["result"]["wall_seconds"] for s in av["steps"])),
        "E-LDR-S": (exog_scalar, ScalarRule, fsum(r["wall_seconds"] for r in scalar["AO_initializations"])
                    + fsum(f["wall_seconds"] for name, f in exog_scalar if name != "E-LDR-S-AO")),
        "SD-LDR-S": (sd_scalar_candidates, ScalarRule, sd["sd_training_seconds"]
                     + sd["exogenous_seed_with_reoptimized_operations"]["wall_seconds"]),
    }
    rules, metadata = {}, {}
    for name, (choices, kind, seconds) in candidates.items():
        rules[name], metadata[name] = choose_rule(instance, tree, choices, kind, historical=historical)
        metadata[name]["training_seconds"] = seconds
        metadata[name]["objective_kind"] = "vector_relaxed" if kind is VectorRule else "scalar_continuous"
    return rules, metadata


def metrics(result, records, *, direct_pricing_seconds=0.0):
    rows = result.periods
    products = len(rows[0].sales)
    components = len(rows[0].ending_inventory)
    demand = tuple(fsum(row.state.demand[j] for row in rows) for j in range(products))
    sales = tuple(fsum(row.sales[j] for row in rows) for j in range(products))
    ldr_records = [r for r in records if hasattr(r, "iterations")]
    attempts = [a for r in records for a in getattr(r, "attempts", ())]
    single_solve_records = [r for r in records if not hasattr(r, "attempts")]
    problems = sum(a.report is not None for a in attempts) + sum(
        r.solver is not None for r in single_solve_records)
    tested = [r for r in ldr_records if r.controller == "RH-ITER" or r.iterations]
    errors = sum(a.error not in (None, "inapplicable_clipped_continuation") for a in attempts) + sum(
        r.solver is None and r.error is not None for r in single_solve_records)
    return {
        "profit": result.profit,
        "revenue": fsum(row.revenue for row in rows),
        "purchases": fsum(row.purchases for row in rows),
        "holding": fsum(row.holding for row in rows),
        "demand": demand,
        "sales": sales,
        "lost_sales": tuple(fsum(row.lost_sales[j] for row in rows) for j in range(products)),
        "fill_rate": fsum(sales) / fsum(demand) if fsum(demand) else None,
        "mean_price_by_product": tuple(fsum(row.state.action.prices[j] for row in rows) / len(rows)
                                       for j in range(products)),
        "prices_by_period": [r.state.action.prices for r in rows],
        "mean_ending_inventory": tuple(fsum(row.ending_inventory[i] for row in rows) / len(rows)
                                       for i in range(components)),
        "final_inventory": rows[-1].ending_inventory,
        "final_pipeline": [asdict(r) for r in rows[-1].state.pending],
        "online_seconds": direct_pricing_seconds + fsum(r.wall_seconds for r in records),
        "direct_pricing_seconds": direct_pricing_seconds,
        "problems": problems,
        "solver_errors": errors,
        "iterations": sum(r.iterations for r in ldr_records),
        "consistent_decisions": sum(r.consistent is True for r in tested),
        "consistency_checks": len(tested),
        "cycles": sum(r.cycle for r in ldr_records),
        "fallbacks": sum(r.used_fallback for r in records),
        "relaxed_decisions": sum(r.continuation == "relaxed_future" for r in ldr_records),
        "planning_decisions": len(records),
    }


def aggregate(results):
    data = [run["metrics"] for run in results]
    mean_keys = ("profit", "revenue", "purchases", "holding", "online_seconds")
    count_keys = ("problems", "solver_errors", "iterations", "consistent_decisions", "consistency_checks",
                  "cycles", "fallbacks", "relaxed_decisions", "planning_decisions")
    totals = {key: sum(row[key] for row in data) for key in count_keys}
    demand = fsum(x for row in data for x in row["demand"])
    totals.update({f"mean_{key}": fsum(row[key] for row in data) / len(data) for key in mean_keys})
    totals.update(
        fill_rate=fsum(x for row in data for x in row["sales"]) / demand if demand else None,
        consistency_rate=(totals["consistent_decisions"] / totals["consistency_checks"]
                          if totals["consistency_checks"] else None),
        cycle_rate=(totals["cycles"] / totals["planning_decisions"] if totals["planning_decisions"] else None),
        fallback_rate=(totals["fallbacks"] / totals["planning_decisions"] if totals["planning_decisions"] else None),
    )
    return totals


def evaluate_panel(instance, process, branching, options, rules, plan, panel, *,
                   names, max_iterations, planning_seconds, online_seconds, factories=None):
    results = {name: [] for name in names}
    online_options = replace(options, time_limit=online_seconds)
    for row in panel:
        path = tuple(Shock(**event) for event in row["shocks"])
        shared = dict(planning_seed=row["planning_seed"], process=process, branching=branching,
                      options=online_options)
        for name in names:
            rule = rules.get(name.split("/")[0])
            if factories and name in factories:
                policy = factories[name](**shared)
            elif name == "MS-RH":
                policy = MSRollingHorizon(indexed_planning=True, **shared)
            elif name == "TS-COMMIT":
                policy = TSCommitPolicy(plan, indexed_planning=True, **shared)
            else:
                continuation = "RH-REL" if name.endswith("/RH-REL") else "RH-ITER"
                policy = LDRRollingHorizon(rule, continuation=continuation, max_iterations=max_iterations,
                                           planning_seconds=planning_seconds, **shared)
            run = simulate(instance, path, policy)
            checked = verify_trajectory(instance, run) if rule is None else verify_ldr_trajectory(instance, run, rule)
            planning = getattr(policy, "planning_log", ())
            results[name].append({"trajectory": row["trajectory"], "metrics": metrics(
                                      run, planning, direct_pricing_seconds=getattr(policy, "direct_pricing_seconds", 0.0)),
                                  "simulation": asdict(run), "planning": [asdict(r) for r in planning],
                                  "verification": asdict(checked)})
    return results


def experiment(config, instance, process, seeds, options, *, archives, paths,
               max_iterations, planning_seconds, online_seconds, include_rel, historical=False):
    branching = tuple(config["branching"])
    tree = ScenarioTree.sampled(instance.horizon, branching, process, ShockStreams(seeds.training))
    expected_tree = json.loads(json.dumps(asdict(tree)))
    vector, scalar, sd = archives
    if vector is None:
        vector, valid = vector_experiment(config, instance, process, seeds, options, 5)
        if not valid:
            raise RuntimeError("Vector training validation failed")
    if scalar is None:
        scalar, valid = scalar_experiment(config, instance, process, seeds, options, 12)
        if not valid:
            raise RuntimeError("Scalar training validation failed")
    if sd is None:
        sd, valid = sd_experiment(config, instance, process, seeds, options, reference=scalar,
                                  block_seconds=2.0, max_iterations=3, seed=317, perturbation=.05)
        if not valid:
            raise RuntimeError("SD scalar training validation failed")
    for archive in (vector, scalar, sd):
        if archive["config"] != config or json.loads(json.dumps(archive["tree"])) != expected_tree:
            raise ValueError("Training archives must use the exact configuration and scenario tree")
    rules, training = training_rules(instance, tree, vector, scalar, sd, historical=historical)
    committed = train_ts_commit(instance, tree, training_seed=seeds.training, options=options)
    if committed.plan is None:
        raise RuntimeError(f"TS-COMMIT failed training: {committed.outcome}")
    training["TS-COMMIT"] = {"objective": committed.solver.objective,
                             "objective_kind": "causal_catalog_tree", "training_seconds": committed.wall_seconds,
                             "selected_solver_report": asdict(committed.solver),
                             "plan": asdict(committed.plan)}
    training["MS-RH"] = {"training_seconds": 0.0}

    names = ("MS-RH", "TS-COMMIT", *rules)
    diagnostics = ("SD-LDR-V/RH-REL", "SD-LDR-S/RH-REL") if include_rel else ()
    panel = []
    test_seed = indexed_seed(seeds.test, "causal-ldr", instance.horizon)
    streams = ShockStreams(test_seed)
    for index in range(paths):
        path = sample_path(process, instance.horizon, streams)
        plan_seed = indexed_seed(seeds.planning, "trajectory", instance.horizon, index + 1)
        panel.append({"trajectory": index + 1, "shocks": [asdict(s) for s in path],
                      "planning_seed": plan_seed})
    results = evaluate_panel(instance, process, branching, options, rules, committed.plan, panel,
                             names=(*names, *diagnostics), max_iterations=max_iterations,
                             planning_seconds=planning_seconds, online_seconds=online_seconds)

    paired = {}
    for left, right in (("SD-LDR-V", "E-LDR-V"), ("SD-LDR-S", "E-LDR-S"),
                        ("E-LDR-S", "E-LDR-V"), ("SD-LDR-S", "SD-LDR-V")):
        differences = [a["metrics"]["profit"] - b["metrics"]["profit"]
                       for a, b in zip(results[left], results[right], strict=True)]
        paired[f"{left} minus {right}"] = {"by_trajectory": differences, "mean": fsum(differences) / paths}
    payload = {
        "config": config, "training_tree": expected_tree, "training": training,
        "test_seed": test_seed,
        "online_settings": {"per_solve_seconds": online_seconds, "per_decision_seconds_LDR": planning_seconds,
                            "iteration_limit": max_iterations, "validation_used_for_selection": False},
        "test_panel": panel, "historical_selection": historical,
        "main": {name: {"summary": aggregate(results[name]), "runs": results[name]} for name in names},
        "diagnostic_RH_REL": {name: {"summary": aggregate(results[name]), "runs": results[name]}
                              for name in diagnostics},
        "paired": paired,
    }
    return payload, all(row["verification"]["passed"] for runs in results.values() for row in runs)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    for name in ("vector", "scalar", "sd"):
        parser.add_argument(f"--{name}-archive", type=Path)
    parser.add_argument("--paths", type=int, default=3)
    parser.add_argument("--iterations", type=int, default=4)
    parser.add_argument("--planning-seconds", type=float, default=6)
    parser.add_argument("--online-seconds", type=float, default=2)
    parser.add_argument("--skip-rel", action="store_true")
    parser.add_argument("--historical-selection", action="store_true",
                        help="Reproduce the H3.3 selection convention with historical archives")
    args = parser.parse_args()
    if args.paths < 1:
        parser.error("--paths must be positive")
    archive_paths = (args.vector_archive, args.scalar_archive, args.sd_archive)
    archive_bytes = tuple(path.read_bytes() if path else None for path in archive_paths)
    archives = tuple(json.loads(data) if data is not None else None for data in archive_bytes)
    with redirect_stdout(sys.stderr):
        result, valid = experiment(*load_setup(args.config), archives=archives, paths=args.paths,
                                   max_iterations=args.iterations, planning_seconds=args.planning_seconds,
                                   online_seconds=args.online_seconds, include_rel=not args.skip_rel,
                                   historical=args.historical_selection)
    result["training_archives"] = {
        kind: {"file": path.name, "sha256": sha256(data).hexdigest()} if path else None
        for kind, path, data in zip(("vector", "scalar", "sd_scalar"), archive_paths, archive_bytes)
    }
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0 if valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
