"""Run signed IS, validation and OOS stages for one isolated campaign instance."""

import argparse
from dataclasses import asdict, replace
import fcntl
from math import isfinite
from pathlib import Path
import resource
import sys
from time import time
import traceback

from common import (Archive, DEFAULT, METHODS, OOS, PARENTS, REFERENCES, ROOT, THREADS, digest, read_checked,
                    read_json, write)
import os
for variable, value in THREADS.items():
    os.environ[variable] = value

from ato_pricing.rel_eval import _solve_lp, round_prices
from ato_pricing.scalar_ldr import constant_rule, _fit as scalar_fit
from ato_pricing.solution import Decisions
from ato_pricing.vector_ih import train_ih
from ato_pricing.vector_ldr import _fit as vector_fit
from ato_pricing.vector_rule import FeatureScales, VectorRule, catalog_argmax
from ato_pricing.verify import verify
from budget import Budget, BudgetExpired
from generate_instances import load_case, online_branching
from h341_common import verified
from h35_common import ES, EV, FAMILIES, IH, SDS, SDV, fingerprints, make_tree
from h35_evaluation import evaluation_version, freeze, frozen_references, read_manifest, run_test, validation_stage
from h35_training import (SCALAR_KINDS, _reference_stage, _scalar_stage, _vector_stage, availability, objective,
                          restore_fit, scalar_instance, training_version, verified_portfolio)


def path_for(directory, phase, label):
    return directory / phase / f"{label}.json.gz"


def record(path, signature, payload):
    item = {"signature": signature, "signature_hash": digest(signature),
            "payload": payload, "content_hash": digest(payload)}
    write(path, item)
    return item


def bounded_progress(progress):
    if progress is None:
        return None
    data = progress._asdict()
    return {key: value for key, value in data.items() if not isinstance(value, float) or isfinite(value)}


def project(case, tree, rule, state, *, options=None, check_schedule=False):
    prices = {n.id: rule.select(n.period, n.history, state[n.id] if state is not None else None).prices
              for n in tree.pre}
    options = case.solver if options is None else options
    if isinstance(rule, VectorRule):
        fit = vector_fit(case.instance, tree, options, projected=prices)
    else:
        fit = scalar_fit(case.instance, tree, options, "projected", fixed_prices=prices)
    return projection(fit, prices, tree, rule, check_schedule=check_schedule)


def projection(fit, prices, tree, rule=None, *, check_schedule=False):
    if not verified(fit):
        return {"profit": None, "report": asdict(fit.solution.report), "prices": prices}
    inconsistent = []
    if check_schedule:
        stock = availability(fit)
        inconsistent = [n.id for n in tree.pre if rule.select(n.period, n.history, stock[n.id]).prices != prices[n.id]]
    return {"profit": objective(fit), "report": asdict(fit.solution.report), "prices": prices,
            "state_consistent": not inconsistent if check_schedule else None,
            "inconsistent_nodes": inconsistent, "fit": asdict(fit)}


def compatible_cache(directory, signature, name, allow_import):
    local = path_for(directory, "scalar-core", name)
    if local.exists():
        return Archive.load(local, signature), "local"
    if not allow_import:
        return None, None
    for sibling in sorted(directory.parent.iterdir()):
        candidate = path_for(sibling, "scalar-core", name)
        if candidate == local or not candidate.is_file():
            continue
        data = read_json(candidate)
        if data["signature_hash"] == digest(signature):
            return Archive.load(candidate, signature), sibling.name
    return None, None


