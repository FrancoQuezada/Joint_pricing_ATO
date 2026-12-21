"""Train one shared set of continuous scalar models for each W4 tree."""

from argparse import ArgumentParser
from dataclasses import asdict, replace
from pathlib import Path

from ato_pricing.scalar_ldr import _fit, check_price_interval, train_ao, train_free_scalar, train_qp
from ato_pricing.sd_scalar_ldr import OPERATIONAL_BLOCKS, train_sd_scalar
from h341_common import DESIGN, RESULTS, read_json, select, setup, timed, training_tree, verified, write_json

FREE_QP = "S-FREE-QP"
FREE_UB = "S-FREE-UB"
E = "E-LDR-S"
SD = "SD-LDR-S"


def run_scalar(instance, tree, options, settings):
    continuous = check_price_interval(instance, tree)
    block = replace(options, time_limit=settings["block_seconds"])
    models, timing, archived = {}, {}, {}
    candidates = []
    if continuous.compatible:
        for name, method, train in ((FREE_QP, "QP", train_free_scalar), (FREE_UB, "UB", train_free_scalar),
                                     *((E + "-" + method, method, train_qp) for method in ("QP", "LB", "UB"))):
            fit, wall = timed(train, instance, tree, method, options)
            models[name] = (name, fit)
            if train is train_qp:
                candidates.append((name, fit))
            timing[name] = (wall, [fit.solution.report], 0, 0, ())
            print(f"  {name}: {fit.solution.report.status}", flush=True)

    ao, wall = timed(train_ao, instance, tree, block, max_iterations=settings["exogenous_scalar_iterations"])
    name, fit = select([(r.initialization, r.best) for r in ao], lambda f: f.real_profit)
    models[E + "-AO"] = (name, fit)
    candidates.append((E + "-AO", fit))
    timing[E + "-AO"] = (wall, [r.initial.solution.report for r in ao]
                        + [s.block.solution.report for r in ao for s in r.steps],
                        sum(len({s.iteration for s in r.steps}) for r in ao), len(ao) - 1,
                        tuple(r.stop_reason for r in ao))
    archived["E-AO"] = ao
    seed_name, seed = select(candidates, lambda f: f.real_profit)
    if seed is None:
        raise RuntimeError("The scalar exogenous fits did not yield a verified starting solution")
    reopt, reopt_wall = timed(_fit, instance, tree, block, "operation",
                             rule=seed.rule, fixed_prices=seed.prices)
    if verified(reopt):
        candidates.append(("reoptimized-" + seed_name, reopt))
    models[E] = select(candidates, lambda f: f.real_profit)
    timing[E] = (sum(timing[n][0] for n, _ in candidates if n in timing) + reopt_wall,
                 [r for n, _ in candidates if n in timing for r in timing[n][1]] + [reopt.solution.report],
                 timing[E + "-AO"][2], timing[E + "-AO"][3], timing[E + "-AO"][4])
    archived["E-reoptimized"] = reopt

    initial = reopt if verified(reopt) else seed
    sd, sd_wall = timed(train_sd_scalar, instance, tree, initial, block,
                        max_iterations=settings["state_scalar_iterations"])
    zero = sd.initializations[0].fit
    recoveries = [r.fit.solution.report for r in sd.initializations[1:]]
    eligible = [("gamma-zero-reference", zero)]
    for method in OPERATIONAL_BLOCKS:
        runs = [r for r in sd.runs if r.method == method]
        name = f"{SD}-{method}"
        choices = [("gamma-zero-reference", zero),
                   *((r.initialization, r.best) for r in runs)]
        if all(r.stop_reason in ("inapplicable_clipped_demand", "invalid_initialization") for r in runs):
            models[name] = (None, None)
        else:
            models[name] = select(choices, lambda f: f.real_profit)
        eligible.extend((f"{method}/{key}", fit) for key, fit in choices[1:])
        calls = [b.fit.solution.report for r in runs for iteration in r.iterations
                 for b in (*iteration.operational, iteration.pricing)]
        timing[name] = (sum(r.wall_seconds for r in runs), calls,
                        sum(len(r.iterations) for r in runs), len(runs) - 1, tuple(r.stop_reason for r in runs))
    eligible.extend((f"recovery/{r.name}", r.fit) for r in sd.initializations[1:])
    models[SD] = select(eligible, lambda f: f.real_profit)
    timing[SD] = (sd_wall, recoveries + [r for m in OPERATIONAL_BLOCKS for r in timing[f"{SD}-{m}"][1]],
                  sum(timing[f"{SD}-{m}"][2] for m in OPERATIONAL_BLOCKS),
                  sum(timing[f"{SD}-{m}"][3] for m in OPERATIONAL_BLOCKS),
                  tuple(r.stop_reason for r in sd.runs))
    archived["SD"] = sd
    return {"interval": asdict(continuous), "models": {
                name: {"source": source, "fit": asdict(fit) if fit is not None else None}
                for name, (source, fit) in models.items()},
            "timing": {name: {"method_seconds": wall, "solves": list(map(asdict, calls)),
                              "iterations": iterations, "restarts": restarts, "stops": stops}
                       for name, (wall, calls, iterations, restarts, stops) in timing.items()},
            "candidates": {name: ([asdict(x) for x in value] if isinstance(value, tuple) else asdict(value))
                           for name, value in archived.items()}}


def method_signature(base, tree, settings, options):
    # Round-trip converts tuples to JSON arrays for an exact comparison on reload.
    import json
    return json.loads(json.dumps({"base": base, "tree": asdict(tree), "training": settings, "solver": asdict(options)}))


def prepare(path, base, instance, tree, settings, options):
    key = method_signature(base, tree, settings, options)
    if path.is_file():
        payload = read_json(path)
        if payload["signature"] != key:
            raise ValueError(f"{path}: scalar archive belongs to another experimental design")
        return payload
    payload = run_scalar(instance, tree, options, settings)
    payload["signature"] = key
    write_json(path, payload)
    return payload


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DESIGN)
    parser.add_argument("--results", type=Path, default=RESULTS)
    parser.add_argument("--tree", choices=("B16", "B81", "B128"), default="B16")
    args = parser.parse_args()
    design, base, instance, process, seeds, options = setup(args.config)
    tree = training_tree(instance, process, seeds, design["training_trees"][args.tree])
    args.results.mkdir(parents=True, exist_ok=True)
    prepare(args.results / f"scalar-{args.tree}.json.gz", base, instance, tree, design["training"], options)


if __name__ == "__main__":
    main()
