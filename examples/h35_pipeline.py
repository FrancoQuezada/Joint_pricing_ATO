"""Run, resume or replay the independently validated H3.5 experiment."""

from argparse import ArgumentParser
from dataclasses import asdict
from fcntl import LOCK_EX, LOCK_NB, flock
import os
from pathlib import Path
from time import perf_counter

from h35_common import Archive, CONFIG, FAMILIES, RESULTS, digest, load_cases, make_tree, safe_name, split_seeds, write_json
from h35_evaluation import evaluation_version, freeze, frozen_references, read_manifest, run_test, validation_stage
from h35_training import train_portfolio, training_quality, training_version, verified_portfolio


def run_identity(case, seed, policies):
    return digest({"case": case.name, "config": case.config, "instance": asdict(case.instance),
                   "process": asdict(case.process), "solver": asdict(case.solver),
                   "branching": case.branching, "seed": seed, "policies": list(policies),
                   "trainer": training_version(), "evaluator": evaluation_version()})


def run_directory(root, case, seed, identity):
    return root / "runs" / f"{case.name}-s{seed}-{identity[:16]}"


def _training_index(records, sources):
    rows = {}
    for name, record in records.items():
        p = record["payload"]
        rows[name] = {k: v for k, v in p.items() if k not in ("candidates", "details")}
        rows[name].update(artifact=record["signature_hash"], content_hash=record["content_hash"],
                          archive_source=sources[name], new_wall_seconds=p["wall_seconds"]
                          if sources[name] == "computed" else 0.0,
                          new_calls=len(p["calls"]) if sources[name] == "computed" else 0)
    return rows


def train_and_freeze(archive, case, seed, policies, identity, directory, *, train_only=False):
    seeds = split_seeds(case, seed)
    tree = make_tree(case, seeds)
    records, sources = train_portfolio(archive, case, tree, seeds, policies)
    directory.mkdir(parents=True, exist_ok=True)
    tree_data = asdict(tree)
    training = _training_index(records, sources)
    write_json(directory / "training.json", {"run_id": identity, "case": case.name, "training_seed": seed,
                                               "tree": tree_data, "tree_hash": digest(tree_data), "stages": training})
    if train_only:
        return None

    start = perf_counter()
    candidates, fits = verified_portfolio(case.instance, tree, records, policies)
    eligibility_seconds = perf_counter() - start
    selected, validation = validation_stage(archive, case, candidates, seeds["validation"], seeds["planning_validation"])
    write_json(directory / "validation.json.gz", validation)
    references = frozen_references(case, records, policies)
    quality_signature = {"run_id": identity, "tree_hash": digest(tree_data),
                         "selected_fits": {n: p["fit_hash"] for n, p in selected.items()},
                         "training_stages": {n: p["content_hash"] for n, p in records.items()}}
    quality, _ = archive.stage("quality", quality_signature,
                               lambda: training_quality(case, tree, records, fits, selected))
    manifest = {"run_id": identity, "case": case.name, "training_seed": seed, "seeds": seeds,
                "configuration_hash": digest(case.config), "instance": asdict(case.instance),
                "instance_hash": digest(asdict(case.instance)), "process": asdict(case.process),
                "tree_hash": digest(tree_data), "branching": case.branching, "training_stages": training,
                "validation_hash": digest(validation), "validation_panel_hash": validation["panel_hash"],
                "validation": {k: v for k, v in validation.items() if k not in ("panel", "families")},
                "selection_rules": {n: family["selection"] for n, family in validation["families"].items()},
                "validation_candidates": {n: [dict(row, validation_stage=validation["families"][n]["candidates"]
                                                   [row["id"]]["validation_stage"]) for row in rows]
                                          for n, rows in candidates.items()},
                "selected": selected, "references": references, "policies": list(policies),
                "catalog": [p.prices for p in case.instance.products], "solver": asdict(case.solver),
                "online": case.config["online"], "training_settings": case.config["training"],
                "validation_paths": case.config["validation_paths"], "test_paths": case.config["test_paths"],
                "eligibility_replay_seconds": eligibility_seconds, "confidence": case.config["confidence"],
                "training_quality": quality["payload"], "quality_stage_hash": quality["signature_hash"],
                "evaluation_version": evaluation_version(), "training_version": training_version()}
    return freeze(directory / "manifest.json", manifest)


def run_case(archive, case, seed, policies, *, mode="run", replay=None):
    identity = run_identity(case, seed, policies)
    directory = run_directory(archive.directory, case, seed, identity)
    directory.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        flock(descriptor, LOCK_EX | LOCK_NB)
        return _run_locked(archive, case, seed, policies, identity, directory, mode, replay)
    finally:
        os.close(descriptor)


def _run_locked(archive, case, seed, policies, identity, directory, mode, replay):
    manifest_path = directory / "manifest.json"
    print(f"{case.name} / {seed} / {identity[:12]}", flush=True)
    if mode == "train":
        train_and_freeze(archive, case, seed, policies, identity, directory, train_only=True)
        return directory
    if mode == "evaluate" or manifest_path.is_file():
        manifest = read_manifest(manifest_path)
        if manifest["run_id"] != identity:
            raise ValueError(f"{manifest_path}: run identifier changed")
    else:
        manifest = train_and_freeze(archive, case, seed, policies, identity, directory)

    # Nothing above this line samples or reads a test path.
    test = run_test(archive, case, manifest_path, identity, replay)
    if test["panel_hash"] == manifest["validation_panel_hash"]:
        raise ValueError("Validation and test streams unexpectedly coincide")
    label = "test" if replay is None else "test-" + safe_name(replay)
    write_json(directory / f"{label}.json.gz", test)
    print(f"    test verified: {sum(len(p['runs']) for p in test['policies'].values())}", flush=True)
    return directory


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=CONFIG)
    parser.add_argument("--results", type=Path, default=RESULTS)
    parser.add_argument("--reuse-from", type=Path, help="Import only compatible content-addressed stages")
    parser.add_argument("--case")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--family", choices=FAMILIES)
    parser.add_argument("--resume", action="store_true", help="Reuse complete stages (the default)")
    stage = parser.add_mutually_exclusive_group()
    stage.add_argument("--train-only", action="store_true")
    stage.add_argument("--evaluate-only", action="store_true")
    parser.add_argument("--replay-name", default="replay", help="Label for a test-only replay")
    args = parser.parse_args()
    cases = load_cases(args.config)
    if args.case is not None and args.case not in cases:
        parser.error("Unknown case")
    archive = Archive(args.results, args.reuse_from)
    mode = "train" if args.train_only else "evaluate" if args.evaluate_only else "run"
    for name, case in cases.items():
        if args.case and args.case != name:
            continue
        policies = (args.family,) if args.family else tuple(case.config["policies"])
        seeds = case.config["training_seeds"]
        if args.seed is not None:
            if args.seed not in seeds:
                parser.error("--seed must name a training seed in the configuration")
            seeds = [args.seed]
        for seed in seeds:
            run_case(archive, case, seed, policies, mode=mode,
                     replay=args.replay_name if mode == "evaluate" else None)


if __name__ == "__main__":
    main()
