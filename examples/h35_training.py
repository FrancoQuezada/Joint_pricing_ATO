"""Invoke the existing H3 solvers and replay every eligible training candidate."""

from dataclasses import asdict, replace
from math import fsum
from time import perf_counter

from ato_pricing.baseline import SolveOptions, SolveReport, SolveResult, build_model, solve
from ato_pricing.ldr_diagnostics import feature_ranks
from ato_pricing.scalar_ldr import ScalarFit, _fit as scalar_fit, check_price_interval, train_ao, train_free_scalar, train_qp
from ato_pricing.scalar_rule import ScalarRule
from ato_pricing.scalar_verify import verify_scalar
from ato_pricing.sd_scalar_ldr import train_sd_scalar
from ato_pricing.solution import Decisions
from ato_pricing.two_stage import train_ts_commit
from ato_pricing.vector_ih import train_ih
from ato_pricing.vector_ldr import VectorFit, _fit as vector_fit, free_relaxation, train_e, train_sd
from ato_pricing.vector_rule import FeatureScales, VectorRule
from ato_pricing.vector_verify import verify_vector
from ato_pricing.verify import verify
from h341_common import TOLERANCE, certificate, loss_interval, rebind_scalar, select, timed, verified
from h341_experiment import upper
from h35_common import ES, EV, FAMILIES, IH, SDS, SDV, digest, fingerprints, runtime_signature

SCALAR_KINDS = (ES, SDS, "S-FREE-QP", "S-FREE-UB")


def training_version():
    modules = ("baseline", "data", "tree", "uncertainty", "solution", "scalar_ldr", "sd_scalar_ldr",
               "vector_ldr", "vector_ih", "scalar_rule", "vector_rule", "verify", "vector_verify",
               "scalar_verify", "two_stage")
    return {"protocol": "h35-training-v1", "runtime": runtime_signature(),
            "sources": fingerprints(tuple(f"src/ato_pricing/{m}.py" for m in modules))}


def scalar_instance(instance):
    return replace(instance, products=tuple(replace(p, prices=tuple(dict.fromkeys((p.prices[0], p.prices[-1]))))
                                            for p in instance.products))


def objective(fit):
    return fit.verification.physical.recomputed_objective


def _fit_rows(candidates):
    return {name: asdict(fit) for name, fit in candidates if fit is not None}


def _stage_result(wall, calls, candidates, details=None, *, iterations=0, stop="completed"):
    reports = [asdict(report) for report in calls if report is not None]
    construction = fsum(r["construction_seconds"] for r in reports)
    solver = fsum(r["wall_seconds"] for r in reports)
    return {"wall_seconds": wall, "calls": reports, "iterations": iterations, "stop": stop,
            "construction_seconds": construction, "solver_seconds": fsum(r["solver_seconds"] for r in reports),
            "verification_and_overhead_seconds": max(0.0, wall - construction - solver),
            "candidates": _fit_rows(candidates), "details": details or {}}


def _vector_stage(name, instance, tree, options, settings, dependencies, *, compact=False):
    block = replace(options, time_limit=settings["block_seconds"])
    start = perf_counter()
    if name == EV:
        fit = train_e(instance, tree, options)
        return _stage_result(perf_counter() - start, [fit.solution.report], [(EV, fit)],
                             stop=fit.solution.report.status)
    if name == "V-FREE":
        fit = free_relaxation(instance, tree, options)
        return _stage_result(perf_counter() - start, [fit.solution.report], [(name, fit)],
                             stop=fit.solution.report.status)
    e = restore_fit(instance, tree, dependencies[EV]["candidates"][EV], vector=True)
    if not verified(e):
        return _stage_result(perf_counter() - start, [], [], stop="exogenous_unavailable")
    if name == SDV:
        ao = train_sd(instance, tree, e, block, max_iterations=settings["vector_iterations"])
        choices = [("gamma-zero-reference", ao.initial)]
        choices.extend((f"block-{s.block}-{s.iteration}", s.result) for s in ao.steps if s.accepted)
        calls = [s.result.solution.report for s in ao.steps]
        return _stage_result(perf_counter() - start, calls, choices, None if compact else asdict(ao),
                             iterations=max((s.iteration for s in ao.steps), default=0), stop=ao.stop_reason)
    ih = train_ih(instance, tree, e, block, max_iterations=settings["ih_iterations"], retain_partial=True)
    calls = [r for s in ih.steps for r in (s.pricing.report, s.operations.solution.report)]
    if ih.interrupted_pricing:
        calls.append(ih.interrupted_pricing.report)
    if ih.interrupted_operations:
        calls.append(ih.interrupted_operations.solution.report)
    if ih.projected:
        calls.append(ih.projected.solution.report)
    return _stage_result(perf_counter() - start, calls, [], asdict(ih), iterations=len(ih.steps), stop=ih.stop_reason)


