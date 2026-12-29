"""Project H4.2 runtimes from the 30-period pilot, separately from campaign results."""

from math import fsum

from production_common import METHODS, PILOT, read_json


# Each exponent scales B against the observed B256.
SCENARIOS = {"optimistic": (.8, .8, .7, .85), "central": (1., 1.15, 1., 1.),
             "conservative": (1.45, 1.8, 1.35, 1.35)}


def scale(size_ratio, exponent, central):
    # A wider scaling exponent is conservative for larger trees and optimistic for smaller ones.
    exponent = exponent if size_ratio >= 1. else 2 * central - exponent
    return size_ratio**exponent


def estimate(settings, workers=12):
    pilot = read_json(PILOT)
    observed = {(row["environment"], row["method"]): row for row in pilot["rows"]
                if row["mechanism"] == "subtree-lp"}
    rows, totals = [], {}
    n = settings["simulation_periods"]
    for scenario, (base, mip, lp, recourse) in SCENARIOS.items():
        subset = []
        for c in settings["cells"]:
            for m in METHODS:
                row = observed[c["environment"], m]
                is_rel = m == "REL-EVAL-RH"
                pre_factor = scale(c["leaves"] / 256, lp if is_rel else mip, 1. if is_rel else 1.15)
                post_factor = scale(c["post_leaves"] / 128, recourse, 1.)
                pre = base * row["pre_seconds"] / pilot["periods"] * pre_factor
                post = base * row["post_seconds"] / pilot["periods"] * post_factor
                item = {"scenario": scenario, "cell": c["id"], "environment": c["environment"], "method": m,
                        "leaves": c["leaves"], "post_leaves": c["post_leaves"],
                        "pilot_pre_seconds_per_period_b256": row["pre_seconds"] / pilot["periods"],
                        "pilot_post_seconds_per_period_b128": row["post_seconds"] / pilot["periods"],
                        "projected_pre_seconds_per_period": pre, "projected_post_seconds_per_period": post,
                        "projected_worker_seconds": (pre + post) * n * settings["replicas"]}
                subset.append(item)
        rows.extend(subset)
        worker_seconds = fsum(x["projected_worker_seconds"] for x in subset)
        totals[scenario] = {"worker_hours": worker_seconds / 3600, "wall_hours_ideal": worker_seconds / (3600 * workers)}
    phases = len(settings["cells"]) * settings["replicas"] * len(METHODS) * n
    nominal = phases * (settings["pre_seconds"] + settings["post_seconds"])
    return {"pilot": str(PILOT.relative_to(PILOT.parents[3])), "workers": workers,
            "assumptions_base_and_exponents": SCENARIOS, "rows": rows, "totals": totals,
            "nominal_ceiling": {"iterations": phases, "worker_hours": nominal / 3600,
                                "wall_hours_ideal": nominal / (3600 * workers)}}
