"""Report campaign progress, current memory and method/cell-specific ETA."""

from collections import Counter
from datetime import timedelta
import json
from time import time

from estimate import estimate
from production_common import METHODS, directory, locked, manifest, memory, parser, read_json, select


def progress(root, data, tasks, workers):
    now = time()
    n = data["settings"]["simulation_periods"]
    fallback = {(r["cell"], r["method"]): r["projected_pre_seconds_per_period"] + r["projected_post_seconds_per_period"]
                for r in estimate(data["settings"], workers)["rows"] if r["scenario"] == "central"}
    sample_seconds, instances, groups, stages = Counter(), [], Counter(), Counter()
    for task in tasks:
        folder = directory(root, task)
        state_file = folder / "state.json"
        state = read_json(state_file) if state_file.exists() else {}
        active = locked(folder)
        status = "running" if active else state.get("status", "pending")
        launch_error_path = folder / "launch-error.json"
        launch_error = read_json(launch_error_path)["error"] if launch_error_path.exists() else None
        if not active and (status == "running" or launch_error):
            status = "failed"
        methods = {}
        for method in METHODS:
            paths = sorted((folder / method).glob("period-*.json.gz"))
            done = len(paths)
            info = state.get("methods", {}).get(method, {})
            method_state = info.get("status", "pending")
            if done == n and (folder / method / "complete.json").exists():
                method_state = "completed"
            elif method_state == "running" and not active:
                method_state = "interrupted"
            counted = info.get("periods", 0)
            if counted <= done and "observed_seconds" in info:
                sample_seconds[task["cell"], method] += info["observed_seconds"]
                paths = paths[counted:]
            for path in paths:
                sample_seconds[task["cell"], method] += read_json(path)["payload"]["iteration_seconds"]
            methods[method] = {"completed_periods": done, "status": method_state}
            groups[task["cell"], method] += done
            stages[method, method_state] += 1
        pid = state.get("pid") if active else None
        instances.append({"id": task["id"], "cell": task["cell"], "status": status, "methods": methods,
                          "launch_error": launch_error, "pid": pid, "started": state.get("started"), "ended": state.get("ended"),
                          "memory": memory(pid) if pid else {"rss_kib": None, "peak_rss_kib": state.get("peak_rss_kib")}})
    remaining, active_work, pending_work = {}, [], []
    for group, projected in fallback.items():
        remaining[group] = sample_seconds[group] / groups[group] if groups[group] else projected
    for instance in instances:
        seconds = sum((n - row["completed_periods"]) * remaining[instance["cell"], method]
                      for method, row in instance["methods"].items())
        instance["remaining_worker_seconds"] = seconds
        (active_work if instance["pid"] else pending_work).append(seconds)
    # Approximate the remaining queue by greedily assigning trajectory-sized jobs.
    loads = active_work + [0.] * max(0, workers - len(active_work))
    for duration in pending_work:
        index = min(range(len(loads)), key=loads.__getitem__)
        loads[index] += duration
    starts = [r["started"] for r in instances if r["started"] is not None]
    ends = [r["ended"] or now for r in instances if r["started"] is not None]
    return {"instances": instances, "status_counts": dict(Counter(r["status"] for r in instances)),
            "methods_by_status": [{"method": method, "status": status, "runs": count}
                                  for (method, status), count in sorted(stages.items())],
            "groups": [{"cell": c, "method": m, "completed_periods": count,
                        "observed_seconds_per_period": remaining[c, m] if count else None,
                        "eta_seconds_per_period": remaining[c, m], "estimated_from": "campaign" if count else "pilot"}
                       for (c, m), count in sorted(groups.items())],
            "completed_periods": sum(groups.values()), "target_periods": len(tasks) * n * len(METHODS),
            "elapsed_seconds": max(ends) - min(starts) if starts else 0.,
            "eta_seconds": max(loads, default=0.)}


def main():
    cli = parser(__doc__)
    cli.add_argument("--workers", type=int)
    cli.add_argument("--cell")
    cli.add_argument("--replica", type=int)
    cli.add_argument("--json", action="store_true")
    args = cli.parse_args()
    data = manifest(args.root)
    workers = data["settings"]["workers"] if args.workers is None else args.workers
    if not 1 <= workers <= 12:
        cli.error("--workers must be between 1 and 12")
    view = progress(args.root, data, select(data, args.cell, args.replica), workers)
    if args.json:
        print(json.dumps(view, indent=2))
        return
    print(" | ".join(f"{key} {view['status_counts'].get(key, 0)}" for key in
                     ("completed", "running", "pending", "failed")))
    print(f"RH periods {view['completed_periods']}/{view['target_periods']} | elapsed "
          f"{timedelta(seconds=int(view['elapsed_seconds']))} | ETA {timedelta(seconds=int(view['eta_seconds']))}")
    for row in view["groups"]:
        print(row["cell"], row["method"], row["completed_periods"], "periods",
              f"{row['eta_seconds_per_period']:.2f} s/period ({row['estimated_from']})")
    for row in view["methods_by_status"]:
        print(row["method"], row["status"], row["runs"], "runs")
    for r in view["instances"]:
        if r["status"] in ("running", "failed"):
            print(r["id"], r["status"], r["memory"], r["launch_error"] or "", args.root / "runs" / r["id"] / "run.log")


if __name__ == "__main__":
    main()
