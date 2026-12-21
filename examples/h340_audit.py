"""Repeat the W pilots with global simplex identities and archived scalar training."""

from argparse import ArgumentParser
from contextlib import redirect_stdout
from dataclasses import asdict
import gzip
from hashlib import sha256
import json
from math import fsum
from pathlib import Path
import sys
from time import perf_counter

from ato_pricing.baseline import build_model, solve
from ato_pricing.data import Shock
from ato_pricing.ldr_diagnostics import compare_vector_rules, feature_ranks
from ato_pricing.scalar_ldr import _fit as scalar_fit, check_price_interval
from ato_pricing.solution import Decisions
from ato_pricing.tree import ScenarioTree
from ato_pricing.two_stage import train_ts_commit
from ato_pricing.uncertainty import ShockStreams, indexed_seed, sample_path
from ato_pricing.vector_ih import METHOD as IH, train_ih
from ato_pricing.vector_ldr import _fit as vector_fit, free_relaxation, train_e, train_sd
from ato_pricing.vector_rule import VectorRule, normalize_simplex
from ato_pricing.vector_verify import verify_vector
from ato_pricing.verify import verify
from causal_ldr import aggregate, evaluate_panel, training_rules
from minimal import load_setup

ROOT = Path(__file__).resolve().parents[1]
AO = "SD-LDR-V-AO"
VECTOR_NAMES = ("E-LDR-V", "SD-LDR-V")


def read_archive(path):
    raw = gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes()
    return json.loads(raw), {"file": path.name, "sha256": sha256(raw).hexdigest()}


def load_inputs(instance, process, seeds, config, tree, panel_file, inputs):
    history, provenance = read_archive(panel_file)
    names = ("vector", "scalar", "sd-scalar")
    items = [read_archive(inputs / f"{name}-w{instance.horizon}.json.gz") for name in names]
    archives = [data for data, _ in items]
    expected_tree = json.loads(json.dumps(asdict(tree)))
    for archive in (*archives, history):
        key = "training_tree" if archive is history else "tree"
        if archive["config"] != config or archive[key] != expected_tree:
            raise ValueError("Historical configuration or scenario tree differs")
    for key, (_, item) in zip(("vector", "scalar", "sd_scalar"), items, strict=True):
        if item["sha256"] != history["training_archives"][key]["sha256"]:
            raise ValueError(f"{key} does not match the archive used by H3.3.5")
    stream = ShockStreams(indexed_seed(seeds.test, "causal-ldr", instance.horizon))
    for index, row in enumerate(history["test_panel"], 1):
        shocks = tuple(Shock(**event) for event in row["shocks"])
        if (row["trajectory"] != index or shocks != sample_path(process, instance.horizon, stream)
                or row["planning_seed"] != indexed_seed(seeds.planning, "trajectory", instance.horizon, index)):
            raise ValueError("Historical panel differs from the original indexed experiment")
    if len(history["test_panel"]) != 3:
        raise ValueError("H3.4.0 reuses exactly the three historical paths")
    return history, archives, dict(zip(names, (item[1] for item in items)), causal_panel=provenance)


