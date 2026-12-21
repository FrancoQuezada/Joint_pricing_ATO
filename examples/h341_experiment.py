"""Run the nine controlled H3.4.1 configurations with local CPLEX."""

from argparse import ArgumentParser
from dataclasses import asdict, replace
import json
from math import fsum, prod
from pathlib import Path
from time import perf_counter

from ato_pricing.baseline import build_model, solve
from ato_pricing.ldr_diagnostics import feature_ranks, inventory_rank_diagnostics
from ato_pricing.scalar_ldr import _fit as scalar_fit, constant_rule
from ato_pricing.scalar_rule import ScalarRule
from ato_pricing.solution import Decisions
from ato_pricing.two_stage import train_ts_commit
from ato_pricing.vector_ih import METHOD as IH, train_ih
from ato_pricing.vector_ldr import _fit as vector_fit, free_relaxation, train_e, train_sd
from ato_pricing.vector_rule import FeatureScales, VectorRule
from ato_pricing.verify import verify
from ato_pricing.scalar_verify import verify_scalar
from causal_ldr import aggregate, evaluate_panel
from h341_common import (DESIGN, RESULTS, ROOT, TOLERANCE, certificate, loss_interval, panel, read_json,
                         rebind_scalar, select, setup, timed, training_tree, verified, with_catalog, write_json)
from h341_scalar import E as ES, SD as SDS, FREE_QP, FREE_UB, prepare

FREE = "V-FREE"
EV = "E-LDR-V"
SDV = "SD-LDR-V-AO"
MAX = "MAX-PRICE"
MIN = "MIN-PRICE"


def upper(report, *, checked=True):
    """A CPLEX limit can return a valid best bound before a verified incumbent."""
    if report is None or report["best_bound"] is None:
        return None
    if report["optimal"] and checked or report["status_code"] in (102, 107, 108, 131, 132):
        return report["best_bound"]
    return None


def best_bound(*candidates):
    bounded = [(value, source) for value, source in candidates if value is not None]
    return min(bounded) if bounded else (None, None)


def report_dict(fit):
    return asdict(fit.solution.report)


def method_row(name, objective_kind, selected_report, value, calls, wall, budget,
               *, iterations=0, restarts=0, stops=(), incumbent=None, scope=None):
    if incumbent is None:
        incumbent = value
    return {"method": name, "objective_kind": objective_kind, "objective": value, "incumbent": incumbent,
            "report": selected_report, "selected_scope": scope,
            "construction_seconds": fsum(r["construction_seconds"] for r in calls),
            "solver_seconds": fsum(r["solver_seconds"] for r in calls),
            "wall_seconds": wall, "new_training_seconds": wall, "new_calls": len(calls),
            "budget_solver_seconds": budget, "iterations": iterations, "restarts": restarts, "stops": stops,
            "time_limited_calls": sum("limit" in r["status"].lower() for r in calls),
            "max_variables": max((r["variable_count"] for r in calls), default=None),
            "max_constraints": max((r["constraint_count"] for r in calls), default=None),
            "max_binaries": max((r["binary_variables"] for r in calls), default=None),
            "calls": calls}


def _selected_projection(instance, tree, options, rule, availability, *, vector):
    schedule = {n.id: rule.select(n.period, n.history, availability[n.id]).prices for n in tree.pre}
    if vector:
        fit = vector_fit(instance, tree, options, projected=schedule)
        revenue = fit.solution.report.objective if verified(fit) else None
    else:
        fit = scalar_fit(instance, tree, options, "projected", fixed_prices=schedule)
        revenue = fit.real_profit if verified(fit) else None
    return {"benefit": revenue, "scope": "discrete_fixed_schedule_tree",
            "wall_seconds": fit.wall_seconds, "report": report_dict(fit), "checked": verified(fit)}


