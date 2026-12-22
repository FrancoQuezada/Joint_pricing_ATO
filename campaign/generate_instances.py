"""Materialize deterministic, signed inputs without invoking CPLEX."""

import argparse
from collections import Counter
from dataclasses import asdict
from math import erf, exp, fsum, pi, prod, sqrt

from common import DEFAULT, METHODS, OOS, REFERENCES, ROOT, digest, read_json, seal
from ato_pricing.data import Instance, Product, Receipt
from ato_pricing.scalar_ldr import check_price_interval
from ato_pricing.uncertainty import IIDProcess, indexed_seed
from h35_common import Case, make_tree, split_seeds
from ato_pricing.baseline import SolveOptions

CONFIG = ROOT / "configs/h4_campaign.json"
HORIZONS = dict(S1=4, S2=4, S3=6, S4=8, S5=8)
LEGACY_BOM = [[1,1,0,0], [2,1,1,0], [1,1,1,0], [0,0,1,0], [0,0,0,1]]
COSTS = [15, 15, 10, 20, 15]


def design():
    cells = {}
    def add(panel, systems, leaves, prices, environments):
        for system in systems:
            for n in leaves:
                for k in prices:
                    for uncertainty in environments:
                        cells.setdefault((system, n, k, uncertainty), []).append(panel)
    add("A1", ["S4"], [128, 256, 512, 1024], [10], ["U00"])
    add("A2", ["S4"], [256], [2, 5, 10, 20], ["U00"])
    add("A3", HORIZONS, [256], [10], ["U00"])
    add("B1", ["S1", "S4", "S5"], [256], [10], ["U00", "U10", "U01", "U11"])
    for (system, leaves, prices, uncertainty), panels in sorted(cells.items()):
        if "A1" in panels:
            panels.append("B2")
        if system == "S4" and leaves == 256 and prices == 10 and uncertainty in ("U00", "U11"):
            panels.append("B3")
        yield system, leaves, prices, uncertainty, panels


def online_branching(horizon, cap):
    power = cap.bit_length() - 1
    if 2 ** power != cap:
        raise ValueError("Online scenario cap must be a power of two")
    quotient, remainder = divmod(power, horizon)
    return [2 ** (quotient + (t < remainder)) for t in range(horizon)]


def parameters(system, catalog, uncertainty):
    if system == "S1":
        physical = read_json(ROOT / "configs/vector_ldr_w.json")["instance"]
    else:
        bom = LEGACY_BOM
        copies = 1 if system != "S5" else 2
        if copies == 2:
            bom = [row + [0] * 4 for row in bom] + [[0] * 4 + row for row in bom]
        physical = {"horizon": HORIZONS[system], "bom": bom,
                    "products": [{"a": 50, "b": .8, "prices": [5, 50]} for _ in range(4 * copies)],
                    "purchase_cost": COSTS * copies, "holding_cost": [.15 * c for c in COSTS] * copies,
                    "initial_inventory": [10 * sum(row) for row in bom], "initial_pipeline": []}
    high_demand, high_lead = (digit == "1" for digit in uncertainty[1:])
    width = .2 if high_demand else .1
    leads = [(1, .875), (3, .125)] if high_lead else [(1, .75), (2, .25)]
    deltas = []
    for product in physical["products"]:
        lo, hi = product["prices"]
        deltas.append((0, (1 if high_demand else .5) * (product["a"] - product["b"] * (lo + hi) / 2) / 3))
        product["prices"] = [lo + (hi - lo) * i / (catalog - 1) for i in range(catalog)]
    return physical, {"epsilon_bounds": [1 - width, 1 + width], "delta_parameters": deltas,
                      "lead_distributions": [leads] * len(physical["bom"])}


def moments(physical, law):
    from numpy.polynomial.legendre import leggauss

    abscissa, weights = leggauss(32)
    lo, hi = law["epsilon_bounds"]
    demand = []
    for product, (_, sd) in zip(physical["products"], law["delta_parameters"], strict=True):
        rows = []
        for price in product["prices"]:
            nominal = product["a"] - product["b"] * price
            first, second, clipping = [], [], []
            for x, weight in zip(abscissa, weights, strict=True):
                mu = nominal * ((lo + hi) + (hi - lo) * x) / 2
                z = mu / sd
                phi, cdf = exp(-z * z / 2) / sqrt(2 * pi), (1 + erf(z / sqrt(2))) / 2
                first.append(weight * (mu * cdf + sd * phi) / 2)
                second.append(weight * ((mu * mu + sd * sd) * cdf + mu * sd * phi) / 2)
                clipping.append(weight * (1 - cdf) / 2)
            mean = fsum(first)
            rows.append({"price": price, "mean": mean, "variance": fsum(second) - mean**2,
                         "probability_zero": fsum(clipping)})
        demand.append(rows)
    def lead_rows(dist):
        mean = fsum(l * p for l, p in dist)
        return {"mean": mean, "variance": fsum(p * (l - mean)**2 for l, p in dist)}
    return {"truncated_demand": demand, "lead_times": [lead_rows(d) for d in law["lead_distributions"]]}


