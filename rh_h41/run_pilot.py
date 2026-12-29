"""Small H4.1 CPLEX pilot. Reads H4's instance definitions and writes a separate archive."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from hashlib import sha256
from itertools import combinations
from math import fsum, prod
import os
from pathlib import Path
from statistics import mean, stdev
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / d) for d in ("src", "campaign", "examples")]
from common import Archive, THREADS, read_json, write
from generate_instances import parameters
from h35_common import runtime_signature, safe_name
from ato_pricing.data import Instance, Product, Receipt
from ato_pricing.rh_fixed import FixedRH, METHODS, Protocol, VERSION, digest
from ato_pricing.simulation import simulate
from ato_pricing.uncertainty import IIDProcess, ShockStreams, indexed_seed, sample_path
from ato_pricing.verify import verify_trajectory

OUTPUT = ROOT / "rh_h41/output"
CONFIG = ROOT / "configs/h4_1_pilot.json"


def model_inputs(settings, cell):
    physical, law = parameters(cell["system"], settings["catalog"], cell["environment"])
    physical.update(horizon=cell["simulation_periods"],
                    products=tuple(Product(**row) for row in physical["products"]),
                    initial_pipeline=tuple(Receipt(**r) for r in physical["initial_pipeline"]))
    return Instance(**physical), IIDProcess(**law)


def trajectory_summary(run, log):
    rows = run.periods
    revenue, purchases, holding = [fsum(getattr(row, field) for row in rows)
                                   for field in ("revenue", "purchases", "holding")]
    requested = fsum(x for row in rows for x in row.state.demand)
    served = fsum(x for row in rows for x in row.sales)
    return {
        "profit": run.profit, "profit_per_period": run.profit / len(rows), "revenue": revenue,
        "purchase_cost": purchases, "holding_cost": holding, "demand": requested, "sales": served,
        "fill_rate": served / requested if requested else None,
        "terminal_inventory": rows[-1].ending_inventory,
        "terminal_pipeline": tuple(asdict(r) for r in rows[-1].state.pending),
        "time": {name: fsum(getattr(record, name) for record in log) for name in
                 ("tree_seconds", "construction_seconds", "solver_seconds", "solve_wall_seconds",
                  "verification_seconds", "rounding_seconds", "total_seconds", "overrun_seconds")},
        "fallbacks": sum(r.fallback for r in log), "overruns": sum(r.overrun_seconds > 0 for r in log),
        "outcomes": {label: sum(r.outcome == label for r in log) for label in sorted({r.outcome for r in log})},
        "phase_seconds": [row.total_seconds for row in log],
    }


def run_trajectory(settings, cell, replica, number):
    instance, process = model_inputs(settings, cell)
    scope = (cell["system"], cell["environment"], replica, number)
    realized_seed = indexed_seed(settings["realized_seed"], *scope)
    planning_seed = indexed_seed(settings["planning_seed"], *scope)
    path = sample_path(process, instance.horizon, ShockStreams(realized_seed))
    methods = {}
    seen = {}
    for method in METHODS:
        leaves = cell["leaves"] if isinstance(cell["leaves"], int) else cell["leaves"][method]
        protocol = Protocol(cell["horizon"], instance.horizon, leaves, cell["seconds"])
        controller = FixedRH(method, protocol, process, planning_seed)
        result = simulate(instance, path, controller)
        check = verify_trajectory(instance, result)
        if not check.passed:
            raise ValueError(f"{cell['id']}/{replica}/{number}/{method}: failed realized trajectory replay")
        for record in controller.log:
            expected = 1 if record.phase == "post" and protocol.horizon == 1 else leaves
            if (record.horizon != protocol.horizon or record.tree.leaves != expected
                    or record.window_end != record.period + protocol.horizon - 1):
                raise ValueError("Phase violates the fixed-window contract")
            key = (record.period, record.phase, expected)
            previous = seen.setdefault(key, record.tree.tree_hash)
            if previous != record.tree.tree_hash:
                raise ValueError("Unequal exogenous planning trees at equal scenario size")
        methods[method] = {"protocol": asdict(protocol), "summary": trajectory_summary(result, controller.log),
                           "phases": [asdict(r) for r in controller.log], "trajectory": asdict(result),
                           "verification": {"passed": check.passed, "residuals": check.residuals}}
    return {"cell": cell["id"], "replica": replica, "trajectory": number,
            "realized_seed": realized_seed, "planning_seed": planning_seed, "path_hash": digest([asdict(s) for s in path]),
            "methods": methods}


def worker(job):
    output, settings, cell, replica, number, identity = job
    archive = Archive(output / "raw")
    signature = {"cell": cell, "replica": replica, "trajectory": number, "identity": identity,
                 "inputs": {name: settings[name] for name in ("realized_seed", "planning_seed", "catalog")}}
    archive.directory.mkdir(parents=True, exist_ok=True)
    record, source = archive.stage(safe_name(cell["id"]), signature,
                                   lambda: run_trajectory(settings, cell, replica, number))
    print(cell["id"], replica, number, source, flush=True)
    return record["payload"]


def ci(sample):
    center = mean(sample)
    if len(sample) < 2:
        return {"mean": center, "ci95": None}
    from scipy.stats import t
    margin = float(t.ppf(.975, len(sample) - 1)) * stdev(sample) / len(sample)**.5
    return {"mean": center, "ci95": [center - margin, center + margin]}


def aggregate(settings, raw, wall):
    cells = []
    trajectory_rows = []
    for cell in settings["cells"]:
        cases = [r for r in raw if r["cell"] == cell["id"]]
        if not cases:
            continue
        for row in cases:
            for method, data in row["methods"].items():
                trajectory_rows.append({"cell": row["cell"], "replica": row["replica"], "trajectory": row["trajectory"],
                                        "method": method, "path_hash": row["path_hash"], **data["summary"]})
        reps = sorted({r["replica"] for r in cases})
        methods, contrasts = {}, []
        for method in METHODS:
            paths = [r["methods"][method]["summary"] for r in cases]
            replica_rows = []
            for repetition in reps:
                group = [r["methods"][method]["summary"] for r in cases if r["replica"] == repetition]
                replica_rows.append({"replica": repetition, "paths": len(group),
                                     "profit": mean(row["profit"] for row in group),
                                     "profit_per_period": mean(row["profit_per_period"] for row in group),
                                     "fallbacks": sum(row["fallbacks"] for row in group)})
            phases = sorted(t for summary in paths for t in summary["phase_seconds"])
            means = {key: mean(r[key] for r in paths) for key in
                      ("profit_per_period", "revenue", "purchase_cost", "holding_cost")}
            fallback_reasons = {}
            for r in cases:
                for phase in r["methods"][method]["phases"]:
                    if phase["fallback"]:
                        key = phase["outcome"]
                        fallback_reasons[key] = fallback_reasons.get(key, 0) + 1
            methods[method] = {"profit": ci([r["profit"] for r in replica_rows]), **means,
                               "replicas": replica_rows, "phase_mean": mean(phases),
                               "phase_p95": phases[max(0, (95 * len(phases) + 99) // 100 - 1)],
                               "fallbacks": sum(r["fallbacks"] for r in paths),
                               "overruns": sum(r["overruns"] for r in paths), "fallback_reasons": fallback_reasons,
                               "fill_rate": fsum(r["sales"] for r in paths) / fsum(r["demand"] for r in paths)
                               if fsum(r["demand"] for r in paths) else None,
                               "mean_seconds_per_trajectory": mean(r["time"]["total_seconds"] for r in paths),
                               "mean_terminal_inventory": mean(fsum(r["terminal_inventory"]) for r in paths),
                               "mean_terminal_pipeline": mean(fsum(x["quantity"] for x in r["terminal_pipeline"])
                                                              for r in paths)}
        for left, right in combinations(METHODS, 2):
            paired = [{"replica": r["replica"], "trajectory": r["trajectory"],
                       "difference": r["methods"][left]["summary"]["profit"] - r["methods"][right]["summary"]["profit"]}
                      for r in cases]
            means = [mean(p["difference"] for p in paired if p["replica"] == rep) for rep in reps]
            contrasts.append({"left": left, "right": right, "trajectory_pairs": paired, "replica_means": means,
                              **ci(means)})
        cells.append({"configuration": cell, "total_paths": len(cases), "methods": methods, "contrasts": contrasts})
    grid = settings["provisional_grid"]
    other_factors = prod(len(grid[key]) for key in ("systems", "horizons", "leaves", "environments"))
    phase_count_per_cell = len(METHODS) * grid["replicas"] * grid["trajectories"] * grid["simulation_periods"] * 2
    nominal_seconds = other_factors * sum(grid["phase_seconds"]) * phase_count_per_cell
    reference_cells = [cell for cell in cells if cell["configuration"]["comparison"] == "A"]
    phase_means = [mean(m["phase_mean"] for m in cell["methods"].values()) for cell in reference_cells]
    nominal_phases = other_factors * len(grid["phase_seconds"]) * phase_count_per_cell
    return {"version": VERSION, "cells": cells, "trajectory_rows": trajectory_rows, "pilot_elapsed_seconds": wall,
            "estimate": {"grid_cells": other_factors * len(grid["phase_seconds"]), "grid_comparison": "A",
                         "phase_count": nominal_phases,
                         "nominal_worker_hours": nominal_seconds / 3600,
                         "nominal_wall_hours_12_workers": nominal_seconds / 43200,
                         "observed_a_phase_means": phase_means,
                         "illustrative_wall_hours_if_concentrated_at_observed_a_means":
                             [mean_phase * nominal_phases / 43200 for mean_phase in phase_means]}}


def verify_terminal_prefix(raw):
    shorter = next((r for r in raw if r["cell"] == "T-S1-H4-B64-U00-N12"), None)
    longer = next((r for r in raw if r["cell"] == "A-S1-H4-B64-U00" and r["replica"] == r["trajectory"] == 1), None)
    if shorter is None or longer is None:
        return None
    outcome = {}
    for method in METHODS:
        s = shorter["methods"][method]
        l = longer["methods"][method]
        short = s["trajectory"]["periods"]
        long_prefix = l["trajectory"]["periods"][:len(short)]
        checks = [a["tree"]["tree_hash"] == b["tree"]["tree_hash"]
                  for a, b in zip(s["phases"], l["phases"])]
        if not all(checks):
            raise ValueError("The simulation endpoint changed exogenous planning")
        # Timed decisions can diverge even on the same input. Report realized equality separately.
        outcome[method] = {"prefix_tree_hashes_equal": True, "prefix_ledger_equal": short == long_prefix,
                           "short_length": len(short), "long_length": len(l["trajectory"]["periods"]),
                           "short_last_window_end": s["phases"][-1]["window_end"]}
    return outcome


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, help="Defaults to output/<phase budget>s")
    parser.add_argument("--config", type=Path, default=CONFIG)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--cell", action="append")
    parser.add_argument("--phase-seconds", type=int, help="Common phase budget for every selected cell")
    args = parser.parse_args()
    if not 1 <= args.workers <= 12:
        parser.error("--workers must be between 1 and 12")
    os.environ.update(THREADS)
    settings = read_json(args.config)
    if args.phase_seconds is not None:
        levels = settings["provisional_grid"]["phase_seconds"]
        if args.phase_seconds not in levels:
            parser.error(f"--phase-seconds must be one of {levels}")
        settings["cells"] = [dict(cell, seconds=args.phase_seconds) for cell in settings["cells"]]
    cells = [cell for cell in settings["cells"] if not args.cell or cell["id"] in args.cell]
    budgets = {cell["seconds"] for cell in cells}
    if not cells:
        parser.error("No pilot cells match")
    if args.root is None and len(budgets) != 1:
        parser.error("--root is required when the selected cells have different phase budgets")
    root = args.root or OUTPUT / f"{next(iter(budgets)):g}s"
    if settings["realized_seed"] == settings["planning_seed"]:
        parser.error("Use independent realized and planning seeds")
    modules = ("rh_h41/run_pilot.py", "campaign/generate_instances.py", "configs/vector_ldr_w.json",
               *(f"src/ato_pricing/{m}.py" for m in ("rh_fixed", "tree", "data", "uncertainty", "baseline",
                   "verify", "simulation", "ms_rh", "rel_eval", "solution", "solve_context", "vector_rule")))
    identity = {"version": VERSION, "runtime": runtime_signature(),
                "sources": {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in modules}}
    jobs = [(root, settings, cell, r, p, identity) for cell in cells
            for r in range(1, cell["replicas"] + 1) for p in range(1, cell["trajectories"] + 1)]
    if not jobs:
        parser.error("No pilot cells match")
    start = perf_counter()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        raw = list(pool.map(worker, jobs))
    summary = aggregate(settings, raw, perf_counter() - start)
    summary.update(identity=identity, workers=args.workers, terminal_prefix=verify_terminal_prefix(raw))
    label = "summary" if args.cell is None else "summary-" + digest(sorted(args.cell))[:12]
    write(root / f"{label}.json", summary)
    print(f"{len(jobs)} pilot trajectories and {len(summary['trajectory_rows'])} verified method runs", flush=True)


if __name__ == "__main__":
    main()
