"""Read each instance's independent status and print failure details."""

import argparse
from collections import Counter
import fcntl
from pathlib import Path

from common import DEFAULT, METHODS, OOS, selected
from run_campaign import launch_state, phases, state


def active(directory):
    lock_path = directory / ".lock"
    if not lock_path.exists():
        return False
    with lock_path.open() as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT)
    parser.add_argument("--case")
    parser.add_argument("--replica", type=int)
    parser.add_argument("--phase", choices=("all", "is", "validation", "oos"), default="all")
    parser.add_argument("--method", choices=(*METHODS, *OOS.values()))
    args = parser.parse_args()
    method = {value: key for key, value in OOS.items()}.get(args.method, args.method)
    counts = Counter()
    for row in selected(args.root, args.case, args.replica):
        directory = args.root / "instances" / row["id"]
        last = launch_state(directory, args.phase, method)
        if last and last["returncode"] and state(directory, phases(args.phase)[0], method)["status"] == "pending":
            print(row["id"], "launcher failed", last["returncode"], directory / "run.log")
        for phase in phases(args.phase):
            result = state(directory, phase, method)
            status = result["status"]
            if status == "running" and not active(directory):
                status = "interrupted"
            counts[phase, status] += 1
            if status in ("failed", "interrupted"):
                print(row["id"], phase, status, result.get("error", ""), directory / "run.log")
    for (phase, status), count in sorted(counts.items()):
        print(phase, status, count)


if __name__ == "__main__":
    main()
