"""Generate verified campaign inputs and sampled paths without calling CPLEX."""

import copy
from dataclasses import asdict
from math import prod
from pathlib import Path

from production_common import CONFIG, DEFAULT, METHODS, VERSION, digest, manifest, parser, read_json, seal
from campaign.generate_instances import parameters
from ato_pricing.rh_fixed import Protocol
from ato_pricing.uncertainty import IIDProcess, ShockStreams, indexed_seed, sample_path


def build(settings, smoke=False):
    cfg = copy.deepcopy(settings)
    if smoke:
        cfg.update(horizon=3, simulation_periods=3, replicas=2, workers=2, early_late_periods=1)
        for cell, branching in zip(cfg["cells"], ((2, 1, 1), (2, 2, 1), (4, 2, 1)) * 2, strict=True):
            cell.update(branching=branching, leaves=prod(branching), post_leaves=prod(branching[1:]))
    elif (cfg["system"], cfg["catalog"], cfg["horizon"], cfg["simulation_periods"],
          cfg["implementation_periods"], cfg["replicas"]) != ("S4", 10, 8, 30, 1, 10):
        raise ValueError("Production requires S4, K10, H8, N30, W1 and ten replicas")
    ids = {c["id"] for c in cfg["cells"]}
    expected = {f"C{i:02d}": (leaves, env)
                for i, (env, leaves) in enumerate(((env, leaves) for env in ("U00", "U11")
                                                   for leaves in (128, 256, 512)), 1)}
    if not smoke and {c["id"]: (c["leaves"], c["environment"]) for c in cfg["cells"]} != expected:
        raise ValueError("Production requires the six specified configurations")
    if len(ids) != len(cfg["cells"]) or cfg["realized_seed_root"] == cfg["planning_seed_root"]:
        raise ValueError("Use distinct cells and independent seed roots")
    if cfg["pre_seconds"] not in (900, 1800) or cfg["post_seconds"] != cfg["pre_seconds"]:
        raise ValueError("Use the common 900 or 1800 second phase budgets")
    laws, panels, instances = {}, {}, []
    physical = None
    for cell in cfg["cells"]:
        branch = tuple(cell["branching"])
        if not smoke:
            h4_branches = {128: (2,)*7 + (1,), 256: (2,)*8, 512: (4,) + (2,)*7}
            if branch != h4_branches[cell["leaves"]]:
                raise ValueError(f"Invalid H4 production branching in {cell['id']}")
        Protocol(cfg["horizon"], cfg["simulation_periods"], cell["leaves"], cfg["pre_seconds"],
                 implementation_periods=cfg["implementation_periods"], pre_branching=branch)
        if prod(branch[1:]) != cell["post_leaves"]:
            raise ValueError(f"Invalid conditional leaf count in {cell['id']}")
        env = cell["environment"]
        source, law = parameters(cfg["system"], cfg["catalog"], env)
        if physical is not None and physical != source:
            raise ValueError("S4 physical data differ between experimental cells")
        physical = source
        laws[env] = law
        process = IIDProcess(**law)
        for replica in range(1, cfg["replicas"] + 1):
            panel = f"{env}-R{replica:02d}"
            if panel not in panels:
                realized = indexed_seed(cfg["realized_seed_root"], VERSION, smoke, replica)
                planning = indexed_seed(cfg["planning_seed_root"], VERSION, smoke, replica)
                shocks = [asdict(x) for x in sample_path(process, cfg["simulation_periods"], ShockStreams(realized))]
                panels[panel] = {"realized_seed": realized, "planning_seed": planning,
                                 "shocks": shocks, "path_hash": digest(shocks)}
            identifier = f"{cell['id']}-R{replica:02d}"
            instances.append({"id": identifier, "cell": cell["id"], "replica": replica, "panel": panel,
                              "executions": {method: f"{identifier}-{method}" for method in METHODS}})
    return {"settings": cfg, "physical": physical, "laws": laws, "panels": panels, "instances": instances,
            "kind": "smoke" if smoke else "production"}


def generate(root, cfg, smoke=False):
    data = build(cfg, smoke)
    seal(root / "instances.json", {"version": VERSION, "inputs": digest(data)}, data)
    return manifest(root)


def main():
    cli = parser(__doc__)
    cli.add_argument("--config", type=Path, default=CONFIG)
    cli.add_argument("--phase-seconds", type=int, choices=(900, 1800), default=900)
    cli.add_argument("--smoke", action="store_true")
    args = cli.parse_args()
    if args.root.resolve() == DEFAULT and (args.smoke or args.phase_seconds != 900):
        cli.error("Use a separate --root for smoke or the alternative budget")
    options = dict(read_json(args.config), pre_seconds=args.phase_seconds, post_seconds=args.phase_seconds)
    data = generate(args.root.resolve(), options, args.smoke)
    rows = data["instances"]
    print(f"{data['kind']}: {len(rows)} instances, {sum(len(r['executions']) for r in rows)} executions; {args.root}")


if __name__ == "__main__":
    main()
