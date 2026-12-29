"""Export complete and independently replayed H4.2 trajectories and execution status."""

import json
from math import fsum

from production_common import (METHODS, checked, digest, directory, manifest, parser, read_json, read_prefix,
                               read_run_header, record_key, write, load_model, locked)
from campaign.consolidate_results import export_csv
from rh_h42.production.run_instance import ledger, verify_prefix, verify_tree_records


def ratio(a, b):
    return a / b if b else None


def columns(prefix, values):
    return {f"{prefix}_{i}": value for i, value in enumerate(values, 1)}


def export_tables(out, tables):
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        write(out / f"{name}.json", rows)
        export_csv(out / f"{name}.csv", [
            {key: json.dumps(value, ensure_ascii=False) if isinstance(value, (list, tuple, dict)) else value
             for key, value in row.items()} for row in rows
        ])


def execution_rows(ctx, entries, window):
    periods, solves = [], []
    for entry in entries:
        row, pre, post = (entry[key] for key in ("ledger", "pre", "post"))
        state = row["state"]
        action = state["action"]
        t = pre["period"]
        total_demand, total_sales = fsum(state["demand"]), fsum(row["sales"])
        periods.append({**ctx, "period": t, "planning_end": pre["window_end"],
                        "profit": row["profit"], "revenue": row["revenue"], "purchases": row["purchases"],
                        "holding": row["holding"], "demand": total_demand, "sales": total_sales,
                        "lost_sales": fsum(row["lost_sales"]), "fill_rate": ratio(total_sales, total_demand),
                        "inventory": fsum(row["ending_inventory"]), "orders": fsum(action["orders"]),
                        "pipeline": state["pending"], **columns("price", action["prices"]),
                        **columns("purchase_qty", action["orders"]), **columns("inventory_qty", row["ending_inventory"]),
                        **columns("demand_qty", state["demand"]), **columns("sales_qty", row["sales"]),
                        **columns("lost_sales_qty", row["lost_sales"]),
                        "pre_tree_seconds": pre["tree_seconds"], "pre_construction_seconds": pre["construction_seconds"],
                        "pre_solver_seconds": pre["solver_seconds"], "pre_total_seconds": pre["total_seconds"],
                        "rounding_seconds": pre["rounding_seconds"],
                        "conditioning_seconds": post["conditioning_seconds"],
                        "post_construction_seconds": post["construction_seconds"],
                        "post_solver_seconds": post["solver_seconds"], "post_solve_wall_seconds": post["solve_wall_seconds"],
                        "post_total_seconds": post["total_seconds"],
                        "verification_seconds": pre["verification_seconds"] + post["verification_seconds"]
                        + entry["ledger_verification_seconds"],
                        "iteration_seconds": entry["iteration_seconds"],
                        "pre_overrun_seconds": pre["overrun_seconds"], "post_overrun_seconds": post["overrun_seconds"],
                        "pre_status": pre["outcome"], "post_status": post["outcome"],
                        "pre_fallback": pre["fallback"], "post_fallback": post["fallback"],
                        "pre_tree_leaves": pre["tree"]["leaves"], "post_tree_leaves": post["conditioned_leaves"],
                        "pre_tree_nodes": pre["tree"]["pre_nodes"] + pre["tree"]["post_nodes"],
                        "post_tree_nodes": len(post["original_pre"]) + len(post["original_post"]),
                        "pre_tree_hash": pre["tree"]["tree_hash"], "post_tree_hash": post["conditioned_tree_hash"],
                        "planning_seed": pre["tree"]["seed"], "nearest_node": post["selected_id"],
                        "nearest_distance": post["distance"], **entry["memory"],
                        **{f"rel_{key}": val for key, val in (entry["rel_eval"] or {}).items()}})
        for phase in (pre, post):
            for attempt in phase["attempts"]:
                report = attempt["report"] or {}
                dimension = report.get("variable_count")
                discrete = report.get("branch_and_bound")
                solves.append({**ctx, "period": t, "phase": phase["phase"], "model": attempt["model"],
                               "outcome": attempt["outcome"], "error": attempt["error"],
                               "verified_objective": attempt["verified_objective"],
                               "binary_variables": report.get("binary_variables"),
                               "integer_variables": report.get("integer_variables"),
                               "continuous_variables": None if dimension is None else
                                   dimension - report["binary_variables"] - report["integer_variables"],
                               "bb_nodes": report["nodes_processed"] if discrete else None,
                               "cplex_problem_type": attempt.get("cplex_problem_type"),
                               **{field: report.get(field) for field in
                                  ("status", "status_code", "has_incumbent", "optimal", "objective", "best_bound",
                                   "relative_gap", "variable_count", "constraint_count", "solver_seconds",
                                   "construction_seconds", "wall_seconds", "nodes_remaining")},
                               "time_limit": report.get("options", {}).get("time_limit")})
    first, last = periods[:window], periods[-window:]
    realized = fsum(row["profit"] for row in periods)
    flow = {key: fsum(row[key] for row in periods) for key in ("revenue", "purchases", "holding", "demand",
                                                              "sales", "lost_sales")}
    effort = {key: fsum(row[key] for row in periods) for key in ("pre_total_seconds", "post_total_seconds",
                                                               "iteration_seconds", "pre_solver_seconds",
                                                               "post_solver_seconds", "verification_seconds")}
    last_row = entries[-1]["ledger"]
    metrics = {**ctx, "profit_total": realized, "profit_per_period": realized / len(periods), **flow, **effort,
               "first_profit_per_period": fsum(row["profit"] for row in first) / len(first),
               "last_profit_per_period": fsum(row["profit"] for row in last) / len(last),
               "fill_rate": ratio(flow["sales"], flow["demand"]),
               "terminal_inventory": last_row["ending_inventory"], "terminal_pipeline": last_row["state"]["pending"],
               "pre_fallbacks": sum(r["pre_fallback"] for r in periods), "post_fallbacks": sum(r["post_fallback"] for r in periods),
               "pre_overruns": sum(r["pre_overrun_seconds"] > 0 for r in periods),
               "post_overruns": sum(r["post_overrun_seconds"] > 0 for r in periods),
               "peak_process_rss_kib": max((r["peak_rss_kib"] or 0 for r in periods), default=0)}
    return metrics, periods, solves


