"""Schedule up to 12 isolated processes, one per signed simulation instance."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import fcntl
import subprocess
import sys

from production_common import SCRIPT_DIR, directory, environment, manifest, parser, read_json, select


def launch(root, task, scheduler_fd):
    invocation = [sys.executable, "-u", str(SCRIPT_DIR / "run_instance.py"), task["id"], "--root", str(root)]
    # Children keep the launch lease if the scheduler dies before they finish.
    return subprocess.run(invocation, env=environment(), pass_fds=(scheduler_fd,)).returncode


def main():
    cli = parser(__doc__)
    cli.add_argument("--workers", type=int)
    cli.add_argument("--cell")
    cli.add_argument("--replica", type=int)
    cli.add_argument("--dry-run", action="store_true")
    args = cli.parse_args()
    root = args.root.resolve()
    data = manifest(root)
    workers = data["settings"]["workers"] if args.workers is None else args.workers
    if not 1 <= workers <= 12:
        cli.error("--workers must be between 1 and 12")
    rows = select(data, args.cell, args.replica)
    if not rows:
        cli.error("No instances match the requested filters")
    print(f"{data['kind']}: {len(rows)} instances | {workers} workers", flush=True)
    for task in rows:
        state = directory(root, task) / "state.json"
        status = read_json(state)["status"] if state.exists() else "pending"
        if args.dry_run:
            print(task["id"], status, ", ".join(task["executions"].values()))
    if args.dry_run:
        return 0
    with (root / ".scheduler.lock").open("a") as scheduler:
        try:
            fcntl.flock(scheduler, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("A scheduler or its workers already hold the campaign lock", file=sys.stderr)
            return 75
        failed = []
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {executor.submit(launch, root, row, scheduler.fileno()): row for row in rows}
            for future in as_completed(futures):
                task = futures[future]
                code = future.result()
                if code:
                    failed.append(task["id"])
                status = "completed" if not code else f"exit {code}"
                print(task["id"], status, directory(root, task) / "run.log", flush=True)
        from rh_h42.production.consolidate_results import consolidate

        tables = consolidate(root, root / "analysis")
        print(f"{len(tables['trajectories'])} complete executions consolidated in {root / 'analysis'}", flush=True)
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