def _scalar_stage(name, instance, tree, options, settings, seed, dependencies, *, compact=False):
    start = perf_counter()
    block = replace(options, time_limit=settings["block_seconds"])
    interval = check_price_interval(instance, tree)
    if name.startswith("S-FREE"):
        if not interval.compatible:
            return _stage_result(perf_counter() - start, [], [], asdict(interval), stop="inapplicable_clipped_demand")
        fit = train_free_scalar(instance, tree, name.split("-")[-1], options)
        return _stage_result(perf_counter() - start, [fit.solution.report], [(name, fit)],
                             asdict(interval), stop=fit.solution.report.status)
    if name == ES:
        calls, outcomes, details = [], [], {}
        iterations = 0
        for method in settings["exogenous_scalar_methods"]:
            if method == "AO":
                runs = train_ao(instance, tree, block, max_iterations=settings["exogenous_scalar_iterations"],
                                positions=tuple(settings["exogenous_initializations"]))
                calls.extend(r.initial.solution.report for r in runs)
                calls.extend(s.block.solution.report for r in runs for s in r.steps)
                iterations += sum(len({s.iteration for s in r.steps}) for r in runs)
                outcomes.extend((f"AO/{r.initialization}", r.best) for r in runs)
                if not compact:
                    details[method] = list(map(asdict, runs))
            elif interval.compatible:
                fit = train_qp(instance, tree, method, options)
                calls.append(fit.solution.report)
                outcomes.append((method, fit))
                details[method] = asdict(fit)
            else:
                details[method] = {"status": "inapplicable_clipped_demand", "interval": asdict(interval)}
        return _stage_result(perf_counter() - start, calls, outcomes, details, iterations=iterations)
    candidates = [(label, restore_fit(instance, tree, fit, vector=False))
                  for label, fit in dependencies[ES]["candidates"].items()]
    _, initial = select(candidates, objective)
    if initial is None:
        return _stage_result(perf_counter() - start, [], [], stop="exogenous_unavailable")
    reopt = scalar_fit(instance, tree, block, "operation", rule=initial.rule, fixed_prices=initial.prices)
    if verified(reopt) and objective(reopt) >= objective(initial) - TOLERANCE:
        initial = reopt
    sd = train_sd_scalar(instance, tree, initial, block, seed=seed, perturbation=settings["inventory_perturbation"],
                         max_iterations=settings["state_scalar_iterations"],
                         methods=tuple(settings["state_scalar_methods"]),
                         initializations=tuple(settings["state_initializations"]))
    zero = sd.initializations[0].fit
    outcomes = [("gamma-zero-reference", zero),
                *((f"recovery/{i.name}", i.fit) for i in sd.initializations[1:]),
                *((f"{r.method}/{r.initialization}", r.best) for r in sd.runs)]
    calls = [reopt.solution.report, *(i.fit.solution.report for i in sd.initializations[1:])]
    calls.extend(b.fit.solution.report for r in sd.runs for i in r.iterations for b in (*i.operational, i.pricing))
    return _stage_result(perf_counter() - start, calls, outcomes,
                         None if compact else {"sd": asdict(sd), "initial_operation": asdict(reopt)},
                         iterations=sum(len(r.iterations) for r in sd.runs))


def _reference_stage(name, instance, tree, options, training_seed):
    if name == "TS-COMMIT":
        fit, wall = timed(train_ts_commit, instance, tree, training_seed=training_seed, options=options)
        return _stage_result(wall, [fit.solver], [], asdict(fit), stop=fit.outcome)
    start = perf_counter()
    with build_model(instance, tree) as model:
        result = solve(model, options)
    check = None if result.decisions is None else verify(instance, tree, result.decisions, result.report.objective)
    details = {"solution": asdict(result), "verification": asdict(check) if check is not None else None}
    return _stage_result(perf_counter() - start, [result.report], [], details, stop=result.report.status)