def consolidate(root, out):
    data = manifest(root)
    cfg = data["settings"]
    signature = read_run_header(root, data) if (root / "execution.json").exists() else None
    tables = {name: [] for name in ("trajectories", "periods", "solves", "status")}
    cells = {c["id"]: c for c in cfg["cells"]}
    for task in data["instances"]:
        folder = directory(root, task)
        cell = cells[task["cell"]]
        panel = data["panels"][task["panel"]]
        ctx = {"kind": data["kind"], "instance": task["id"], "cell": cell["id"], "replica": task["replica"],
               "environment": cell["environment"], "leaves": cell["leaves"], "conditional_leaves": cell["post_leaves"],
               "path_hash": panel["path_hash"], "realized_seed": str(panel["realized_seed"]),
               "planning_seed_root": str(panel["planning_seed"])}
        state = read_json(folder / "state.json") if (folder / "state.json").exists() else {}
        for method in METHODS:
            base = {**ctx, "method": method}
            completion = folder / method / "complete.json"
            was_complete = completion.exists()
            observed = 0
            status, error = "pending", None
            try:
                if signature is None and (folder / method).exists():
                    raise ValueError("Method archives without a campaign execution identity")
                entries, previous = read_prefix(folder, task, method, signature, cfg["simulation_periods"])
                observed = len(entries)
                if was_complete:
                    if checked(completion, record_key(signature, task, method, previous=previous)) != {
                            "periods": cfg["simulation_periods"], "last_hash": previous} or observed != cfg["simulation_periods"]:
                        raise ValueError("Incomplete checkpoint series marked complete")
                    instance, _ = load_model(data, cell)
                    verify_prefix(instance, [ledger(r["ledger"]) for r in entries])
                    for t, entry in enumerate(entries, 1):
                        if (entry["path_hash"] != panel["path_hash"] or digest(entry["ledger"]["state"]["shock"])
                                != digest(panel["shocks"][t - 1])):
                            raise ValueError("Realized path differs from the signed panel")
                        verify_tree_records(folder, task, signature, t, entry["pre"], entry["post"])
                    metrics, periods, solves = execution_rows(base, entries, cfg["early_late_periods"])
                    tables["trajectories"].append(metrics)
                    tables["periods"].extend(periods)
                    tables["solves"].extend(solves)
                    status = "completed"
                else:
                    worker = state.get("methods", {}).get(method, {})
                    status = worker.get("status", "incomplete" if observed else "pending")
                    if status == "running" and not locked(folder):
                        status = "interrupted"
                    error = worker.get("error")
            except (ValueError, KeyError, OSError) as exc:
                status, error = "incompatible", str(exc)
            tables["status"].append({**base, "status": status, "completed_periods": observed, "error": error})
    export_tables(out, tables)
    write(out / "inputs.json", {"inputs_hash": digest(data), "execution": signature,
                                "kind": data["kind"], "settings": cfg})
    return tables


def main():
    cli = parser(__doc__)
    args = cli.parse_args()
    tables = consolidate(args.root, args.root / "analysis")
    print(", ".join(f"{len(rows)} {key}" for key, rows in tables.items()))


if __name__ == "__main__":
    main()