def train_vector(instance, tree, options, settings, training_seed):
    now = perf_counter()
    with build_model(instance, tree) as model:
        reference = solve(model, options)
    ms_wall = perf_counter() - now
    ms_report = asdict(reference.report)
    ms_check = None if reference.decisions is None else verify(instance, tree, reference.decisions,
                                                                 reference.report.objective)
    free = free_relaxation(instance, tree, options)
    exogenous = train_e(instance, tree, options)
    block = replace(options, time_limit=settings["block_seconds"])
    max_iter = settings["vector_iterations"]
    ao = ih = None
    ao_wall = ih_wall = 0.0
    rules, states = {}, {}
    scopes = {"MS-TREE": "multistage_discrete", FREE: "free_vector_relaxation", EV: "exogenous_vector_relaxation"}
    if verified(exogenous):
        ao, ao_wall = timed(train_sd, instance, tree, exogenous, block, max_iterations=max_iter)
        ih, ih_wall = timed(train_ih, instance, tree, exogenous, block, max_iterations=max_iter,
                            retain_partial=True)
        ao_candidates = [("gamma-zero-reference", ao.initial),
                         *((f"block-{s.block}-{s.iteration}", s.result) for s in ao.steps if s.accepted)]
        sd_source, sd_fit = select(ao_candidates, lambda f: f.solution.report.objective)
        rules = {EV: exogenous.rule, SDV: sd_fit.rule}
        states = {EV: exogenous.availability, SDV: sd_fit.availability}
        if ih.steps:
            rules[IH] = ih.steps[-1].pricing.rule
            states[IH] = ih.steps[-1].operations.availability
    else:
        sd_source = sd_fit = None
    ts, ts_wall = timed(train_ts_commit, instance, tree, training_seed=training_seed, options=options)
    fits = {"MS-TREE": (ms_report, ms_check.recomputed_objective if ms_check and ms_check.passed else None, ms_wall),
            FREE: (report_dict(free), free.verification.physical.recomputed_objective if verified(free) else None,
                   free.wall_seconds),
            EV: (report_dict(exogenous), exogenous.verification.physical.recomputed_objective
                 if verified(exogenous) else None, exogenous.wall_seconds),
            "TS-COMMIT": (asdict(ts.solver) if ts.solver else None,
                          ts.verification.recomputed_objective if ts.plan else None, ts_wall)}
    methods = {}
    for name, (report, value, wall) in fits.items():
        kind = "vector_relaxed" if name in (FREE, EV) else "discrete_tree"
        methods[name] = method_row(name, kind, report, value, [report] if report else [], wall,
                                   options.time_limit, scope=scopes.get(name, "committed_discrete"))
    vector_limit = options.time_limit + 2 * max_iter * block.time_limit
    if ao is not None:
        value = sd_fit.verification.physical.recomputed_objective
        calls = [report_dict(s.result) for s in ao.steps]
        methods[SDV] = method_row(SDV, "vector_relaxed", report_dict(sd_fit), value, calls,
                                  ao_wall, vector_limit - options.time_limit, iterations=max(s.iteration for s in ao.steps),
                                  stops=(ao.stop_reason,), scope="conditioned_LP_or_gamma_zero")
        methods[SDV].update(source=sd_source, full_seconds=ao_wall + exogenous.wall_seconds,
                            full_calls=len(calls) + 1, full_budget_solver_seconds=vector_limit)
        ih_calls = [r for s in ih.steps for r in (asdict(s.pricing.report), report_dict(s.operations))]
        if ih.interrupted_pricing is not None:
            ih_calls.append(asdict(ih.interrupted_pricing.report))
        if ih.interrupted_operations is not None:
            ih_calls.append(report_dict(ih.interrupted_operations))
        if ih.projected is not None:
            ih_calls.append(report_dict(ih.projected))
        ops = ih.steps[-1].operations if ih.steps else None
        methods[IH] = method_row(IH, "vector_fixed_weights", report_dict(ops) if ops else None,
                                 ops.solution.report.objective if ops else None, ih_calls,
                                 ih_wall, (2 * max_iter + 1) * block.time_limit,
                                 iterations=len(ih.steps), stops=(ih.stop_reason,), scope="fixed_weights_operations")
        methods[IH].update(full_seconds=ih_wall + exogenous.wall_seconds, full_calls=len(ih_calls) + 1,
                           full_budget_solver_seconds=(2 * max_iter + 1) * block.time_limit + options.time_limit)
        if ih.steps:
            methods[IH].update(pricing_surrogate=ih.steps[-1].pricing.weighted_revenue,
                               projected={"benefit": ih.projected.solution.report.objective
                                          if verified(ih.projected) else None,
                                          "scope": "discrete_fixed_schedule_tree", "checked": verified(ih.projected),
                                          "wall_seconds": ih.projected.wall_seconds,
                                          "report": report_dict(ih.projected)})
        for name in (EV, SDV):
            methods[name]["projected"] = _selected_projection(instance, tree, block, rules[name], states[name], vector=True)
    else:
        for name in (SDV, IH):
            methods[name] = method_row(name, "vector_relaxed" if name == SDV else "vector_fixed_weights",
                                       None, None, [], 0.0, 0.0, stops=("exogenous_unavailable",))
    for name in ("MS-TREE", "TS-COMMIT", FREE, EV, IH):
        row = methods[name]
        bound = upper(row["report"], checked=row["objective"] is not None)
        row["certificate"] = certificate(row["objective"], bound, "CPLEX", row["selected_scope"])
    bound = methods[FREE]["certificate"]["upper"]
    methods[SDV]["certificate"] = certificate(methods[SDV]["objective"], bound, FREE, "joint_relaxed_tree")
    if bound is not None:
        e_ub, source = best_bound((bound, FREE), (methods[EV]["certificate"]["upper"], "CPLEX"))
        methods[EV]["certificate"] = certificate(methods[EV]["objective"], e_ub, source, "exogenous_vector_tree")
    if ms_check and ms_check.passed:
        states["MS-TREE"] = {r.pre_node: r.available for r in ms_check.ledger.values()}
    if verified(free):
        states[FREE] = free.availability
    if ts.plan:
        states["TS-COMMIT"] = {r.pre_node: r.available for r in ts.verification.ledger.values()}
    artifacts = {"MS-TREE": {"solution": asdict(reference), "verification": asdict(ms_check) if ms_check else None},
                 FREE: asdict(free), EV: asdict(exogenous), SDV: asdict(ao) if ao else None,
                 IH: asdict(ih) if ih else None, "TS-COMMIT": asdict(ts)}
    return methods, rules, states, artifacts, ts.plan, ao, ih