def normalization_diagnostics(instance, tree, archive, historical, rules):
    comparison, alternative_rules = {}, {}
    archive_fits = {
        "E-LDR-V": [archive["E-LDR-V"]],
        "SD-LDR-V": [s["result"] for s in archive["SD-LDR-V"]["steps"]]
                    + [archive["SD-LDR-V"]["best"], archive["SD-LDR-V"]["initial"]],
    }
    for name in VECTOR_NAMES:
        before = VectorRule.from_dict(historical["training"][name]["rule"])
        after = normalize_simplex(before)
        new = rules[AO if name == "SD-LDR-V" else name]
        fit = next(f for f in archive_fits[name] if VectorRule.from_dict(f["rule"]) == before)
        decisions = Decisions.from_dict(fit["solution"]["decisions"])
        objective = fit["solution"]["report"]["objective"]
        old_check = verify_vector(instance, tree, decisions, objective, fit["availability"], before,
                                  require_identities=False)
        new_check = verify_vector(instance, tree, decisions, objective, fit["availability"], after)
        training = [(n.period, n.history, fit["availability"][n.id]) for n in tree.pre]
        outside = []
        for run in historical["main"][name]["runs"]:
            for row in run["simulation"]["periods"]:
                state = row["state"]["before"]
                outside.append((state["period"], tuple(Shock(**s) for s in state["history"]), state["available"]))
        result = {
            "historical_rule": asdict(before), "normalized_rule": asdict(after),
            "historical_identities": dict(asdict(before.simplex_identities()),
                                          passed=before.simplex_identities().passed),
            "normalized_identities": dict(asdict(after.simplex_identities()),
                                          passed=after.simplex_identities().passed),
            "historical_training_verified": old_check.passed,
            "normalized_training_verified": new_check.passed,
            "training": compare_vector_rules(before, after, training),
            "historical_vs_normalized": compare_vector_rules(before, after, outside),
            "historical_vs_retrained": compare_vector_rules(before, new, outside),
            "training_objective_before_after": [objective, new_check.physical.recomputed_objective],
        }
        if (not old_check.passed or not new_check.passed or result["training"]["max_weight_change"] > 1e-7
                or result["historical_vs_normalized"]["max_pairwise_difference_change"] > 1e-7
                or result["historical_vs_normalized"]["selector_changes"]):
            raise RuntimeError(f"Normalization failed on {name}")
        comparison[name] = result
        alternative_rules[name + "-historical"] = before
        alternative_rules[name + "-normalized"] = after
    return comparison, alternative_rules


def tree_projection(instance, tree, options, rule, availability):
    chosen = {n.id: rule.select(n.period, n.history, availability[n.id]).prices for n in tree.pre}
    if isinstance(rule, VectorRule):
        return vector_fit(instance, tree, options, projected=chosen)
    return scalar_fit(instance, tree, options, "projected", fixed_prices=chosen)


def report_of(fit):
    return fit["solution"]["report"]


def dimensions(rule, ranks):
    if rule is None:
        return {"nominal_coefficients": 0, "independent_coefficients": 0,
                "tree_price_dimension": None, "rank_scope": None}
    vector = isinstance(rule, VectorRule)
    multipliers = [len(row) - 1 if vector else 1 for row in rule.prices]
    pricing_dimensions = [count for row, count in zip(rule.prices, multipliers) if len(row) > 1]
    nominal = sum(map(len, rule.prices)) if isinstance(rule, VectorRule) else len(rule.prices)
    return {"nominal_coefficients": nominal * sum(r.columns for r in ranks),
            "independent_coefficients": sum(multipliers) * sum(r.columns for r in ranks),
            "tree_price_dimension": sum(pricing_dimensions) * sum(r.rank for r in ranks),
            "rank_scope": "fixed_training_states" if rule.state_dependent else "exogenous"}


def certificate(incumbent, upper, source):
    if upper is None:
        return {"lower_bound": incumbent, "upper_bound": None, "absolute_gap": None,
                "relative_gap": None, "bound_source": None, "certified": False}
    if incumbent > upper + 1e-7:
        raise ValueError("Verified incumbent exceeds the stated upper bound")
    gap = max(0.0, upper - incumbent)
    return {"lower_bound": incumbent, "upper_bound": upper, "absolute_gap": gap,
            "relative_gap": gap / max(1.0, abs(incumbent)), "bound_source": source,
            "certified": gap <= 1e-7}