def train_portfolio(archive, case, tree, seeds, policies, *, allow_compute=True):
    """Checkpoint each relevant family and reference independently."""
    version = training_version()
    settings = case.config["training"]
    required = set(policies)
    if required.intersection((SDV, IH)):
        required.add(EV)
    if EV in required:
        required.add("V-FREE")
    if SDS in required:
        required.add(ES)
    if ES in required:
        required.update("S-FREE-" + method for method in settings["scalar_free_methods"])
    if required.intersection(("MS-RH", "TS-COMMIT", *FAMILIES)):
        required.add("MS-TREE")
    plan = (EV, SDV, "V-FREE", IH, ES, SDS, "S-FREE-QP", "S-FREE-UB", "MS-TREE", "TS-COMMIT")
    dependencies = {SDV: (EV,), IH: (EV,), SDS: (ES,)}
    records, sources = {}, {}
    tree_data = asdict(tree)
    for name in plan:
        if name not in required:
            continue
        scalar = name in SCALAR_KINDS
        instance = scalar_instance(case.instance) if scalar else case.instance
        parents = dependencies.get(name, ())
        training_deps = {p: records[p]["payload"] for p in parents}
        signature = {"version": version, "method": name, "instance": asdict(instance),
                     "process": asdict(case.process), "tree_hash": digest(tree_data), "training_seed": seeds["training"],
                     "solver": asdict(case.solver), "settings": settings,
                     "initialization_seed": seeds["initialization"] if name == SDS else None,
                     "dependencies": {p: records[p]["content_hash"] for p in parents}}
        if name in ("TS-COMMIT", "MS-TREE"):
            def compute():
                return _reference_stage(name, instance, tree, case.solver, seeds["training"])
        elif scalar:
            def compute():
                return _scalar_stage(name, instance, tree, case.solver, settings, seeds["initialization"], training_deps)
        else:
            def compute():
                return _vector_stage(name, instance, tree, case.solver, settings, training_deps)
        record, source = archive.stage("train-" + name, signature, compute if allow_compute else None)
        records[name], sources[name] = record, source
        print(f"    train {name}: {source} ({record['payload']['stop']})", flush=True)
    return records, sources


def restore_fit(instance, tree, data, *, vector):
    """Rebuild the typed fit and reverify its operations and rule from archived actions."""
    result = data["solution"]
    report = SolveReport(**dict(result["report"], options=SolveOptions(**result["report"]["options"])))
    decisions = Decisions.from_dict(result["decisions"]) if result["decisions"] is not None else None
    rule_cls = VectorRule if vector else ScalarRule
    rule = rule_cls.from_dict(data["rule"]) if data["rule"] is not None else None
    if rule is not None and not vector:
        rule = rebind_scalar(rule, instance)
    check = None
    if decisions is not None and data["verification"] is not None:
        value = data["verification"]["physical"]["recomputed_objective"]
        if vector:
            check = verify_vector(instance, tree, decisions, value, data["availability"], rule)
        else:
            bound = data["method"] if data["method"] in ("LB", "UB") else None
            check = verify_scalar(instance, tree, decisions, data["prices"], value, rule=rule, bound=bound,
                                  lost_sales=data["lost_sales"], optimized_objective=report.objective)
    cls = VectorFit if vector else ScalarFit
    return cls(**dict(data, rule=rule, verification=check, solution=SolveResult(report, decisions)))


def verified_portfolio(instance, tree, records, policies):
    fits, candidates = {}, {}
    for family in FAMILIES:
        if family not in records:
            continue
        vector = family in (EV, SDV)
        verified_rows = []
        for name, data in records[family]["payload"]["candidates"].items():
            fit = restore_fit(instance, tree, data, vector=vector)
            if not verified(fit):
                if data["verification"] and data["verification"]["passed"]:
                    raise ValueError(f"{family}/{name}: training replay changed from the archived result")
                continue
            if fit.rule is None:
                continue
            if fit.binary_variables or fit.integer_variables:
                raise ValueError("An LDR training candidate contains discrete variables")
            key = f"{family}/{name}"
            rule = asdict(fit.rule)
            verified_rows.append({"id": key, "method": name, "rule": rule, "rule_hash": digest(rule),
                                  "training_objective": objective(fit), "fit_hash": digest(data),
                                  "gamma_zero_reference": name == "gamma-zero-reference",
                                  "training_stage": records[family]["content_hash"]})
            fits[key] = fit
        if family in policies:
            if not verified_rows or family in (SDV, SDS) and not any(r["gamma_zero_reference"] for r in verified_rows):
                raise ValueError(f"{family}: no eligible candidates or missing gamma-zero reference")
            candidates[family] = verified_rows
    return candidates, fits


def _common_bound(rows):
    return min((x for x in rows if x[0] is not None), default=(None, None))