def scalar_methods(instance, tree, options, settings, archive, tree_name, size, full_rank):
    methods, rules, states = {}, {}, {}
    block = replace(options, time_limit=settings["block_seconds"])
    scalar_bound = settings["global_seconds"]
    lp_budget = settings["block_seconds"]
    e_ao_budget = 3 * (1 + 2 * settings["exogenous_scalar_iterations"]) * lp_budget
    sd_iters = settings["state_scalar_iterations"]
    sd_budget = (2 + 3 * sd_iters * (2 + 2 + 3)) * lp_budget
    per_method = {ES + "-AO": e_ao_budget, ES: e_ao_budget + 3 * scalar_bound + lp_budget,
                  SDS: sd_budget, SDS + "-AO-LP": 6 * sd_iters * lp_budget,
                  SDS + "-AO-QP": 6 * sd_iters * lp_budget, SDS + "-AO-CVX": 9 * sd_iters * lp_budget}
    for name, data in archive["models"].items():
        fit = data["fit"]
        stats = archive["timing"][name]
        value = target = report = None
        if fit is not None:
            report = fit["solution"]["report"]
            if fit["verification"] and fit["verification"]["passed"]:
                prices = fit["prices"]
                decisions = Decisions.from_dict(fit["solution"]["decisions"])
                rule = rebind_scalar(ScalarRule.from_dict(fit["rule"]), instance) if fit["rule"] else None
                bound = fit["method"] if fit["method"] in ("LB", "UB") else None
                value = fit["verification"]["physical"]["recomputed_objective"]
                replay = verify_scalar(instance, tree, decisions, prices, value, rule=rule, bound=bound,
                                       lost_sales=fit["lost_sales"], optimized_objective=report["objective"])
                if not replay.passed:
                    raise RuntimeError(f"{name}: reusing the continuous model failed independent verification")
                states[name] = replay.availability
                target = report["objective"] if name in (FREE_UB, ES + "-LB", ES + "-UB") else value
                if rule is not None:
                    rules[name] = rule
        row = method_row(name, "scalar_envelope" if name in (FREE_UB, ES + "-LB", ES + "-UB") else "scalar_continuous",
                         report, target, stats["solves"], stats["method_seconds"], per_method.get(name, scalar_bound),
                         iterations=stats["iterations"], restarts=stats["restarts"], stops=stats["stops"],
                         incumbent=value, scope=("conditional_or_initialization" if name.startswith(SDS)
                                                 else "full_model_for_listed_objective"))
        row.update(source=data["source"], training_archive=f"scalar-{tree_name}.json.gz",
                   new_calls=0 if size != 2 else row["new_calls"],
                   new_training_seconds=0.0 if size != 2 else row["new_training_seconds"],
                   reused_across_catalogs=size != 2)
        if name in rules:
            row["projected"] = _selected_projection(instance, tree, block, rules[name], states[name], vector=False)
        methods[name] = row
    free_qp, free_ub = (methods.get(n, {}) for n in (FREE_QP, FREE_UB))
    free_hi, free_source = best_bound(
        (upper(free_qp.get("report"), checked=free_qp.get("incumbent") is not None), FREE_QP),
        (upper(free_ub.get("report"), checked=free_ub.get("incumbent") is not None), FREE_UB))
    exogenous_hi, exogenous_source = best_bound(
        (upper(methods.get(ES + "-QP", {}).get("report"), checked=ES + "-QP" in states), ES + "-QP"),
        (upper(methods.get(ES + "-UB", {}).get("report"), checked=ES + "-UB" in states), ES + "-UB"),
        (free_hi, free_source or FREE_QP))
    sd_hi, sd_source = (exogenous_hi, exogenous_source) if full_rank else (free_hi, free_source)
    free_lower = max((r["incumbent"] for r in methods.values() if r["incumbent"] is not None), default=None)
    free_cert = certificate(free_lower, free_hi, free_source, "free_scalar_tree")
    for name, row in methods.items():
        if name.startswith("S-FREE"):
            row["certificate"] = free_cert
        elif name.startswith(SDS):
            row["certificate"] = certificate(row["incumbent"], sd_hi, sd_source, "joint_scalar_tree")
            row["full_seconds"] = row["wall_seconds"] + methods[ES]["wall_seconds"]
            if name != SDS:
                recovery_seconds = fsum(x["recovery_seconds"] for x in archive["candidates"]["SD"]["initializations"])
                row["full_seconds"] += recovery_seconds
            row["full_budget_solver_seconds"] = row["budget_solver_seconds"] + methods[ES]["budget_solver_seconds"]
            row["full_calls"] = len(row["calls"]) + len(methods[ES]["calls"])
            if name != SDS:
                row["full_budget_solver_seconds"] += 2 * lp_budget
                row["full_calls"] += 2
        else:
            row["certificate"] = certificate(row["incumbent"], exogenous_hi, exogenous_source, "exogenous_scalar_tree")
    return methods, rules, states, free_cert