def summarize_training(tree, rules, metadata, fit_records, projection, bounds, archived, ih):
    rows = {}
    exogenous_ranks = feature_ranks(tree, ih.initial.rule.scales)
    for name, info in metadata.items():
        reports, iterations, binaries, guarantee, chosen_fit, kind, algorithm, objective, constraints = fit_records[name]
        report = info.get("selected_solver_report")
        rule = rules.get(name)
        ranks = exogenous_ranks
        if rule is not None and rule.state_dependent:
            if name == IH:
                availability = ih.steps[-1].pricing.fixed_availability
            elif isinstance(rule, VectorRule):
                availability = chosen_fit["availability"]
            else:
                availability = {r["pre_node"]: r["available"]
                                for r in chosen_fit["verification"]["physical"]["ledger"].values()}
            ranks = feature_ranks(tree, rule.scales, availability)
        row_bound = bounds.get(name, {})
        if row_bound.get("certified") and name in (AO, "SD-LDR-S"):
            guarantee = "joint_tree_optimum_certified_by_external_bound"
        rows[name] = dict(info, **dimensions(rule, ranks), pre_nodes=len(tree.pre),
                          fitted_feature_ranks=[dict(asdict(r), full_row_rank=r.full_row_rank) for r in ranks]
                          if rule else [],
                          problem_class=kind, algorithm=algorithm, bound_certificate=row_bound,
                          guarantee=guarantee, objective_form=objective, constraint_form=constraints,
                          binary_variables=binaries, integer_variables=0,
                          variables=report["variable_count"] if report else None,
                          continuous_variables=report["variable_count"] - binaries if report else None,
                          constraints=report["constraint_count"] if report else None,
                          training_subproblems=len(reports), training_iterations=iterations,
                          accumulated_solver_seconds=fsum(r["solver_seconds"] for r in reports),
                          subproblem_reports=reports, projection=projection.get(name),
                          archived_training=archived and name.startswith(("E-LDR-S", "SD-LDR-S")))
    return rows


