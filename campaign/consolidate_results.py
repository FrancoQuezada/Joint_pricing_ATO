"""Consolidate verified solutions, trajectories and paired replica statistics."""

import argparse
from collections import defaultdict
import csv
from itertools import combinations
from math import fsum, isfinite
from pathlib import Path
from statistics import mean, stdev
from tempfile import NamedTemporaryFile

from common import Archive, DEFAULT, METHODS, OOS, REFERENCES, digest, read_checked, read_json, selected, write
from h341_experiment import upper

TOLERANCE = 1e-6
MAIN_METHODS = tuple(m for m in METHODS if m not in REFERENCES)


def finite(value):
    return value is not None and isfinite(value)


def difference(target, value):
    if target is None or value is None:
        return None, None
    absolute = target - value
    if absolute < -TOLERANCE * max(1.0, abs(target)):
        raise ValueError(f"Verified profit {value} exceeds upper objective {target}")
    absolute = max(0.0, absolute)
    return absolute, 100 * absolute / abs(target) if target else None


def verified_candidate(candidate):
    check = candidate.get("verification")
    return check["physical"]["recomputed_objective"] if check and check["passed"] else None


def summarize_is(name, stage, chosen):
    calls = stage["calls"]
    dependencies = stage["dependency_calls"]
    full_calls = dependencies + calls
    candidates = stage["candidates"]
    projected = [(key, row) for key, row in stage["projections"].items() if finite(row["profit"])]
    best_key, best = max(projected, key=lambda x: x[1]["profit"], default=(None, {}))
    chosen_key = chosen["method"] if chosen else None
    chosen_projection = stage["projections"].get(chosen_key, {})
    if name not in ("E-LDR-V", "SD-LDR-V-AO", "E-LDR-S", "SD-LDR-S"):
        projected_key = (f"ih-{len(stage['details']['steps'])}" if name.startswith("IH") else best_key)
        chosen_projection = stage["projections"].get(projected_key, {})
    _, best_fit = max(((key, fit) for key, fit in candidates.items() if verified_candidate(fit) is not None),
                      key=lambda x: verified_candidate(x[1]), default=(None, None))
    training_objective = verified_candidate(best_fit) if best_fit else best.get("profit")
    discrete_report = stage["details"].get("solution", {}).get("report") if name == "MS-TREE" else None
    if name == "TS-COMMIT":
        discrete_report = stage["details"].get("solver")
    internal_report = (best_fit["solution"]["report"] if best_fit else
                       discrete_report if discrete_report else best.get("report"))
    if name.startswith("IH"):
        steps = stage["details"].get("steps", [])
        effective = [step["operations"] for step in steps]
        if effective:
            training_objective = max(map(verified_candidate, effective))
            internal_report = effective[-1]["solution"]["report"]
    if name == "REL-EVAL":
        training_objective = stage["details"].get("relaxed_objective")
        internal_report = stage["details"].get("relaxation", {}).get("solution", {}).get("report")
    value = best.get("profit")
    scope = ("free_vector_tree" if name in ("REL-EVAL", "V-FREE") else
             "free_scalar_tree" if name.startswith("S-FREE") else
             "continuous_scalar_rule" if name in ("E-LDR-S", "SD-LDR-S") else
             "weighted_vector_rule" if name in ("E-LDR-V", "SD-LDR-V-AO", "IH-V-MANUSCRIPT-v0") else
             "fixed_catalog_tree")
    internal_bound = None
    if discrete_report is not None:
        internal_bound = upper(discrete_report, checked=value is not None)
    if name in ("E-LDR-V", "V-FREE", "S-FREE-QP", "S-FREE-UB", "MAX-PRICE"):
        internal_bound = upper(internal_report, checked=training_objective is not None)
    if name in ("E-LDR-S", "SD-LDR-S", "SD-LDR-V-AO", "IH-V-MANUSCRIPT-v0", "REL-EVAL"):
        # A recorded AO subproblem bound is local to that block. Valid free
        # and scalar-envelope bounds are transferred below at instance scope.
        internal_bound = None
    qp_nodes = [r["nodes_processed"] for r in calls if r["nodes_processed"] >= 0
                and r["branch_and_bound"]]
    ms_check = stage["details"].get("verification") if name == "MS-TREE" else None
    ms_exact = (ms_check["recomputed_objective"] if ms_check and ms_check["passed"]
                and discrete_report and discrete_report["optimal"] else None)
    return {"method": name, "objective_scope": scope, "training_objective": training_objective,
            "best_discrete_profit": value, "best_discrete_candidate": best_key,
            "selected_candidate": chosen_key, "selected_training_objective": chosen["training_objective"] if chosen else None,
            "selected_discrete_profit": chosen_projection.get("profit"),
            "best_sd_consistent": best.get("state_consistent"),
            "selected_sd_consistent": chosen_projection.get("state_consistent"),
            "best_sd_inconsistent_nodes": len(best.get("inconsistent_nodes", [])),
            "selected_sd_inconsistent_nodes": len(chosen_projection.get("inconsistent_nodes", [])),
            "stop": stage["stop"], "full_seconds": stage["time"]["full"],
            "incremental_seconds": stage["time"]["incremental"], "shared_seconds": stage["time"]["shared"],
            "overrun_seconds": stage["time"]["overrun"], "budget_seconds": stage["time"]["budget_seconds"],
            "shared_scalar_seconds": stage["shared_scalar_seconds"], "shared_scalar_source": stage["shared_scalar_source"],
            "dependency_seconds": stage["dependency_seconds"],
            "solver_seconds": fsum(r["solver_seconds"] for r in full_calls),
            "solver_wall_seconds": fsum(r["wall_seconds"] for r in full_calls),
            "construction_seconds": fsum(r["construction_seconds"] for r in full_calls),
            "verification_seconds": stage["time"]["verification_seconds"] + stage["shared_verification_seconds"]
            + stage["dependency_verification_seconds"],
            "incremental_solver_seconds": fsum(r["solver_seconds"] for r in stage["incremental_calls"]),
            "incremental_construction_seconds": fsum(r["construction_seconds"] for r in stage["incremental_calls"]),
            "incremental_verification_seconds": stage["time"]["verification_seconds"],
            "iterations": stage["iterations"], "iterations_started": stage["iterations_started"], "subproblems": len(calls), "full_subproblems": len(full_calls),
            "variables": internal_report["variable_count"] if internal_report else None,
            "constraints": internal_report["constraint_count"] if internal_report else None,
            "binary_variables": internal_report["binary_variables"] if internal_report else None,
            "integer_variables": internal_report["integer_variables"] if internal_report else None,
            "peak_variables": max((r["variable_count"] for r in calls), default=None),
            "peak_constraints": max((r["constraint_count"] for r in calls), default=None),
            "nodes_explored": sum(qp_nodes) if qp_nodes else None,
            "nodes_pending": discrete_report.get("nodes_remaining") if discrete_report else None,
            "native_relative_gap": discrete_report["relative_gap"] if discrete_report else None,
            "training_bound": internal_bound, "training_bound_source": name if internal_bound is not None else None,
            "ms_processed_root_bound": None,
            "ms_exact": ms_exact,
            "ms_incumbent": value if name == "MS-TREE" else None,
            "ms_best_bound": internal_bound if name == "MS-TREE" else None,
            "explicit_lp_optimum": training_objective if name == "V-FREE" and internal_report
            and internal_report["optimal"] else None,
            "rel_eval_rounding_loss": stage["details"].get("rounding_loss")}