def rank_results(tree, scales, states, rules, instance):
    phi = feature_ranks(tree, scales)
    rows = []
    for r in phi:
        rows.append(dict(asdict(r), source="Phi", exogenous_rank=r.rank, rank_increment=0,
                         features=r.columns - 1, proportion=r.rank / r.nodes, full_row_rank=r.full_row_rank,
                         scalar_dimension=len(instance.products) * r.rank,
                         vector_dimension=sum(len(p.prices) - 1 for p in instance.products) * r.rank))
    for name, state in states.items():
        for r, details in zip(phi, inventory_rank_diagnostics(tree, scales, state, phi), strict=True):
            actual = details["augmented"]
            gain = details["rank_increment"]
            rows.append(dict(asdict(actual), **{k: v for k, v in details.items() if k not in ("augmented", "period")},
                             source=name, exogenous_rank=r.rank, proportion=actual.rank / actual.nodes,
                             features=actual.columns - 1, full_row_rank=actual.full_row_rank,
                             scalar_dimension=len(instance.products) * actual.rank,
                             vector_dimension=sum(len(p.prices) - 1 for p in instance.products) * actual.rank,
                             extra_scalar_dimension=len(instance.products) * gain,
                             extra_vector_dimension=sum(len(p.prices) - 1 for p in instance.products) * gain))
    effective = {}
    for name, rule in rules.items():
        vector = isinstance(rule, VectorRule)
        multiplier = sum(len(p.prices) - 1 for p in instance.products) if vector else len(instance.products)
        width = sum(r.columns + (len(instance.bom) if rule.state_dependent else 0) for r in phi)
        ranks = [r for r in rows if r["source"] == (name if rule.state_dependent else "Phi")]
        nominal = width * (sum(len(p.prices) for p in instance.products) if vector else len(instance.products))
        effective[name] = {"nominal_coefficients": nominal, "independent_coefficients": multiplier * width,
                           "tree_dimension": sum(multiplier * r["rank"] for r in ranks),
                           "state_rank_scope": "fixed_selected_states" if rule.state_dependent else "exogenous"}
    return rows, effective