def training_quality(case, tree, records, fits, selection):
    """Certificates of the selected rule and the best verified fit of each family."""
    method_stage = {n: r["payload"] for n, r in records.items()}
    full_rank = all(r.full_row_rank for r in feature_ranks(tree, FeatureScales.unit(case.instance)))
    interval = check_price_interval(case.instance, tree)
    lower = {}
    for family in FAMILIES:
        lower[family] = max((objective(f) for key, f in fits.items() if key.startswith(family + "/")), default=None)

    def call_upper(method, report=None):
        stage = method_stage.get(method, {})
        if report is None:
            reports = stage.get("calls", [])
            report = reports[-1] if reports else None
        return upper(report, checked=bool(report and report["has_incumbent"]))

    def ref_value(method):
        data = method_stage.get(method, {}).get("candidates", {}).get(method)
        if data and data["verification"] and data["verification"]["passed"]:
            fit = restore_fit(case.instance, tree, data, vector=method == "V-FREE")
            if not verified(fit):
                raise ValueError(f"{method} failed independent replay")
            return objective(fit)
        return None

    vector_u = call_upper("V-FREE")
    vector_free = certificate(ref_value("V-FREE"), vector_u, "V-FREE", "free_vector_tree")
    scalar_u, scalar_source = _common_bound([(call_upper("S-FREE-QP"), "S-FREE-QP"),
                                             (call_upper("S-FREE-UB"), "S-FREE-UB")])
    scalar_lower = max((x for x in (ref_value("S-FREE-QP"), ref_value("S-FREE-UB"), lower[ES], lower[SDS])
                        if x is not None), default=None)
    scalar_free = certificate(scalar_lower, scalar_u, scalar_source, "free_scalar_tree")
    e_scalar_bounds = [(scalar_u, scalar_source)]
    for name in ("QP", "UB"):
        row = method_stage.get(ES, {}).get("details", {}).get(name, {})
        report = row.get("solution", {}).get("report")
        if report is not None:
            e_scalar_bounds.append((call_upper(ES, report), f"E-LDR-S-{name}"))
    e_u, e_source = _common_bound(e_scalar_bounds)
    allow_transfer = full_rank and interval.compatible
    ev_u, ev_source = _common_bound([(call_upper(EV), EV), (vector_u, "V-FREE")])
    ceilings = {EV: (ev_u, ev_source, "exogenous_vector_tree"),
                SDV: (vector_u, "V-FREE", "joint_vector_tree"),
                ES: (e_u, e_source, "exogenous_scalar_tree"),
                SDS: (e_u, e_source, "joint_scalar_tree") if allow_transfer
                else (scalar_u, scalar_source, "joint_scalar_tree")}
    free = {EV: vector_free, SDV: vector_free, ES: scalar_free, SDS: scalar_free}
    quality = {}
    for family, candidate in selection.items():
        fit = fits[candidate["id"]]
        rule = fit.rule
        prices = {n.id: rule.select(n.period, n.history, availability(fit)[n.id]).prices for n in tree.pre}
        block = replace(case.solver, time_limit=case.config["training"]["block_seconds"])
        projection = (vector_fit(case.instance, tree, block, projected=prices) if family in (EV, SDV)
                      else scalar_fit(case.instance, tree, block, "projected", fixed_prices=prices))
        if not verified(projection):
            projected = None
        else:
            projected = objective(projection)
        bound = certificate(lower[family], *ceilings[family])
        selected_bound = certificate(objective(fit), *ceilings[family])
        quality[family] = {"selected": objective(fit), "best_incumbent": lower[family],
                           "selected_certificate": selected_bound, "family_certificate": bound,
                           "projection": {"value": projected, "call": asdict(projection.solution.report),
                                          "seconds": projection.wall_seconds, "scope": "fixed_prices_on_training_tree"},
                           "loss": loss_interval(free[family], bound), **dimensions(rule)}
    gains = {}
    for e, sd in ((EV, SDV), (ES, SDS)):
        if e not in quality or sd not in quality:
            continue
        loss = quality[e]["loss"]["exact"]
        improvement = lower[sd] - lower[e]
        gains[sd] = {"best_incumbent_gain": improvement, "fraction_recovered": improvement / loss
                     if loss is not None and loss > TOLERANCE else None}
    return {"families": quality, "free_vector": vector_free, "free_scalar": scalar_free,
            "scalar_bound_transfer": allow_transfer, "gains": gains}


def availability(fit):
    return fit.availability if isinstance(fit, VectorFit) else fit.verification.availability


def dimensions(rule):
    if isinstance(rule, VectorRule):
        nominal = sum(1 + len(c.beta) + len(c.gamma) for stage in rule.coefficients for row in stage for c in row)
        independent = sum((len(row) - 1) * (1 + len(row[0].beta) + len(row[0].gamma))
                          for stage in rule.coefficients for row in stage)
    else:
        nominal = independent = sum(1 + len(c.beta) + len(c.gamma) for stage in rule.coefficients for c in stage)
    return {"nominal_coefficients": nominal, "independent_coefficients": independent}