def train_method(directory, case, tree, identity, name, parents, *, reuse_scalar):
    destination = path_for(directory, "is", name)
    signature = {"run": identity, "method": name, "parents": {k: v["content_hash"] for k, v in parents.items()}}
    if destination.exists():
        return Archive.load(destination, signature)
    cfg = case.config
    data = {k: v["payload"] for k, v in parents.items()}
    dependencies = sum(p["time"]["full"] for p in data.values())
    scalar = name in SCALAR_KINDS
    instance = scalar_instance(case.instance) if scalar else case.instance
    core_signature = None
    cache, cache_source = None, None
    if scalar:
        # A scalar reference depends on the continuous pricing problem, including the initial fit for SD.
        core_signature = {"method": name, "tree": cfg["tree"]["tree_hash"], "instance": asdict(instance),
                          "seed": cfg["seeds_indexed"]["initialization"], "solver": asdict(case.solver),
                          "settings": cfg["training"], "version": identity["training"], "code": identity["code"],
                          "parents": {key: digest(value["candidates"]) for key, value in data.items()},
                          "budget": [cfg["budget_seconds"],
                                    cfg["projection_reserve_seconds"], cfg["verification_reserve_seconds"]]}
        cache, cache_source = compatible_cache(directory, core_signature, name, reuse_scalar)
    if cache is not None and cache_source != "local" and (
            dependencies + cache["payload"]["seconds"] >= cfg["budget_seconds"]
            - cfg["projection_reserve_seconds"] - cfg["verification_reserve_seconds"]):
        cache, cache_source = None, None
    resumed_path = path_for(directory, "checkpoints", name)
    journal = directory / "checkpoints" / f"{name}-clock.json"
    ident = digest(signature)
    current = {"signature": ident, "candidates": {}, "projections": {}, "incumbent": None, "ih": []}
    if resumed_path.exists():
        current = Archive.load(resumed_path, signature)["payload"]
    recovered_candidates = current["candidates"].copy() if "training_stage" not in current else {}
    def candidates_with_recovery(candidates):
        known = {digest(fit["rule"]) for fit in candidates.values()}
        for key, fit in recovered_candidates.items():
            rule_hash = digest(fit["rule"])
            if rule_hash not in known:
                candidates[key] = fit
                known.add(rule_hash)
        return candidates

    # A local core was already charged on this method's clock before interruption.
    if journal.exists() and cache_source not in (None, "local"):
        previous = read_json(journal)
        expected = dependencies + cache["payload"]["seconds"]
        if previous["shared"] != expected:
            cache, cache_source = None, None
    imported = cache is not None and cache_source != "local"
    shared_core = cache["payload"]["seconds"] if imported else 0
    needs_projection = name in (*FAMILIES, IH)
    budget = Budget(journal, ident, seconds=cfg["budget_seconds"], shared=dependencies + shared_core,
                    reserve=cfg["projection_reserve_seconds"] if needs_projection or name == "V-FREE" else 0,
                    verification=cfg["verification_reserve_seconds"])
    start_call = len(budget.calls)

    def save():
        record(resumed_path, signature, current)

    def capture(fit, label=None):
        if fit.rule is None and name not in REFERENCES:
            return
        if name not in (*FAMILIES, *REFERENCES):
            return
        label = label or f"checkpoint-{getattr(fit, 'method', name)}"
        previous = current["candidates"].get(label)
        value = objective(fit)
        if previous is None or value > previous["verification"]["physical"]["recomputed_objective"] + 1e-8:
            current["candidates"][label] = asdict(fit)
            save()

    def capture_ms(decisions, value, progress):
        previous = current["incumbent"]
        if previous is None or value > previous["profit"] + 1e-8:
            check = verify(case.instance, tree, decisions, value, feasibility_tolerance=1e-6)
            if check.passed:
                current["incumbent"] = {"profit": check.recomputed_objective,
                                        "decisions": asdict(decisions), "verification": asdict(check),
                                        "progress": bounded_progress(progress)}
                save()

    def capture_ih(step):
        current["ih"].append(asdict(step))
        save()

    def from_stage():
        options = case.solver
        settings = cfg["training"]
        seed = cfg["seeds_indexed"]
        if name in ("MS-TREE", "TS-COMMIT"):
            result = _reference_stage(name, instance, tree, options, seed["training"])
            result["details"].pop("training_tree", None)
            result["details"].pop("instance", None)
            return result
        if scalar:
            if name == ES:
                order = settings["exogenous_scalar_methods"]
                settings = dict(settings, exogenous_scalar_methods=sorted(order, key=lambda x: x != "AO"))
                options = replace(options, time_limit=cfg["budget_seconds"] / 4)
            return _scalar_stage(name, instance, tree, options, settings, seed["initialization"], data, compact=True)
        if name == IH:
            reference = restore_fit(instance, tree, data[EV]["candidates"][EV], vector=True)
            result = train_ih(instance, tree, reference, options, max_iterations=settings["ih_iterations"],
                              retain_partial=True, project=False)
            return {"candidates": {}, "details": {"steps": list(map(asdict, result.steps))},
                    "iterations": len(result.steps), "stop": result.stop_reason}
        return _vector_stage(name, instance, tree, options, settings, data, compact=True)

    stage = {"candidates": {}, "details": {}, "iterations": 0, "stop": "completed"}
    training_calls = []
    shared_verification = 0.0
    shared_iterations = 0
    with budget:
        budget.on_fit = capture
        budget.on_ih_step = capture_ih
        budget.on_incumbent = capture_ms if name == "MS-TREE" else None
        if name == "MS-TREE" and current["incumbent"] is not None:
            saved = current["incumbent"]
            checked = verify(case.instance, tree, Decisions.from_dict(saved["decisions"]), saved["profit"],
                             feasibility_tolerance=1e-6)
            if not checked.passed:
                raise ValueError("Archived MS-TREE incumbent did not replay")
        parent = next(iter(data.values()), None)
        initial_rule, inherited_projection = None, None
        if name in (SDV, SDS) and parent:
            choices = [(label, fit) for label, fit in parent["candidates"].items()
                       if fit["verification"] and fit["verification"]["passed"] and fit["rule"]]
            if choices:
                seed_label, seed_fit = max(choices, key=lambda x: x[1]["verification"]["physical"]["recomputed_objective"])
                initial_fit = restore_fit(instance, tree, seed_fit, vector=name == SDV)
                zero = replace(initial_fit, rule=initial_fit.rule.with_zero_inventory_coefficients())
                if verified(zero):
                    capture(zero, "gamma-zero-reference")
                    initial_rule = asdict(zero.rule)
                    inherited_projection = parent["projections"].get(seed_label)
        try:
            if name == "REL-EVAL":
                free = data["V-FREE"]["candidates"].get("V-FREE")
                if free:
                    relaxed = restore_fit(instance, tree, free, vector=True)
                    if verified(relaxed):
                        prices = round_prices(instance, relaxed.solution.decisions)
                        fixed = _solve_lp(instance, tree, options=case.solver, schedule=prices)
                        rep = fixed.attempt.report
                        if fixed.attempt.checked:
                            current["projections"]["argmax"] = {
                                "profit": fixed.verification.recomputed_objective,
                                "report": asdict(rep), "prices": prices, "fit": asdict(fixed)}
                            save()
                        bound = objective(relaxed) if relaxed.solution.report.optimal else None
                        value = fixed.verification.recomputed_objective if fixed.attempt.checked else None
                        stage["details"] = {"relaxation": free, "operational": asdict(fixed.attempt),
                                            "upper_bound": bound, "relaxed_objective": objective(relaxed),
                                            "rounding_loss": bound - value if bound is not None and value is not None
                                            and rep.optimal else None}
                        stage["stop"] = rep.status if rep else "no_operational_solution"
                else:
                    stage["stop"] = "relaxation_unavailable"
            elif name == "MAX-PRICE":
                rule = constant_rule(instance, FeatureScales.unit(instance), "max")
                current["projections"]["max-price"] = project(case, tree, rule, None)
                save()
            elif cache is not None:
                stage = cache["payload"]["stage"]
                training_calls = cache["payload"]["calls"] if imported else []
                shared_verification = cache["payload"]["verification_seconds"] if imported else 0.0
                shared_iterations = cache["payload"]["iterations_started"] if imported else 0
            elif "training_stage" in current:
                stage = current["training_stage"]
            elif name in (SDV, SDS, IH) and not any(
                    fit["verification"] and fit["verification"]["passed"] for fit in parent["candidates"].values()):
                stage["stop"] = "exogenous_unavailable"
            else:
                stage = from_stage()
                if name in FAMILIES or name in REFERENCES:
                    # Keep independently verified incumbents. Large alternating traces are in solver reports.
                    stage["details"] = {key: value for key, value in stage["details"].items()
                                        if key in ("QP", "LB", "UB") and isinstance(value, dict)}
                    stage.pop("calls", None)
                current["training_stage"] = stage
                save()
                if scalar:
                    scalar_core = {"stage": stage, "seconds": budget.elapsed(), "calls": budget.calls[:],
                                   "verification_seconds": budget.verification_seconds,
                                   "iterations_started": budget.iterations_started}
                    record(path_for(directory, "scalar-core", name), core_signature, scalar_core)
        except BudgetExpired:
            stage["stop"] = "budget_exhausted_during_training"

        if name in REFERENCES or name in FAMILIES:
            candidates = {key: fit for key, fit in stage["candidates"].items()
                          if fit["verification"] and fit["verification"]["passed"]}
            if stage["stop"] == "budget_exhausted_during_training" or not candidates:
                candidates.update(current["candidates"])
            if name in FAMILIES:
                candidates_with_recovery(candidates)
            if name in REFERENCES and candidates and name not in candidates:
                candidates[name] = next(iter(candidates.values()))
            stage["candidates"] = candidates
        if name == "TS-COMMIT":
            check = stage["details"].get("verification")
            if check and check["passed"] and stage["details"]["plan"] is not None:
                current["projections"]["commitment"] = {"profit": check["recomputed_objective"],
                                                       "report": stage["details"]["solver"]}
        if name == "MS-TREE":
            check = stage["details"].get("verification")
            if check and check["passed"]:
                capture_ms(Decisions.from_dict(stage["details"]["solution"]["decisions"]),
                           check["recomputed_objective"], None)
            if current["incumbent"]:
                current["projections"]["milp"] = current["incumbent"]

        if inherited_projection and inherited_projection["profit"] is not None:
            gamma_zero = stage["candidates"].get("gamma-zero-reference")
            if gamma_zero and digest(gamma_zero["rule"]) == digest(initial_rule):
                current["projections"].setdefault("gamma-zero-reference",
                    dict(inherited_projection, state_consistent=True, inherited_from=next(iter(data))))
                save()

        budget.projecting = True
        try:
            if name in FAMILIES:
                rows = list(stage["candidates"].items())
                rows.sort(key=lambda r: (r[0] != "gamma-zero-reference", -r[1]["verification"]["physical"]["recomputed_objective"]))
                for index, (label, encoded) in enumerate(rows):
                    if label not in current["projections"]:
                        remaining = budget.require_time()
                        fit = restore_fit(case.instance, tree, encoded, vector=not scalar)
                        if verified(fit) and fit.rule is not None:
                            options = replace(case.solver, time_limit=remaining / (len(rows) - index))
                            current["projections"][label] = project(case, tree, fit.rule, availability(fit),
                                                                    options=options, check_schedule=name in (SDV, SDS))
                            save()
            elif name == IH:
                steps = stage["details"].get("steps") or current["ih"]
                stage["details"]["steps"] = steps
                for index, step in reversed(list(enumerate(steps))):
                    label = f"ih-{index + 1}"
                    if label in current["projections"]:
                        continue
                    pricing = step["pricing"]
                    rule = VectorRule.from_dict(pricing["rule"])
                    prices = {key: tuple(catalog_argmax(catalog, weights, rule.tie_tolerance)[0]
                                         for catalog, weights in zip(rule.prices, rows, strict=True))
                              for key, rows in pricing["weights"].items()}
                    fit = vector_fit(case.instance, tree, case.solver, projected=prices)
                    current["projections"][label] = projection(fit, prices, tree, rule, check_schedule=rule.state_dependent)
                    save()
        except BudgetExpired:
            stage["stop"] += "+projection_budget_exhausted"

    stage["calls"] = training_calls + budget.calls
    stage["budget_calls_before_resume"] = start_call
    stage["shared_scalar_source"] = cache_source if imported else None
    stage["shared_scalar_seconds"] = shared_core
    stage["shared_verification_seconds"] = shared_verification
    stage["incremental_calls"] = budget.calls
    stage["dependency_calls"] = [call for parent in data.values()
                                 for call in (*parent["calls"], *parent["dependency_calls"])]
    stage["dependency_verification_seconds"] = sum(
        p["time"]["verification_seconds"] + p["shared_verification_seconds"] + p["dependency_verification_seconds"]
        for p in data.values())
    stage["dependency_seconds"] = dependencies
    stage["projections"] = current["projections"]
    stage["time"] = budget.metrics()
    stage["iterations"] = max(stage["iterations"], len(current["ih"]))
    stage["iterations_started"] = budget.iterations_started + shared_iterations
    stage["checkpoint"] = resumed_path.name if resumed_path.exists() else None
    disk = record(destination, signature, stage)
    print(f"  IS {name}: {stage['stop']} ({stage['time']['full']:.3f}s)", flush=True)
    return disk