def comparison(operations, vector_artifacts, tree, instance):
    pairs = ((SDV, EV), (SDS, ES), (IH, MAX), (MIN, MAX), (ES, EV), (SDS, SDV))
    results = {}
    for left, right in pairs:
        if left not in operations or right not in operations:
            continue
        a, b = (operations[key]["runs"] for key in (left, right))
        values = [x["metrics"]["profit"] - y["metrics"]["profit"] for x, y in zip(a, b, strict=True)]
        results[f"{left} - {right}"] = {"paths": values, "mean": fsum(values) / len(values)}
    ih = vector_artifacts[IH]
    if ih is None or IH not in operations:
        return results, None
    prices = tuple(p.prices[-1] for p in instance.products)
    rows = [(x, y) for a, b in zip(operations[IH]["runs"], operations[MAX]["runs"], strict=True)
            for x, y in zip(a["simulation"]["periods"], b["simulation"]["periods"], strict=True)]
    decision_matches = {"prices": 0, "orders": 0, "sales": 0}
    discrepancies = {"orders": 0.0, "sales": 0.0}
    by_period_product = [[0] * len(prices) for _ in range(instance.horizon)]
    for x, y in rows:
        lhs, rhs = x["state"]["action"], y["state"]["action"]
        decision_matches["prices"] += sum(a == b for a, b in zip(lhs["prices"], rhs["prices"], strict=True))
        for j, (a, b) in enumerate(zip(lhs["prices"], rhs["prices"], strict=True)):
            by_period_product[x["state"]["before"]["period"] - 1][j] += a == b
        for key, a, b in (("orders", lhs["orders"], rhs["orders"]), ("sales", x["sales"], y["sales"])):
            error = max(abs(p - q) for p, q in zip(a, b, strict=True))
            discrepancies[key] = max(discrepancies[key], error)
            decision_matches[key] += error <= TOLERANCE
    fixed = ih["projected"]["solution"]["decisions"]
    matches = None if fixed is None else sum(weights[-1] >= 1 - TOLERANCE
                                            for action in fixed["pre"].values() for weights in action["price_weights"])
    training_max = {n.id: prices for n in tree.pre}
    final_operations = ih["steps"][-1]["operations"]
    training_rule = operations[IH]["rule"]
    ih_rule = VectorRule.from_dict(training_rule)
    feedback_matches = sum(a == b for n in tree.pre for a, b in zip(
        ih_rule.select(n.period, n.history, final_operations["availability"][n.id]).prices,
        training_max[n.id], strict=True))
    return results, {"online_matches": decision_matches, "max_operational_differences": discrepancies,
                     "online_periods": len(rows), "online_price_decisions": len(rows) * len(prices),
                     "matches_by_period_product": by_period_product,
                     "projected_training_matches": matches, "feedback_training_matches": feedback_matches,
                     "training_price_decisions": len(tree.pre) * len(prices)}


