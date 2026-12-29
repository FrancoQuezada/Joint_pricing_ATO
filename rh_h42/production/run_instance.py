"""Execute one isolated H4.2 instance and commit each verified realized period."""

from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict, replace
from math import fsum
import os
from time import perf_counter, time
import sys
import traceback

from production_common import (METHODS, checked, digest, directory, load_model, lock, make_run_header, manifest,
                               memory, parser, read_prefix, record_key, seal, THREADS, write)
from ato_pricing.baseline import SolveOptions
from ato_pricing.data import Receipt, Shock
from ato_pricing.rh_fixed import Protocol
from ato_pricing.rh_subtree import OperationalRecord, SubtreeRH
from ato_pricing.simulation import (PreState, PostState, PreAction, PeriodRecord, TrajectoryResult, simulate)
from ato_pricing.verify import verify_trajectory


def ledger(data):
    state = data["state"]
    before = state["before"]
    pre = PreState(**dict(before, history=tuple(Shock(**s) for s in before["history"]),
                          pending=tuple(Receipt(**r) for r in before["pending"])))
    action = PreAction(**{k: tuple(v) for k, v in state["action"].items()})
    after = PostState(**dict(state, before=pre, shock=Shock(**state["shock"]), action=action,
                            pending=tuple(Receipt(**r) for r in state["pending"])))
    return PeriodRecord(**dict(data, state=after, ending_inventory=tuple(data["ending_inventory"])))


def verify_prefix(instance, rows):
    if not rows:
        return None
    check = verify_trajectory(replace(instance, horizon=len(rows)),
                              TrajectoryResult(tuple(rows), fsum(r.profit for r in rows),
                                               rows[0].state.before.action_tolerance))
    if not check.passed:
        raise ValueError(f"Independent replay failed: {check.residuals}")
    previous = instance.initial_pipeline
    for row in rows:
        state = row.state.before
        expected = {}
        for receipt in previous:
            if receipt.period > state.period:
                key = (receipt.period, receipt.component)
                expected.setdefault(key, []).append(receipt.quantity)
        got = {(r.period, r.component): r.quantity for r in state.pending}
        if (len(got) != len(state.pending) or
                any(abs(fsum(expected.get(k, ())) - got.get(k, 0.)) > check.feasibility_tolerance
                    for k in expected.keys() | got.keys())):
            raise ValueError(f"Opening pipeline failed replay at period {state.period}")
        previous = row.state.pending
    return check


def rel_certificate(pre):
    attempts = {attempt.model: attempt for attempt in pre.attempts}
    lp = attempts.get("relaxation")
    projected = attempts.get("fixed-price-LP")
    upper = lp.verified_objective if lp and lp.report and lp.report.optimal else None
    value = projected.verified_objective if projected else None
    gap = None
    if upper is not None and value is not None:
        if value - upper > 1e-7 + 1e-9 * abs(upper):
            raise ValueError("Projected REL-EVAL plan exceeds the verified relaxed upper bound")
        gap = max(0., upper - value)
    return {"upper_bound": upper, "bound_source": "verified_relaxed_optimum" if upper is not None else None,
            "projected_value": value, "absolute_gap": gap,
            "relative_gap": gap / abs(upper) if gap is not None and upper else None,
            "relaxation_seconds": lp.report.wall_seconds if lp and lp.report else None,
            "fixed_price_lp_seconds": projected.report.wall_seconds if projected and projected.report else None}


def verify_tree_records(folder, task, signature, period, pre, post, original=None):
    if (pre["phase"] != "pre" or post["phase"] != "post" or pre["period"] != period or post["period"] != period
            or pre["window_end"] != post["window_end"] or pre["horizon"] != post["horizon"]
            or pre["tree"]["tree_hash"] != post["original_tree_hash"] or pre["tree"]["leaves"] != post["original_leaves"]):
        raise ValueError("Predecision and conditioned tree records disagree")
    path = folder / "trees" / f"period-{period:02d}.json.gz"
    key = record_key(signature, task, period=period)
    exogenous = {k: post[k] for k in ("original_tree_hash", "conditioned_tree_hash", "selected_id",
                                     "distance", "original_leaves", "conditioned_leaves")}
    if original is not None:
        if digest(original) != exogenous["original_tree_hash"]:
            raise ValueError("Archived tree differs from the predecision tree hash")
        seal(path, key, {"tree": original, "exogenous": exogenous})
    else:
        stored = checked(path, key)
        if stored["exogenous"] != exogenous or digest(stored["tree"]) != exogenous["original_tree_hash"]:
            raise ValueError("Checkpoint tree differs from the common tree")
    for attempt in post["attempts"]:
        report = attempt["report"]
        if report is not None and (attempt["cplex_problem_type"] != "LP" or report["binary_variables"]
                                   or report["integer_variables"] or attempt["quadratic_constraints"]
                                   or attempt["quadratic_objective"]):
            raise ValueError("Postdecision model is not a pure LP")


