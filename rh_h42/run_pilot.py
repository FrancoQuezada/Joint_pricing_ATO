"""Run the signed H4.2 diagnostic on paired S4 paths and fixed planning trees."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from hashlib import sha256
from itertools import combinations
from math import fsum
import os
from pathlib import Path
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / d) for d in ("rh_h41", "src", "campaign", "examples")]
from run_pilot import model_inputs, trajectory_summary
from common import Archive, THREADS, read_json, write
from h35_common import runtime_signature
from ato_pricing.baseline import SolveOptions
from ato_pricing.rh_fixed import FixedRH, METHODS, Protocol, digest
from ato_pricing.rh_subtree import VERSION, OperationalRecord, SubtreeRH
from ato_pricing.simulation import simulate
from ato_pricing.uncertainty import ShockStreams, indexed_seed, sample_path
from ato_pricing.verify import verify_trajectory

CONFIG = ROOT / "configs/h4_2_pilot.json"
OUTPUT = ROOT / "rh_h42/output"


class PairedPolicy(SubtreeRH):
    """Reuse the predecision exactly when alternative mechanisms reach the same state."""

    def __init__(self, mechanism, cache, *args, **kwargs):
        super().__init__(*args, direct=mechanism == "direct", **kwargs)
        self.mechanism, self.cache = mechanism, cache

    def pre_decision(self, instance, state):
        if state not in self.cache:
            action = super().pre_decision(instance, state)
            self.cache[state] = (action, self.saved, self.log[-1])
        else:
            action, self.saved, phase = self.cache[state]
            self.log.append(phase)
        return action

    def post_decision(self, instance, state):
        if self.mechanism == "h41-full":
            return FixedRH.post_decision(self, instance, state)
        return super().post_decision(instance, state)


def run_case(settings, periods, env, method):
    cell = {"system": settings["system"], "environment": env, "simulation_periods": periods}
    instance, process = model_inputs(settings, cell)
    pre_seconds = settings["pre_seconds"]
    protocol = Protocol(settings["horizon"], periods, settings["leaves"], pre_seconds,
                        implementation_periods=settings["implementation_periods"])
    realized_seed = indexed_seed(settings["realized_seed"], env, 1)
    planning_seed = indexed_seed(settings["planning_seed"], env, 1)
    path = sample_path(process, periods, ShockStreams(realized_seed))
    mechanisms = ["subtree-lp"]
    if periods == settings["diagnostic_periods"]:
        mechanisms.append("direct")
        if env in settings["full_comparator"]:
            mechanisms.append("h41-full")
    runs, cache = {}, {}
    for mechanism in mechanisms:
        controller = PairedPolicy(mechanism, cache, method, protocol, process, planning_seed,
                                  SolveOptions(mip_gap=settings["pilot_mip_gap"]),
                                  lp_seconds=settings["lp_seconds"], distance_weights=settings["distance_weights"])
        run = simulate(instance, path, controller)
        check = verify_trajectory(instance, run)
        if not check.passed:
            raise ValueError(f"{env}/{method}/{mechanism}: failed independent trajectory replay")
        phases = controller.log
        for phase in phases:
            if phase.horizon != protocol.horizon or phase.window_end != phase.period + protocol.horizon - 1:
                raise ValueError("Planning horizon changed")
            if isinstance(phase, OperationalRecord):
                if phase.original_leaves != protocol.leaves or phase.conditioned_leaves != settings["conditional_leaves"]:
                    raise ValueError("Unexpected subtree leaf count")
            elif phase.tree.leaves != protocol.leaves:
                raise ValueError("Unexpected H4.1/predecision leaf count")
        metrics = trajectory_summary(run, phases)
        metrics["pre_seconds"] = fsum(r.total_seconds for r in phases if r.phase == "pre")
        metrics["post_seconds"] = fsum(r.total_seconds for r in phases if r.phase == "post")
        metrics["conditioning_seconds"] = fsum(r.conditioning_seconds for r in phases
                                               if isinstance(r, OperationalRecord))
        metrics["post_solver_seconds"] = fsum(r.solver_seconds for r in phases if r.phase == "post")
        metrics["post_fallbacks"] = sum(r.fallback for r in phases if r.phase == "post")
        metrics["rh_iterations"] = [
            {"period": pre.period, "pre_seconds": pre.total_seconds, "post_seconds": post.total_seconds,
             "total_seconds": pre.total_seconds + post.total_seconds}
            for pre, post in zip(phases[::2], phases[1::2], strict=True)
        ]
        runs[mechanism] = {"metrics": metrics, "phases": [asdict(r) for r in phases],
                           "trajectory": asdict(run), "verification": {"passed": check.passed,
                                                                      "residuals": check.residuals}}
    return {"environment": env, "method": method, "periods": periods, "realized_seed": realized_seed,
            "planning_seed": planning_seed, "path_hash": digest([asdict(s) for s in path]),
            "pre_plans": [{"state": asdict(state), "action": asdict(action), "tree": asdict(saved.tree),
                           "decisions": None if saved.decisions is None else asdict(saved.decisions)}
                          for state, (action, saved, _) in cache.items()], "runs": runs}


def worker(job):
    output, settings, periods, environment, method, identity = job
    archive = Archive(output / "raw")
    signature = {"settings": settings, "periods": periods, "environment": environment,
                 "method": method, "identity": identity}
    record, source = archive.stage(f"{environment}-{method}", signature,
                                   lambda: run_case(settings, periods, environment, method))
    print(environment, method, source, flush=True)
    return record["payload"]


def summarize(settings, runs):
    seen, realized, pairs, rows = {}, {}, [], []
    for case in runs:
        env, method = case["environment"], case["method"]
        if realized.setdefault(env, case["path_hash"]) != case["path_hash"]:
            raise ValueError("Paired methods received different realized trajectories")
        for mechanism, run in case["runs"].items():
            for record in run["phases"]:
                if record["phase"] == "pre":
                    key = (env, record["period"], "pre")
                    value = record["tree"]["tree_hash"]
                elif mechanism != "h41-full":
                    key = (env, record["period"], "conditioned")
                    value = (record["conditioned_tree_hash"], record["selected_id"])
                else:
                    key = (env, record["period"], "h41-full")
                    value = record["tree"]["tree_hash"]
                if seen.setdefault(key, value) != value:
                    raise ValueError("Paired methods received different planning information")
            rows.append({"environment": env, "method": method, "mechanism": mechanism, **run["metrics"]})
        for left, right in combinations(case["runs"], 2):
            a, b = [case["runs"][name]["metrics"] for name in (left, right)]
            pairs.append({"environment": env, "method": method, "left": left, "right": right,
                          "profit_difference": a["profit"] - b["profit"],
                          "post_seconds_difference": a["post_seconds"] - b["post_seconds"]})
    grouped = {(r["environment"], r["mechanism"], r["method"]): r for r in rows}
    between_methods = []
    for env, mechanism in sorted({(r["environment"], r["mechanism"]) for r in rows}):
        matched = [grouped[env, mechanism, method] for method in METHODS if (env, mechanism, method) in grouped]
        for a, b in combinations(matched, 2):
            between_methods.append({"environment": env, "mechanism": mechanism, "left": a["method"],
                                    "right": b["method"], "profit_difference": a["profit"] - b["profit"],
                                    "total_seconds_difference": a["time"]["total_seconds"] - b["time"]["total_seconds"]})
    horizon = settings["simulation_periods"]
    estimates = {name: horizon * fsum(r["time"]["total_seconds"] / len(r["rh_iterations"])
                                     for r in rows if r["mechanism"] == name)
                 for name in sorted({r["mechanism"] for r in rows})}
    return {"rows": rows, "paired_mechanisms": pairs, "paired_methods": between_methods,
            "estimated_worker_seconds_at_target_length": estimates}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--config", type=Path, default=CONFIG)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--pre-seconds", type=int, choices=(900, 1800))
    parser.add_argument("--thirty-periods", action="store_true", help="Run the longer pilot after opening validation")
    args = parser.parse_args()
    if not 1 <= args.workers <= 12:
        parser.error("--workers must be between 1 and 12")
    os.environ.update(THREADS)
    settings = read_json(args.config)
    if args.pre_seconds is not None:
        settings["pre_seconds"] = args.pre_seconds
    if settings["realized_seed"] == settings["planning_seed"]:
        parser.error("Use separate seed roots for planning and the realized shocks")
    periods = settings["simulation_periods"] if args.thirty_periods else settings["diagnostic_periods"]
    output = args.root or OUTPUT / f'{periods}p-{settings["pre_seconds"]}s'
    files = ("rh_h42/run_pilot.py", "rh_h41/run_pilot.py", "campaign/generate_instances.py",
             *(f"src/ato_pricing/{m}.py" for m in ("rh_subtree", "rh_fixed", "tree", "data", "uncertainty",
                                                  "baseline", "verify", "simulation", "ms_rh", "rel_eval",
                                                  "solution", "solve_context", "vector_rule")))
    identity = {"version": VERSION, "runtime": runtime_signature(),
                "sources": {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in files}}
    jobs = [(output, settings, periods, env, method, identity)
            for env in settings["environments"] for method in METHODS]
    started = perf_counter()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(worker, jobs))
    summary = summarize(settings, results)
    summary.update(identity=identity, settings=settings, periods=periods, workers=args.workers,
                   wall_seconds=perf_counter() - started)
    write(output / "summary.json", summary)
    print(f"{len(results)} paired method panels at N={periods}; results in {output}", flush=True)


if __name__ == "__main__":
    main()