def operations_study(instance, process, options, rules, plan, test_panel, online):
    eligible = ["MS-RH", *(["TS-COMMIT"] if plan else []), *rules]
    raw = evaluate_panel(instance, process, tuple(online["branching"]), options, rules, plan, test_panel,
                         names=eligible, max_iterations=online["iterations"],
                         planning_seconds=online["decision_seconds"], online_seconds=online["solve_seconds"])
    results = {}
    for name, runs in raw.items():
        if not all(r["verification"]["passed"] for r in runs):
            raise RuntimeError(f"{name} produced an unverified executed trajectory")
        summary = aggregate(runs)
        roots = [r for run in runs for r in run["planning"] if r["phase"] == "pre" and "outside_domain" in r]
        summary["domain_observations"] = sum(len(r["outside_domain"]) for r in roots)
        summary["domain_violations"] = sum(sum(r["outside_domain"]) for r in roots)
        # Separate violated simplex identities from negativity without changing RH-ITER.
        if name in (EV, SDV, IH):
            threshold = rules[name].simplex_tolerance
            rows = [row for r in roots for row in r["root_latent"]]
            summary["sum_violations"] = sum(abs(fsum(row) - 1) > threshold for row in rows)
            summary["negative_violations"] = sum(min(row) < -threshold for row in rows)
        results[name] = {"summary": summary, "runs": runs, "rule": asdict(rules[name]) if name in rules else None}
    return results


def restriction_cost(methods, transfer):
    free, e, sd = (methods[n]["certificate"] for n in (FREE, EV, SDV))
    scalar_e, scalar_sd = (methods[n]["certificate"] for n in (ES, SDS))
    reference = next((methods[n]["certificate"] for n in (FREE_QP, FREE_UB) if n in methods),
                     certificate(None, None, None, "free_scalar_tree"))
    v_loss = loss_interval(free, e)
    v_gain = sd["lower"] - e["lower"] if None not in (sd["lower"], e["lower"]) else None
    s_gain = scalar_sd["lower"] - scalar_e["lower"] if None not in (scalar_sd["lower"], scalar_e["lower"]) else None
    v_recovered = (v_gain / v_loss["exact"]
                   if v_gain is not None and v_loss["exact"] is not None and v_loss["exact"] > TOLERANCE else None)
    return {"V": v_loss, "V_sd": loss_interval(free, sd), "V_sd_incumbent_gain": v_gain,
            "V_fraction_recovered": v_recovered, "S": loss_interval(reference, scalar_e),
            "S_sd": loss_interval(reference, scalar_sd), "S_sd_incumbent_gain": s_gain,
            "S_structural_loss": 0.0 if transfer else None}