def run_method(folder, signature, task, method, data, cell, state, interrupt_after=None):
    cfg = data["settings"]
    panel = data["panels"][task["panel"]]
    if panel["path_hash"] != digest(panel["shocks"]):
        raise ValueError("Stored realized path is corrupt")
    path = tuple(Shock(**r) for r in panel["shocks"])
    instance, process = load_model(data, cell)
    saved, previous = read_prefix(folder, task, method, signature, instance.horizon)
    prefix = [ledger(r["ledger"]) for r in saved]
    verify_prefix(instance, prefix)
    for index, (entry, shock) in enumerate(zip(saved, path), 1):
        if prefix[index - 1].state.shock != shock or entry["path_hash"] != panel["path_hash"]:
            raise ValueError("Checkpoint belongs to another realized path")
        verify_tree_records(folder, task, signature, index, entry["pre"], entry["post"])

    protocol = Protocol(cfg["horizon"], instance.horizon, cell["leaves"], cfg["pre_seconds"],
                        implementation_periods=cfg["implementation_periods"], pre_branching=cell["branching"])
    policy = SubtreeRH(method, protocol, process, panel["planning_seed"],
                       SolveOptions(threads=1, mip_gap=cfg["mip_gap"], random_seed=cfg["random_seed"]),
                       lp_seconds=cfg["post_seconds"], distance_weights=cfg["distance_weights"])

    observed_seconds = fsum(x["iteration_seconds"] for x in saved)

    def update(status):
        state["methods"][method] = {"status": status, "periods": len(prefix), "updated": time(),
                                    "observed_seconds": observed_seconds}
        state.update(current_method=method, current_period=len(prefix) + 1, **memory(os.getpid()))
        write(folder / "state.json", state)

    def commit(row):
        nonlocal previous, observed_seconds
        prefix.append(row)
        started = perf_counter()
        check = verify_prefix(instance, prefix)
        ledger_seconds = perf_counter() - started
        pre, post = policy.log[-2:]
        t = row.state.before.period
        if (not isinstance(post, OperationalRecord) or pre.tree.leaves != cell["leaves"]
                or post.conditioned_leaves != cell["post_leaves"] or pre.horizon != cfg["horizon"]
                or post.horizon != cfg["horizon"] or post.window_end != t + cfg["horizon"] - 1
                or pre.budget_seconds != cfg["pre_seconds"] or post.budget_seconds != cfg["post_seconds"]):
            raise ValueError("Period violates the signed H4.2 protocol")
        pre_data, post_data = asdict(pre), asdict(post)
        verify_tree_records(folder, task, signature, t, pre_data, post_data, asdict(policy.saved.tree))
        payload = {"ledger": asdict(row), "pre": pre_data, "post": post_data,
                   "path_hash": panel["path_hash"], "verification": check.residuals,
                   "rel_eval": rel_certificate(pre) if method == "REL-EVAL-RH" else None,
                   "memory": memory(os.getpid()), "committed_at": time(),
                   "ledger_verification_seconds": ledger_seconds,
                   "iteration_seconds": pre.total_seconds + post.total_seconds + ledger_seconds}
        seal(folder / method / f"period-{t:02d}.json.gz",
             record_key(signature, task, method, t, previous), payload)
        previous = digest(payload)
        observed_seconds += payload["iteration_seconds"]
        update("running")
        if t == interrupt_after:
            raise InterruptedError(f"Technical smoke interruption after committing {method}/{t}")

    final = folder / method / "complete.json"
    if final.exists():
        complete = checked(final, record_key(signature, task, method, previous=previous))
        if len(prefix) != instance.horizon or complete != {"periods": len(prefix), "last_hash": previous}:
            raise ValueError("Commit marker and checkpoints disagree")
        update("completed")
        return
    update("running")
    simulate(instance, path, policy, committed=tuple(prefix), on_period=commit)
    seal(final, record_key(signature, task, method, previous=previous), {"periods": len(prefix), "last_hash": previous})
    update("completed")


def run(root, task, data, signature, interrupt_after=None):
    folder = directory(root, task)
    status = folder / "state.json"
    state = {"started": time(), "pid": os.getpid(), "status": "running", "methods": {}}
    if status.exists():
        from production_common import read_json
        old = read_json(status)
        state["methods"] = old["methods"]
        state["started"] = old["started"]
    write(status, state)
    cell = next(cell for cell in data["settings"]["cells"] if cell["id"] == task["cell"])
    errors = 0
    for method in METHODS:
        try:
            run_method(folder, signature, task, method, data, cell, state, interrupt_after)
        except Exception as exc:
            message = traceback.format_exc()
            print(message, flush=True)
            errors += 1
            old = state["methods"].get(method, {})
            state["methods"][method] = dict(old, status="failed", updated=time(), error=str(exc), traceback=message)
            write(status, state)
            if interrupt_after is not None:
                break
    state.update(status="failed" if errors else "completed", ended=time(), **memory(os.getpid()))
    write(status, state)
    return int(bool(errors))


def main():
    cli = parser(__doc__)
    cli.add_argument("instance")
    cli.add_argument("--interrupt-after", type=int, help="Technical smoke test only")
    args = cli.parse_args()
    os.environ.update(THREADS)
    root = args.root.resolve()
    data = manifest(root)
    task = next((r for r in data["instances"] if r["id"] == args.instance), None)
    if task is None:
        cli.error("Instance not in signed manifest")
    if args.interrupt_after is not None and data["kind"] != "smoke":
        cli.error("Interruption injection requires a smoke manifest")
    folder = directory(root, task)
    try:
        with lock(folder), (folder / "run.log").open("a", buffering=1) as log:
            with redirect_stdout(log), redirect_stderr(log):
                launch_error = folder / "launch-error.json"
                try:
                    signature = make_run_header(root, data)
                except (ImportError, OSError, ValueError) as exc:
                    write(launch_error, {"error": str(exc), "at": time()})
                    print(traceback.format_exc(), flush=True)
                    return 1
                launch_error.unlink(missing_ok=True)
                return run(root, task, data, signature, args.interrupt_after)
    except BlockingIOError:
        print(f"{task['id']} is already running", file=sys.stderr)
        return 75


if __name__ == "__main__":
    raise SystemExit(main())
