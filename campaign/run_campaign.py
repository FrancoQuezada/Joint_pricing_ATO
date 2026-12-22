"""Schedule independent instance processes with a single solver thread each."""

import argparse
import fcntl
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import subprocess
import sys
from time import time

from common import DEFAULT, METHODS, OOS, environment, read_json, selected, write


def phases(phase):
    return ("is", "validation", "oos") if phase == "all" else (phase,)


def label(step, method):
    return f"{step}-{method or 'all'}"


def state(directory, step, method):
    path = directory / "state" / (label(step, method) + ".json")
    return read_json(path) if path.exists() else {"status": "pending"}


def launch_state(directory, phase, method):
    path = directory / "state" / ("launcher-" + label(phase, method) + ".json")
    return read_json(path) if path.exists() else None


def retryable(row):
    # A worker killed without a final write leaves a running marker. The
    # per-instance lock prevents reentry if the original worker is still alive.
    return row["status"] in ("failed", "running")


def invoke(root, row, phase, method, reuse):
    directory = root / "instances" / row["id"]
    invocation = [sys.executable, "-u", str(Path(__file__).with_name("run_instance.py")), row["id"],
                  "--root", str(root), "--phase", phase]
    if method:
        invocation += ["--method", method]
    if not reuse:
        invocation += ["--no-scalar-reuse"]
    with (directory / "run.log").open("a") as log:
        try:
            fcntl.flock(log, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 75
        log.write(f"\n{time():.6f} {label(phase, method)}\n")
        log.flush()
        started = time()
        code = subprocess.run(invocation, env=environment(), stdout=log, stderr=subprocess.STDOUT).returncode
        write(directory / "state" / ("launcher-" + label(phase, method) + ".json"),
              {"returncode": code, "started": started, "finished": time()})
        return code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--phase", choices=("all", "is", "validation", "oos"), default="all")
    parser.add_argument("--case")
    parser.add_argument("--replica", type=int)
    parser.add_argument("--method", choices=(*METHODS, *OOS.values()))
    parser.add_argument("--retry-failed", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-scalar-reuse", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.workers <= 12:
        parser.error("--workers must be between 1 and 12")
    args.method = {value: key for key, value in OOS.items()}.get(args.method, args.method)
    root = args.root.resolve()
    rows = selected(root, args.case, args.replica)
    if not rows:
        parser.error("No instances match these filters")
    if args.retry_failed:
        def needs_retry(row):
            directory = root / "instances" / row["id"]
            steps = phases(args.phase)
            if any(retryable(state(directory, p, args.method)) for p in steps):
                return True
            last = launch_state(directory, args.phase, args.method)
            return bool(last and last["returncode"] and state(directory, steps[0], args.method)["status"] == "pending")
        rows = [row for row in rows if needs_retry(row)]
    print(f"{len(rows)} instances | phase={args.phase} | method={args.method or 'all'} | workers={args.workers}")
    if args.dry_run:
        for row in rows:
            print(row["id"])
        return 0
    failed = []
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {executor.submit(invoke, root, row, args.phase, args.method, not args.no_scalar_reuse): row["id"]
                   for row in rows}
        for future in as_completed(futures):
            instance = futures[future]
            code = future.result()
            print(f"{instance} {'OK' if code == 0 else f'FAILED ({code})'}", flush=True)
            if code:
                failed.append(instance)
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