def study(design, instance, process, seeds, options, tree_name, size, tree, test_panel, scalar):
    branch = design["training_trees"][tree_name]
    settings = design["training"]
    name = f"{tree_name}-K{size}"
    oracle, vectors, states, artifacts, plan, ao, ih = train_vector(instance, tree, options, settings, seeds.training)
    scales = FeatureScales.unit(instance)
    full_rank = all(r.full_row_rank for r in feature_ranks(tree, scales))
    scalar_rows, scalars, scalar_states, _ = scalar_methods(
        instance, tree, options, settings, scalar, tree_name, size, full_rank)
    methods = {**oracle, **scalar_rows}
    states.update(scalar_states)
    ranks, effective = rank_results(tree, scales, states, {**vectors, **scalars}, instance)
    for method, counts in effective.items():
        methods[method].update(counts)
    rules = {MAX: constant_rule(instance, scales, "max"), MIN: constant_rule(instance, scales, "min"),
             **vectors, **{n: scalars[n] for n in (ES, SDS) if n in scalars}}
    execution = operations_study(instance, process, options, rules, plan, test_panel, design["online"])
    pairs, ih_matches = comparison(execution, artifacts, tree, instance)
    transfer = full_rank and scalar["interval"]["compatible"]
    if ao is not None and ao.best.solution.report.objective > methods[SDV]["objective"] + TOLERANCE:
        raise RuntimeError("The selected SD-V fit would regress beyond the tie tolerance")
    selected = {"case": name, "tree": tree_name, "catalog_size": size, "branching": branch,
                "catalogs": [p.prices for p in instance.products], "nominal_leaves": prod(branch),
                "effective_leaves": sum(m.period == tree.horizon for m in tree.post),
                "pre_nodes": len(tree.pre), "post_nodes": len(tree.post), "test_panel": test_panel,
                "online": design["online"], "training": settings, "solver": asdict(options),
                "instance": asdict(instance), "process": asdict(process), "seeds": asdict(seeds),
                "methods": methods, "rank": ranks, "exogenous_full_row_rank": full_rank,
                "scalar_e_bound_transfer_allowed": transfer,
                "raw_minimum_demand": scalar["interval"]["minimum_raw_demand"],
                "execution": execution, "paired": pairs, "ih_vs_max": ih_matches,
                "unavailable_policies": sorted(set(("MS-RH", "TS-COMMIT", MAX, MIN, EV, SDV, IH, ES, SDS)) - execution.keys()),
                "loss": restriction_cost(methods, transfer),
                "optimization_calls_verified_where_incumbent_used": True}
    return selected, {"case": name, "tree": asdict(tree), "training": artifacts}


def baseline_agreement(payload):
    old = read_json(ROOT / "results/h3_4_0/w4.json")
    keys = {"MS-TREE": "MS-TREE", "V-FREE": "relajacion-libre", "TS-COMMIT": "TS-COMMIT",
            EV: EV, SDV: SDV, IH: IH}
    comparisons = {}
    for new, prior in keys.items():
        a = payload["methods"][new]["objective"]
        b = old["training"][prior]["objective"]
        if a is None or abs(a - b) > TOLERANCE:
            raise RuntimeError(f"B16-K2 changed the validated objective for {new}: {a} versus {b}")
        comparisons[new] = {"prior": b, "observed": a, "residual": abs(a - b)}
    return comparisons


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DESIGN)
    parser.add_argument("--results", type=Path, default=RESULTS)
    parser.add_argument("--tree", choices=("B16", "B81", "B128"))
    parser.add_argument("--resume", action="store_true", help="Skip finished cases in this result directory")
    args = parser.parse_args()
    design, base, initial, process, seeds, options = setup(args.config)
    args.results.mkdir(parents=True, exist_ok=True)
    test_panel = panel(initial, process, seeds, design["test_paths"])
    for tree_name, branching in design["training_trees"].items():
        if args.tree and tree_name != args.tree:
            continue
        tree = training_tree(initial, process, seeds, branching)
        print(f"{tree_name}: {len(tree.pre)} pre / {len(tree.post)} post", flush=True)
        scalar = prepare(args.results / f"scalar-{tree_name}.json.gz", base, initial, tree, design["training"], options)
        for size in design["catalog_sizes"]:
            path = args.results / f"{tree_name}-K{size}.json"
            if args.resume and path.is_file():
                cached = read_json(path)
                if (cached["test_panel"] != json.loads(json.dumps(test_panel))
                        or cached["online"] != design["online"] or cached["training"] != design["training"]):
                    raise ValueError(f"{path}: resume needs the original experiment inputs")
                continue
            print(f"  {path.stem}: training and replay", flush=True)
            payload, artifacts = study(design, with_catalog(initial, size), process, seeds, options, tree_name, size,
                                       tree, test_panel, scalar)
            if path.stem == "B16-K2":
                payload["h340_agreement"] = baseline_agreement(payload)
            write_json(path.with_name(path.stem + "-candidates.json.gz"), artifacts)
            write_json(path, payload)
            print(f"  {path.stem}: wrote verified case", flush=True)


if __name__ == "__main__":
    main()