def study(config, instance, process, seeds, options, *, historical_path, inputs):
    branching = tuple(config["branching"])
    tree = ScenarioTree.sampled(instance.horizon, branching, process, ShockStreams(seeds.training))
    history, (old_vector, scalar, sd_scalar), provenance = load_inputs(
        instance, process, seeds, config, tree, historical_path, inputs)
    start = perf_counter()
    with build_model(instance, tree) as model:
        ms = solve(model, options)
        ms_binary = model.model.number_of_binary_variables
    ms_wall = perf_counter() - start
    ms_check = verify(instance, tree, ms.decisions, ms.report.objective)
    free = free_relaxation(instance, tree, options)
    e = train_e(instance, tree, options)
    ao = train_sd(instance, tree, e, options)
    ih = train_ih(instance, tree, e, options)
    if not (ms.report.optimal and ms_check.passed and free.solution.report.optimal
            and free.verification.passed and e.solution.report.optimal and e.verification.passed
            and all(s.result.verification.passed for s in ao.steps)):
        raise RuntimeError("Training references did not pass verification")
    vector = {"E-LDR-V": asdict(e), "SD-LDR-V": asdict(ao)}
    rules, metadata = training_rules(instance, tree, vector, scalar, sd_scalar)
    rules[AO] = rules.pop("SD-LDR-V")
    metadata[AO] = metadata.pop("SD-LDR-V")
    rules[IH] = ih.steps[-1].pricing.rule
    normalization, alternative_rules = normalization_diagnostics(instance, tree, old_vector, history, rules)
    committed = train_ts_commit(instance, tree, options=options, training_seed=seeds.training)
    if committed.plan is None:
        raise RuntimeError("TS-COMMIT has no executable plan")

    av = vector["SD-LDR-V"]
    vector_candidates = {"gamma-zero-reference": av["initial"], "best-verified": av["best"],
                         **{f"block-{s['block']}-{s['iteration']}": s["result"] for s in av["steps"]}}
    sg = sd_scalar["sd_training"]
    seed = sd_scalar["exogenous_seed_with_reoptimized_operations"]
    scalar_candidates = {name: row["training"] for name, row in scalar["scalar"].items() if "training" in row}
    scalar_candidates["E-reoptimized-for-SD"] = seed
    sd_candidates = {"gamma-zero-reference": seed,
                     **{f"{r['method']}/{r['initialization']}": r["best"] for r in sg["runs"]},
                     **{f"recovery/{r['name']}": r["fit"] for r in sg["initializations"]}}
    chosen = {"E-LDR-V": asdict(e), AO: vector_candidates[metadata[AO]["source"]],
              "E-LDR-S": scalar_candidates[metadata["E-LDR-S"]["source"]],
              "SD-LDR-S": sd_candidates[metadata["SD-LDR-S"]["source"]]}
    projections = {IH: asdict(ih.projected)}
    for name, fit in chosen.items():
        avail = fit.get("availability")
        if avail is None:
            avail = {r["pre_node"]: r["available"] for r in fit["verification"]["physical"]["ledger"].values()}
        projections[name] = asdict(tree_projection(instance, tree, options, rules[name], avail))
    if not all(p["verification"] and p["verification"]["passed"] for p in projections.values()):
        raise RuntimeError("A projected schedule did not replay")

    ranks = feature_ranks(tree, e.rule.scales)
    full_rank = all(r.full_row_rank and r.rank == r.pivot_rank for r in ranks)
    if not full_rank:
        raise ValueError("The W references should have full row rank")
    interval = check_price_interval(instance, tree)
    upper = free.solution.report.objective
    qp = scalar_candidates["E-LDR-S-QP"]
    qp_upper = report_of(qp)["best_bound"]
    convex_upper = report_of(scalar_candidates["E-LDR-S-UB"])["best_bound"]
    transfer = full_rank and interval.compatible
    scalar_upper = min(v for v in (qp_upper, convex_upper) if v is not None)
    scalar_bound_source = "exogenous_global_QP" if scalar_upper == qp_upper else "exogenous_convex_upper_envelope"
    ih_operation = ih.steps[-1].operations.solution.report
    bounds = {
        "MS-TREE": certificate(ms.report.objective, ms.report.best_bound, "MILP"),
        "relajacion-libre": certificate(upper, upper, "LP"),
        "E-LDR-V": certificate(metadata["E-LDR-V"]["objective"], upper, "free_relaxation"),
        AO: certificate(metadata[AO]["objective"], upper, "free_relaxation"),
        "E-LDR-S": certificate(metadata["E-LDR-S"]["objective"], scalar_upper, scalar_bound_source),
        "SD-LDR-S": certificate(metadata["SD-LDR-S"]["objective"], scalar_upper if transfer else None,
                               scalar_bound_source + "_via_full_row_rank"),
        "E-LDR-S-QP": certificate(qp["verification"]["physical"]["recomputed_objective"], qp_upper, "global_QP"),
        IH: certificate(ih_operation.objective, ih_operation.best_bound, "conditioned_fixed_weights_LP"),
    }
    if committed.solver.best_bound is not None:
        bounds["TS-COMMIT"] = certificate(committed.solver.objective, committed.solver.best_bound, "MILP")
    for name, fit, wall, domain in (
        ("MS-TREE", ms.report, ms_wall, "discreto-árbol"),
        ("relajacion-libre", free.solution.report, free.wall_seconds, "vector_relaxed"),
        ("TS-COMMIT", committed.solver, committed.wall_seconds, "discreto-comprometido"),
        (IH, ih.steps[-1].operations.solution.report, ih.wall_seconds + e.wall_seconds, "vector_fixed_weights"),
    ):
        metadata[name] = {"objective": fit.objective, "training_seconds": wall,
                          "selected_solver_report": asdict(fit), "objective_kind": domain}
    metadata["MS-RH"] = {"training_seconds": 0.0, "objective_kind": None}
    metadata["E-LDR-S-QP"] = {"objective": qp["verification"]["physical"]["recomputed_objective"],
                             "training_seconds": qp["wall_seconds"], "selected_solver_report": report_of(qp),
                             "objective_kind": "scalar_continuous"}

    ao_reports = [report_of(av["initial"]), *(report_of(s["result"]) for s in av["steps"])]
    e_scalar_reports = [report_of(r["initial"]) for r in scalar["AO_initializations"]]
    e_scalar_reports.extend(report_of(step["block"]) for r in scalar["AO_initializations"] for step in r["steps"])
    e_scalar_reports.extend(report_of(f) for n, f in scalar_candidates.items() if n != "E-LDR-S-AO")
    sd_scalar_reports = [report_of(seed), *(report_of(r["fit"]) for r in sg["initializations"])]
    for run in sg["runs"]:
        for step in run["iterations"]:
            sd_scalar_reports.extend(report_of(row["fit"]) for row in step["operational"]
                                     if row["fit"] is not None)
            if step["pricing"] is not None and step["pricing"]["fit"] is not None:
                sd_scalar_reports.append(report_of(step["pricing"]["fit"]))
    ih_reports = [asdict(e.solution.report)]
    for step in ih.steps:
        ih_reports.extend(map(asdict, (step.pricing.report, step.operations.solution.report)))
    ih_reports.append(asdict(ih.projected.solution.report))

    # Each tuple records the solver calls, the selected model and the scope of its certificate.
    reports = lambda name: [metadata[name]["selected_solver_report"]]
    fit_records = {
        "MS-TREE": (reports("MS-TREE"), 0, ms_binary, "MILP_optimum", None, "MILP", "branch-and-cut",
                    "linear profit", "physical and one-hot catalog"),
        "relajacion-libre": (reports("relajacion-libre"), 0, 0, "LP_optimum", None, "LP",
                             "free weights", "linear profit", "physical and relaxed simplex"),
        "TS-COMMIT": (reports("TS-COMMIT"), 0, instance.horizon * sum(len(p.prices) for p in instance.products),
                      "MILP_optimum" if committed.solver.optimal else "MILP_incumbent", None, "MILP",
                      "branch-and-cut", "linear profit", "physical and committed discrete prices/orders"),
        "MS-RH": ([], 0, 0, "window_certificates_only", None, "MILP online", "rolling horizon",
                  "linear profit", "physical and one-hot catalog in each window"),
        "E-LDR-V": (reports("E-LDR-V"), 0, 0, "LP_optimum", chosen["E-LDR-V"], "LP", "affine LP",
                    "linear profit", "physical and global simplex identities"),
        AO: (ao_reports, max((s.iteration for s in ao.steps), default=0), 0,
             "heuristic_joint_incumbent", chosen[AO], "bilinear joint; LP blocks", "alternating LP",
             "linear profit", "physical and global identities; fixed gamma or B"),
        IH: (ih_reports, len(ih.steps), 0, "conditioned_LP_optimum", None, "LP blocks", "Algorithm 2 adapted",
             "weighted fixed-sales revenue / linear profit", "simplex identities / demand and physical"),
        "E-LDR-S": (e_scalar_reports, sum(len(r["steps"]) for r in scalar["AO_initializations"]), 0,
                    "external_upper_bound" if not bounds["E-LDR-S"]["certified"] else "certified_by_external_bound",
                    chosen["E-LDR-S"], "QP / LP blocks", "selection among archived fits",
                    "price times sales / convex envelopes", "physical and affine prices"),
        "SD-LDR-S": (sd_scalar_reports, sum(len(r["iterations"]) for r in sg["runs"]), 0,
                     "heuristic_joint_incumbent", chosen["SD-LDR-S"], "bilinear joint; QP / LP blocks",
                     "archived alternation", "price times sales / convex envelopes", "physical and affine prices"),
        "E-LDR-S-QP": ([report_of(qp)], 0, 0,
                       "global_QP_optimum" if report_of(qp)["optimal"] else "QP_incumbent_with_bound",
                       qp, "nonconvex QP", "CPLEX global QP", "price times sales", "physical and affine prices"),
    }
    meta = summarize_training(tree, rules, metadata, fit_records, projections, bounds, True, ih)
    meta["E-LDR-S-QP"].update(dimensions(rules["E-LDR-S"], ranks))
    meta["E-LDR-S-QP"]["projection"] = scalar["scalar"]["E-LDR-S-QP"]["projection"]["fit"]
    meta["E-LDR-S-QP"]["fitted_feature_ranks"] = meta["E-LDR-S"]["fitted_feature_ranks"]

    settings = history["online_settings"]
    online_args = dict(max_iterations=settings["iteration_limit"],
                       planning_seconds=settings["per_decision_seconds_LDR"], online_seconds=settings["per_solve_seconds"])
    main_names = ("MS-RH", "TS-COMMIT", "E-LDR-V", IH, AO, "E-LDR-S", "SD-LDR-S")
    rel_names = (AO + "/RH-REL", "SD-LDR-S/RH-REL")
    panel = history["test_panel"]
    combined = evaluate_panel(instance, process, branching, options, {**rules, **alternative_rules},
                              committed.plan, panel, names=(*main_names, *rel_names, *alternative_rules),
                              **online_args)
    all_verified = all(run["verification"]["passed"] for rows in combined.values() for run in rows)
    if not all_verified:
        raise RuntimeError("At least one executed trajectory failed independent verification")

    def summarize(names):
        data = {}
        for name in names:
            runs = combined[name]
            summary = aggregate(runs)
            root = [r for run in runs for r in run["planning"]
                    if r["phase"] == "pre" and "root_latent" in r]
            selector_rule = rules.get(name.split("/")[0], alternative_rules.get(name))
            summary["domain_observations"] = sum(len(r["outside_domain"]) for r in root)
            summary["outside_domain_count"] = sum(sum(r["outside_domain"]) for r in root)
            if isinstance(selector_rule, VectorRule):
                weights = [w for record in root for w in record["root_latent"]]
                tol = selector_rule.simplex_tolerance
                summary["sum_violations"] = sum(abs(fsum(w) - 1) > tol for w in weights)
                summary["negative_weight_violations"] = sum(min(w) < -tol for w in weights)
            data[name] = {"summary": summary, "runs": runs}
        return data

    paired = {}
    for left, right in ((AO, "E-LDR-V"), ("SD-LDR-S", "E-LDR-S"), ("E-LDR-S", "E-LDR-V"),
                        ("SD-LDR-S", AO), (IH, AO), (IH, "E-LDR-V"),
                        *((n, "MS-RH") for n in main_names if n != "MS-RH"),
                        *((n + "-normalized", n + "-historical") for n in VECTOR_NAMES)):
        differences = [a["metrics"]["profit"] - b["metrics"]["profit"]
                       for a, b in zip(combined[left], combined[right], strict=True)]
        paired[f"{left} - {right}"] = {"by_trajectory": differences, "mean": fsum(differences) / len(panel)}
    return {"config": config, "training_tree": asdict(tree), "test_panel": panel, "provenance": provenance,
            "online_settings": settings, "training": meta, "normalization": normalization,
            "representability": {"full_row_rank": full_rank, "scalar_bound_transfer": transfer,
                                 "scalar_raw_demand_minimum": interval.minimum_raw_demand,
                                 "exogenous": [dict(asdict(r), full_row_rank=r.full_row_rank) for r in ranks]},
            "vector_ao_blocks": [{"block": s.block, "iteration": s.iteration,
                                  "accepted": s.accepted, "certificate_scope": "conditioned_LP",
                                  "verification": asdict(s.result.verification)}
                                 for s in ao.steps],
            "ih_blocks": [asdict(s) for s in ih.steps], "ih_stop_reason": ih.stop_reason,
            "main": summarize(main_names), "diagnostic_RH_REL": summarize(rel_names),
            "historical_normalization_replay": summarize(alternative_rules), "paired": paired,
            "all_trajectories_verified": all_verified}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--horizon", type=int, choices=(2, 4), required=True)
    parser.add_argument("--inputs", type=Path, default=ROOT / "results/h3_4_0/inputs")
    args = parser.parse_args()
    t = args.horizon
    config = ROOT / ("configs/minimal.json" if t == 2 else "configs/vector_ldr_w.json")
    with redirect_stdout(sys.stderr):
        result = study(*load_setup(config), historical_path=ROOT / f"results/h3_3_causal_ldr_w{t}.json",
                       inputs=args.inputs)
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