def compare(rows):
    by_method = {r["method"]: r for r in rows}
    feasible = [r["best_discrete_profit"] for r in rows if r["best_discrete_profit"] is not None]
    provisional = max(feasible, default=None)
    complete = all(m in by_method for m in MAIN_METHODS)
    bks = provisional if complete else None
    ms, free = by_method.get("MS-TREE", {}), by_method.get("V-FREE", {})
    lp = free.get("explicit_lp_optimum")
    ms_bound = ms.get("ms_best_bound")
    bound, source = min(((value, method) for value, method in ((ms_bound, "MS-TREE"), (lp, "V-FREE"))
                         if value is not None), default=(None, None))
    for row in rows:
        training_bound = row["training_bound"]
        training_source = row["training_bound_source"]
        if row["method"] in ("SD-LDR-V-AO", "IH-V-MANUSCRIPT-v0", "REL-EVAL") and lp is not None:
            training_bound, training_source = lp, "V-FREE"
        if row["method"] in ("E-LDR-S", "SD-LDR-S"):
            training_bound, training_source = min(
                ((by_method[m]["training_bound"], m) for m in ("S-FREE-QP", "S-FREE-UB")
                 if m in by_method and by_method[m]["training_bound"] is not None), default=(None, None))
        z = row["best_discrete_profit"]
        absolute, percent = difference(bks, z)
        certified_absolute, certified_percent = difference(bound, z)
        exact_absolute, exact_percent = difference(ms.get("ms_exact"), z)
        internal_abs, internal_pct = difference(training_bound, row["training_objective"])
        row.update(is_complete=complete, bks=bks, partial_bks=provisional, ub=bound, ub_source=source,
                   gap_bks_absolute=absolute, gap_bks_pct=percent, gap_certified_absolute=certified_absolute,
                   gap_certified_pct=certified_percent, gap_exact_absolute=exact_absolute, gap_exact_pct=exact_percent,
                   training_bound=training_bound, training_bound_source=training_source,
                   training_gap_absolute=internal_abs, training_gap_pct=internal_pct)
        if row["method"] == "MS-TREE":
            row["explicit_lp_optimum"] = lp
    return rows