def request_methods(method):
    if method is None:
        return METHODS
    found = {method}
    while True:
        added = {p for m in found for p in PARENTS.get(m, ())}
        if added <= found:
            return tuple(m for m in METHODS if m in found)
        found |= added


def evaluation(directory, case, tree, identity, methods, phase):
    cfg = case.config
    archive = Archive(directory)
    policies = tuple(p for p in cfg["policies"] if p in {OOS.get(m, m) for m in methods})
    if not policies:
        raise ValueError("Selected method has no OOS policy")
    # MS-RH and REL-EVAL-RH do not need a fitted IS reference to execute.
    needed = {p for p in policies if p not in ("MS-RH", "REL-EVAL-RH", "MAX-PRICE", "MIN-PRICE")}
    raw = {}
    for family in needed:
        method_path = path_for(directory, "is", family)
        if not method_path.exists() and phase == "oos":
            # The frozen manifest below already contains all operational inputs.
            continue
        row = read_json(method_path)
        if row["signature"]["run"] != identity:
            raise ValueError(f"Stale training result {method_path}")
        raw[family] = Archive.load(method_path, row["signature"])
    signature = {"run": identity, "policies": policies, "evaluation": evaluation_version(),
                 "training": {k: v["content_hash"] for k, v in raw.items()}}
    key = digest(signature)
    manifest_path = directory / "manifests" / f"{key}.json"
    validation_path = path_for(directory, "validation", key)
    if phase == "validation":
        if validation_path.exists():
            Archive.load(validation_path, signature)
            read_manifest(manifest_path)
            return
        candidates, unavailable, references = {}, {}, {}
        for family in policies:
            try:
                if family in FAMILIES:
                    eligible, _ = verified_portfolio(case.instance, tree, {family: raw[family]}, (family,))
                    candidates.update(eligible)
                else:
                    references.update(frozen_references(case, raw, (family,)))
            except ValueError as exc:
                unavailable[family] = str(exc)
        seeds = cfg["seeds_indexed"]
        chosen, diagnostics = validation_stage(archive, case, candidates, seeds["validation"], seeds["planning_validation"])
        diagnostics["unavailable"] = unavailable
        policies = tuple(f for f in policies if f in chosen or f in references)
        if not policies:
            raise ValueError(f"No verified policy available: {unavailable}")
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        freeze(manifest_path, {"run_id": key, "evaluation_version": signature["evaluation"], "policies": policies,
                               "selected": chosen, "references": references, "seeds": seeds,
                               "validation_panel_hash": diagnostics["panel_hash"], "unavailable": unavailable})
        record(validation_path, signature, diagnostics)
        return
    if not manifest_path.exists():
        raise FileNotFoundError(f"Run validation first for the same policy selection: {manifest_path}")
    Archive.load(validation_path, signature)
    manifest = read_manifest(manifest_path)
    for cap in cfg["online_caps"]:
        online = dict(cfg["online"], branching=online_branching(case.instance.horizon, cap))
        current = replace(case, config=dict(cfg, online=online))
        test_signature = {"validation": signature, "manifest": digest(manifest), "online": online, "cap": cap}
        result_path = path_for(directory, "oos", f"{key}-{cap}")
        if result_path.exists():
            Archive.load(result_path, test_signature)
            continue
        result = run_test(archive, current, manifest_path, key, replay=f"campaign-cap-{cap}")
        result["unavailable"] = manifest.get("unavailable", {})
        if result["panel_hash"] == manifest["validation_panel_hash"]:
            raise ValueError("Validation and test panels coincide")
        record(result_path, test_signature, result)
        print(f"  OOS cap {cap}: {len(result['policies'])} verified policies", flush=True)


