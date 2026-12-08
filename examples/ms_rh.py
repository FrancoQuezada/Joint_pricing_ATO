"""Small MS-RH integrity exercise on independently drawn realized paths."""

from argparse import ArgumentParser
from contextlib import redirect_stdout
from dataclasses import asdict
import json
from pathlib import Path
import sys

from ato_pricing.ms_rh import MSRollingHorizon
from ato_pricing.simulation import ACTION_TOLERANCE, simulate
from ato_pricing.uncertainty import ShockStreams, sample_path
from ato_pricing.verify import verify_trajectory
from minimal import DEFAULT_CONFIG, load_setup


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--paths", type=int, default=3)
    parser.add_argument("--action-tolerance", type=float, default=ACTION_TOLERANCE)
    args = parser.parse_args()
    if args.paths < 1:
        parser.error("--paths must be positive")
    config, instance, process, seeds, options = load_setup(args.config)
    test_streams = ShockStreams(seeds.test)
    runs = []
    for _ in range(args.paths):
        path = sample_path(process, instance.horizon, test_streams)
        policy = MSRollingHorizon(process=process, branching=tuple(config["branching"]),
                                 planning_seed=seeds.planning, options=options)
        # Keep any diagnostics printed by the local solver out of the JSON stream.
        with redirect_stdout(sys.stderr):
            result = simulate(instance, path, policy, tolerance=args.action_tolerance)
        runs.append({
            "simulation": asdict(result),
            "planning": [asdict(record) for record in policy.planning_log],
            "verification": asdict(verify_trajectory(instance, result)),
        })
    print(json.dumps({"config": config, "runs": runs}, indent=2, allow_nan=False))
    return 0 if all(run["verification"]["passed"] for run in runs) else 1


if __name__ == "__main__":
    raise SystemExit(main())