def timing(plan, name):
    values = [row[name] for row in plan if row.get(name) is not None]
    return fsum(values) if values else None


def trajectory_timing(run, key):
    value = timing(run["planning"], key)
    if key == "pricing_seconds" and run["metrics"].get("direct_pricing_seconds"):
        return (value or 0.0) + run["metrics"]["direct_pricing_seconds"]
    return value


def context(config):
    return {"id": config["id"], "case": config["case"], "replica": config["replica"],
            "panels": ",".join(config["panels"]), "system": config["system"], "catalog": config["catalog"],
            "uncertainty": config["uncertainty"], "scenarios": config["scenarios"],
            "primary_online_cap": config["online_caps"][0]}


def mean_or_none(values):
    finite_values = [value for value in values if value is not None]
    return mean(finite_values) if finite_values else None


def interval(values, confidence=.95):
    from scipy.stats import t
    n = len(values)
    average = mean(values)
    if n < 2:
        return {"replicas": n, "mean": average, "ci_low": None, "ci_high": None}
    half = t.ppf((1 + confidence) / 2, n - 1) * stdev(values) / n**.5
    return {"replicas": n, "mean": average, "ci_low": average - half, "ci_high": average + half}


def export_csv(path, rows):
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with NamedTemporaryFile(mode="w", newline="", encoding="utf-8", dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            if fields:
                writer = csv.DictWriter(file, fieldnames=fields)
                writer.writeheader()
                writer.writerows(rows)
            file.flush()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def consolidate(root, out):
    tables = {name: [] for name in ("is", "oos", "trajectories", "paired", "intervals", "unavailable", "trees")}
    crosses = {}
    groups = defaultdict(list)
    for row in selected(root):
        directory = root / "instances" / row["id"]
        config = read_checked(directory / "config.json")
        if digest(config) != row["signature"]:
            raise ValueError(f"Configuration changed for {row['id']}")
        ctx = context(config)
        tree = config["tree"]
        tables["trees"].append({**ctx, **tree, "scalar_qp_compatible": config["scalar_interval"]["compatible"]})
        from h35_evaluation import read_manifest

        manifests = [read_manifest(path) for path in sorted(directory.glob("manifests/*.json"))]
        manifests.sort(key=lambda m: len(m["policies"]), reverse=True)
        choices = {}
        for manifest in manifests:
            for name, info in manifest["selected"].items():
                choices.setdefault(name, info)
            for name, reason in manifest.get("unavailable", {}).items():
                tables["unavailable"].append({**ctx, "phase": "oos", "method": name, "reason": reason})
        stages = {}
        for path in sorted(directory.glob("is/*.json.gz")):
            item = read_json(path)
            signature = item["signature"]
            if signature["run"]["input"] != row["signature"]:
                raise ValueError(f"Incompatible IS input in {path}")
            stages[signature["method"]] = Archive.load(path, signature)["payload"]
        offline = compare([{**ctx, **summarize_is(m, stages[m], choices.get(m))} for m in METHODS if m in stages])
        tables["is"].extend(offline)
        costs = {OOS.get(item["method"], item["method"]): item["full_seconds"] for item in offline}
        compared = defaultdict(dict)
        for path in sorted(directory.glob("oos/*.json.gz")):
            record = read_json(path)
            signature = record["signature"]
            if signature["validation"]["run"]["input"] != row["signature"]:
                raise ValueError(f"Incompatible OOS input in {path}")
            result = Archive.load(path, signature)["payload"]
            cap = signature["cap"]
            for method, data in result["policies"].items():
                stored = compared[cap].get(method)
                if stored is not None:
                    if stored[0]["panel_hash"] != result["panel_hash"] or stored[1]["rule_hash"] != data["rule_hash"]:
                        raise ValueError(f"Conflicting OOS inputs for {row['id']} / {cap} / {method}")
                    if len(stored[0]["policies"]) >= len(result["policies"]):
                        continue
                compared[cap][method] = (result, data)
        for cap, methods in compared.items():
            samples, panels = {}, {}
            for method, (result, data) in methods.items():
                summary = data["summary"]
                runs = data["runs"]
                panels[method] = result["panel_hash"]
                samples[method] = {r["trajectory"]: r["metrics"]["profit"] for r in runs}
                flags = {**ctx, "method": method, "online_cap": cap, "panel_hash": result["panel_hash"],
                         "manifest_hash": result["manifest_hash"]}
                for r in runs:
                    metrics = r["metrics"]
                    tables["trajectories"].append({**flags, "trajectory": r["trajectory"],
                        **{k: v for k, v in metrics.items() if not isinstance(v, (list, dict))},
                        **{key: trajectory_timing(r, key) for key in ("pricing_seconds", "operational_seconds", "joint_seconds")}})
                tables["oos"].append({**flags, **summary,
                    "test_paths": len(runs), "offline_training_seconds": 0.0 if method in ("MS-RH", "REL-EVAL-RH",
                    "MAX-PRICE", "MIN-PRICE") else costs.get(method),
                    **{f"mean_{key}": mean_or_none(trajectory_timing(r, key) for r in runs)
                       for key in ("pricing_seconds", "operational_seconds", "joint_seconds")}})
                groups["profit", row["case"], cap, method, None].append(summary["mean_profit"])
                crosses[row["case"], row["replica"], cap, method] = (result["panel_hash"], samples[method], ctx)
            for left, right in combinations(sorted(samples), 2):
                if panels[left] != panels[right] or samples[left].keys() != samples[right].keys():
                    raise ValueError("Pairing requires identical indexed test trajectories")
                delta = mean(samples[left][i] - samples[right][i] for i in samples[left])
                tables["paired"].append({**ctx, "contrast": "policy", "online_cap": cap, "method": left,
                                         "reference": right, "mean_difference": delta})
                groups["policy", row["case"], cap, left, right].append(delta)
    for (case, replica, cap, method), (panel, sample, ctx) in crosses.items():
        comparisons = []
        if "B2" in ctx["panels"].split(",") and ctx["scenarios"] != 256 and cap == 16:
            comparisons.append(("offline_tree", "S4-B256-K10-U00", cap))
        if "B3" in ctx["panels"].split(",") and cap > ctx["primary_online_cap"]:
            comparisons.append(("online_tree", case, ctx["primary_online_cap"]))
        for contrast, other_case, other_cap in comparisons:
            other = crosses.get((other_case, replica, other_cap, method))
            if other is None or panel != other[0] or sample.keys() != other[1].keys():
                continue
            delta = mean(sample[i] - other[1][i] for i in sample)
            reference = f"{other_case}@{other_cap}"
            tables["paired"].append({**ctx, "contrast": contrast, "online_cap": cap, "method": method,
                                     "reference": reference, "mean_difference": delta})
            groups[contrast, case, cap, method, reference].append(delta)
    for (contrast, case, cap, method, reference), values in sorted(groups.items()):
        tables["intervals"].append({"contrast": contrast, "case": case, "online_cap": cap,
                                    "method": method, "reference": reference, **interval(values)})
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        export_csv(out / f"{name}.csv", rows)
        write(out / f"{name}.json", rows)
    return tables


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    tables = consolidate(args.root, args.out or args.root / "analysis")
    print(", ".join(f"{len(rows)} {key}" for key, rows in tables.items()))