def run(directory, phase, method=None, *, reuse_scalar=True):
    cfg = read_checked(directory / "config.json")
    if cfg["id"] != directory.name:
        raise ValueError("Instance identifier does not match its directory")
    case = load_case(cfg)
    phases = ("is", "validation", "oos") if phase == "all" else (phase,)
    methods = request_methods(method)
    identity = {"input": digest(cfg), "training": training_version(),
                "code": fingerprints(("campaign/run_instance.py", "campaign/budget.py",
                                      "src/ato_pricing/solve_context.py", "examples/h35_training.py"))}
    tree = make_tree(case, cfg["seeds_indexed"])
    if digest(asdict(tree)) != cfg["tree"]["tree_hash"]:
        raise ValueError("Reconstructed tree does not match signed input")
    for step in phases:
        label = f"{step}-{method or 'all'}"
        state = directory / "state" / f"{label}.json"
        started = time()
        attempt = {"started": started, "pid": os.getpid(), "identity": identity}
        write(state, dict(attempt, status="running"))
        try:
            if step == "is":
                records = {}
                for name in methods:
                    records[name] = train_method(directory, case, tree, identity, name,
                                                 {p: records[p] for p in PARENTS.get(name, ())},
                                                 reuse_scalar=reuse_scalar)
            elif method not in ("V-FREE", "S-FREE-QP", "S-FREE-UB"):
                evaluation(directory, case, tree, identity, (method,) if method else methods, step)
        except Exception as exc:
            write(state, dict(attempt, status="failed", error=str(exc), traceback=traceback.format_exc(),
                              peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, finished=time()))
            raise
        write(state, dict(attempt, status="completed", finished=time(),
                          peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("instance")
    parser.add_argument("--root", type=Path, default=DEFAULT)
    parser.add_argument("--phase", choices=("all", "is", "validation", "oos"), default="all")
    parser.add_argument("--method", choices=(*METHODS, *OOS.values()))
    parser.add_argument("--no-scalar-reuse", action="store_true")
    args = parser.parse_args()
    from h35_common import safe_name
    directory = args.root / "instances" / safe_name(args.instance)
    with (directory / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        method = {value: key for key, value in OOS.items()}.get(args.method, args.method)
        run(directory, args.phase, method, reuse_scalar=not args.no_scalar_reuse)


if __name__ == "__main__":
    main()
