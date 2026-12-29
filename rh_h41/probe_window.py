"""Measure harder S4-B256 windows at two diagnostic phase budgets."""

import argparse
from dataclasses import asdict
import os

from run_pilot import CONFIG, OUTPUT, THREADS, model_inputs, read_json, write
from ato_pricing.rh_fixed import FixedRH, METHODS, Protocol, digest
from ato_pricing.simulation import PreState
from ato_pricing.uncertainty import indexed_seed


def probe(settings, seconds):
    cell = {"system": "S4", "environment": "U11", "simulation_periods": 30}
    instance, process = model_inputs(settings, cell)
    opening = instance.initial_inventory
    before = PreState(1, opening, (0.0,) * len(opening), opening, (), (), 1e-7)
    seed = indexed_seed(settings["planning_seed"], "S4", "U11", 1, 1)
    records = []
    for method in METHODS:
        policy = FixedRH(method, Protocol(8, 30, 256, seconds), process, seed)
        action = policy.pre_decision(instance, before)
        records.append({"method": method, "action": asdict(action), **asdict(policy.log[0])})
    if len({r["tree"]["tree_hash"] for r in records}) != 1:
        raise ValueError("The opening-window trees differ")
    return {"role": "opening_predecision_only", "system": "S4", "environment": "U11",
            "parameters": asdict(instance), "records": records, "inputs": digest(asdict(process))}


if __name__ == "__main__":
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    settings = read_json(CONFIG)
    levels = settings["provisional_grid"]["phase_seconds"]
    parser.add_argument("--phase-seconds", type=int, choices=levels, default=levels[0])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    os.environ.update(THREADS)
    output = args.output or OUTPUT / f"{args.phase_seconds}s" / "probe.json"
    write(output, probe(settings, args.phase_seconds))