def load_case(config):
    physical = config["instance"]
    instance = Instance(**dict(physical, products=tuple(Product(**row) for row in physical["products"]),
                               initial_pipeline=tuple(Receipt(**r) for r in physical["initial_pipeline"])))
    return Case(config["case"], instance, IIDProcess(**config["process"]), SolveOptions(**config["solver"]),
                tuple(config["branching"]), config)


def tree_metadata(tree, branching):
    leaves = tuple(n for n in tree.post if n.period == tree.horizon)
    return {"branching": branching, "pre_nodes": len(tree.pre), "post_nodes": len(tree.post),
            "effective_leaves": len(leaves), "depth": len(branching),
            "pre_by_period": dict(Counter(n.period for n in tree.pre)),
            "post_by_period": dict(Counter(n.period for n in tree.post)),
            "leaf_probability_sum": fsum(node.probability for node in leaves),
            "leaf_probability_range": [min(node.probability for node in leaves),
                                       max(node.probability for node in leaves)],
            "tree_hash": digest(asdict(tree))}


def generate(root, settings, *, smoke=False):
    base = read_json(ROOT / "configs/h3_5.json")
    cells = list(design())
    if smoke:
        cells = [("S1", 2, 2, "U00", ["A1", "B2", "B3"])]
    index = []
    for system, leaves, catalog, uncertainty, panels in cells:
        physical, law = parameters(system, catalog, uncertainty)
        stats = moments(physical, law)
        horizon = physical["horizon"]
        branching = [2, 1, 1, 1] if smoke else settings["branchings"][str(horizon)][str(leaves)]
        assert len(branching) == horizon and prod(branching) == leaves
        name = f"{system}-B{leaves}-K{catalog}-{uncertainty}"
        for replica in range(1, (2 if smoke else settings["replicas"]) + 1):
            identifier = f"{name}-R{replica:02d}"
            seed = indexed_seed(settings["training_seed_root"], "replica", replica)
            caps = [2, 4] if smoke else settings["online_caps"] if "B3" in panels else [16]
            config = {**base, "base_commit": settings["base_commit"], "instance": physical, "process": law,
                      "case": name, "id": identifier, "system": system, "replica": replica, "catalog": catalog,
                      "scenarios": leaves, "uncertainty": uncertainty, "panels": panels, "smoke": smoke,
                      "branching": branching, "online_caps": caps, "training_seed": seed,
                      "policies": [OOS.get(m, m) for m in METHODS if m not in REFERENCES],
                      "budget_seconds": 20 if smoke else settings["budget_seconds"],
                      "projection_reserve_seconds": 3 if smoke else settings["projection_reserve_seconds"],
                      "verification_reserve_seconds": .1 if smoke else settings["verification_reserve_seconds"],
                      "validation_paths": 2 if smoke else settings["validation_paths"],
                      "test_paths": 3 if smoke else settings["test_paths"],
                      "online": dict(settings["online"], branching=online_branching(horizon, caps[0])),
                      "moments": stats}
            for unused in ("base", "cases", "training_seeds"):
                config.pop(unused)
            config["solver"] = dict(base["solver"], time_limit=config["budget_seconds"], threads=1)
            config["training"] = dict(base["training"], block_seconds=config["budget_seconds"])
            if smoke:
                config["training"].update(exogenous_scalar_iterations=1, state_scalar_iterations=1,
                                          vector_iterations=1, ih_iterations=1)
            case = load_case(config)
            seeds = split_seeds(case, seed)
            tree = make_tree(case, seeds)
            config.update(seeds_indexed=seeds, tree=tree_metadata(tree, branching),
                          scalar_interval=asdict(check_price_interval(case.instance, tree)))
            path = root / "instances" / identifier / "config.json"
            record = seal(path, config)
            index.append({"id": identifier, "case": name, "replica": replica, "panels": panels,
                          "signature": record["signature_hash"]})
    seal(root / "index.json", index)
    return index


if __name__ == "__main__":
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT)
    parser.add_argument("--config", type=Path, default=CONFIG)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if args.smoke and args.root == DEFAULT:
        parser.error("--smoke requires a separate --root")
    rows = generate(args.root, read_json(args.config), smoke=args.smoke)
    print(f"{len(rows)} signed inputs, {len({row['case'] for row in rows})} configurations")
