"""Validate candidates on a sealed split, then replay immutable policies."""

from dataclasses import asdict
from functools import partial
from math import fsum
from time import perf_counter

from ato_pricing.policy_selection import select_validation
from ato_pricing.rel_eval import REL_EVAL_RH, TIE_TOLERANCE, RelEvalRollingHorizon
from ato_pricing.scalar_ldr import constant_rule
from ato_pricing.scalar_rule import ScalarRule
from ato_pricing.simulation import PreAction
from ato_pricing.two_stage import CommitmentPlan
from ato_pricing.vector_rule import FeatureScales, VectorRule
from causal_ldr import aggregate, evaluate_panel
from h35_common import ES, EV, FAMILIES, IH, SDS, SDV, digest, fingerprints, make_panel, read_json, write_json


def evaluation_version():
    files = ("examples/causal_ldr.py", "examples/h35_evaluation.py", "src/ato_pricing/policy_selection.py",
             *(f"src/ato_pricing/{m}.py" for m in ("simulation", "ms_rh", "ldr_rh", "verify", "uncertainty",
                                                  "baseline", "data", "tree", "scalar_rule", "vector_rule",
                                                  "two_stage", "solution", "rel_eval")))
    return {"protocol": "h35-evaluation-v1", "sources": fingerprints(files)}


def describe_rule(family, encoded):
    rule = (VectorRule if family in (EV, SDV, IH) else ScalarRule).from_dict(encoded)
    return rule


def _panel_signature(case, panel, phase, label, frozen):
    return {"phase": phase, "policy": label, "inputs": frozen, "instance": asdict(case.instance),
            "process": asdict(case.process), "solver": asdict(case.solver), "online": case.config["online"],
            "panel_hash": digest(panel), "version": evaluation_version()}


def _summarize(runs, rule):
    totals = aggregate(runs)
    periods = [item for row in runs for item in row["planning"] if item["phase"] == "pre"]
    counts = [p for p in periods if "outside_domain" in p]
    totals["domain_observations"] = sum(len(p["outside_domain"]) for p in counts)
    totals["out_of_domain"] = sum(sum(p["outside_domain"]) for p in counts)
    totals["unit_sum_violations"] = totals["negative_weight_violations"] = None
    if isinstance(rule, VectorRule):
        weights = [w for p in counts for w in p["root_latent"]]
        totals["unit_sum_violations"] = sum(abs(fsum(w) - 1) > rule.simplex_tolerance for w in weights)
        totals["negative_weight_violations"] = sum(min(w) < -rule.simplex_tolerance for w in weights)
    totals["inconsistent_decisions"] = sum(p.get("consistent") is False
                                           for r in runs for p in r["planning"])
    return totals


def _run(case, family, panel, *, rule=None, plan=None, factory=None):
    """The factory hook accepts the same causal policy protocol as the built-ins."""
    online = case.config["online"]
    before = digest(asdict(rule)) if rule is not None else None
    start = perf_counter()
    runs = evaluate_panel(case.instance, case.process, tuple(online["branching"]), case.solver,
                          {family: rule} if rule is not None else {}, plan, panel,
                          names=(family,), max_iterations=online["iterations"],
                          planning_seconds=online["decision_seconds"], online_seconds=online["solve_seconds"],
                          factories={family: factory} if factory is not None else None)[family]
    if rule is not None and digest(asdict(rule)) != before:
        raise ValueError(f"{family}: evaluation changed the frozen coefficients")
    checked = perf_counter()
    assert_replay(case, family, panel, runs)
    summary = _summarize(runs, rule)
    elapsed = perf_counter() - start
    return {"runs": runs, "summary": summary, "wall_seconds": elapsed,
            "archive_reconciliation_seconds": perf_counter() - checked,
            "simulation_verification_and_overhead_seconds": max(0.0, elapsed - summary["mean_online_seconds"] * len(runs)),
            "rule_hash": before}


def assert_replay(case, family, panel, runs):
    catalogs = tuple(p.prices for p in case.instance.products)
    for expected, run in zip(panel, runs, strict=True):
        if expected["trajectory"] != run["trajectory"] or not run["verification"]["passed"]:
            raise ValueError(f"{family}: failed independent trajectory verification")
        rows = run["simulation"]["periods"]
        if digest([r["state"]["shock"] for r in rows]) != digest(expected["shocks"]):
            raise ValueError(f"{family}: the executed shocks differ from the common panel")
        for row in rows:
            if any(price not in catalog for price, catalog in zip(row["state"]["action"]["prices"], catalogs, strict=True)):
                raise ValueError(f"{family}: executed a price outside the common catalog")


def validation_stage(archive, case, candidates, validation_seed, planning_seed):
    """Accept only the validation streams. This function has no test panel input."""
    panel = make_panel(case, "validation", validation_seed, planning_seed)
    selected, validation = {}, {}
    total_wall = new_wall = 0.0
    count, new_count = 0, 0
    for family, rows in candidates.items():
        scores = {}
        entries = {}
        for candidate in rows:
            rule = describe_rule(family, candidate["rule"])
            if digest(asdict(rule)) != candidate["rule_hash"]:
                raise ValueError("Candidate rule changed during serialization")
            signature = _panel_signature(case, panel, "validation", family, candidate["rule_hash"])
            record, source = archive.stage("validation-" + family, signature,
                                           lambda: _run(case, family, panel, rule=rule))
            payload = record["payload"]
            assert_replay(case, family, panel, payload["runs"])
            profits = [r["metrics"]["profit"] for r in payload["runs"]]
            scores[candidate["id"]] = profits
            entries[candidate["id"]] = {
                **candidate, "validation_hash": record["content_hash"],
                "validation_stage": record["signature_hash"], "source": source, "profits": profits,
                "summary": payload["summary"], "wall_seconds": payload["wall_seconds"]}
            total_wall += payload["wall_seconds"]
            count += len(profits)
            if source == "computed":
                new_wall += payload["wall_seconds"]
                new_count += len(profits)
        chosen, criterion = select_validation(rows, scores, case.config["tie_tolerance"])
        selected[family] = dict(chosen, validation_mean=criterion["means"][chosen["id"]])
        validation[family] = {"candidates": entries, "selection": criterion}
        print(f"    validate {family}: {len(rows)} candidates, selected {chosen['method']}", flush=True)
    return selected, {"panel": panel, "panel_hash": digest(panel), "families": validation,
                      "candidate_path_evaluations": count, "new_candidate_path_evaluations": new_count,
                      "wall_seconds_including_reused": total_wall, "new_wall_seconds": new_wall}


def frozen_references(case, train, policies):
    scales = FeatureScales.unit(case.instance)
    references = {}
    for family in policies:
        if family in FAMILIES:
            continue
        description = {"policy": family}
        if family in ("MAX-PRICE", "MIN-PRICE"):
            position = "max" if family == "MAX-PRICE" else "min"
            description["rule"] = asdict(constant_rule(case.instance, scales, position))
        elif family == "TS-COMMIT":
            details = train[family]["payload"]["details"]
            if not details["plan"] or not details["verification"] or not details["verification"]["passed"]:
                raise ValueError(f"No verified TS-COMMIT plan: {details['outcome']}")
            description.update(plan=details["plan"], training_stage=train[family]["content_hash"])
        elif family == IH:
            details = train[family]["payload"]["details"]
            if not details or not details["steps"] or not details["steps"][-1]["pricing"]["passed"]:
                raise ValueError("IH has no verified pricing and operations step")
            description.update(rule=details["steps"][-1]["pricing"]["rule"],
                               training_stage=train[family]["content_hash"])
        elif family == REL_EVAL_RH:
            description.update(training_required=False, validation_selection=False,
                               tie_tolerance=TIE_TOLERANCE,
                               planning_seconds=case.config["online"]["decision_seconds"])
        elif family != "MS-RH":
            raise ValueError(f"Unknown reference {family}")
        if "rule" in description:
            description["rule_hash"] = digest(description["rule"])
        references[family] = description
    return references


def freeze(path, payload):
    if path.exists():
        previous = read_manifest(path)
        # Existing manifests are immutable and may be reused even if timing fields differ elsewhere.
        if digest(previous) != digest(payload):
            raise ValueError(f"{path}: refusing to replace a different frozen policy set")
        return previous
    write_json(path, {"manifest_hash": digest(payload), "manifest": payload})
    return read_manifest(path)


def read_manifest(path):
    record = read_json(path)
    manifest = record["manifest"]
    if record["manifest_hash"] != digest(manifest):
        raise ValueError(f"Corrupted frozen policy manifest {path}")
    for description in (*manifest["selected"].values(), *manifest["references"].values()):
        if "rule" in description and description["rule_hash"] != digest(description["rule"]):
            raise ValueError("An exported rule does not match the manifest")
    return manifest


def run_test(archive, case, path, identity, replay=None):
    """Load verified, frozen choices from disk before accessing the test stream."""
    manifest = read_manifest(path)
    if manifest["run_id"] != identity or manifest["evaluation_version"] != evaluation_version():
        raise ValueError("The frozen manifest belongs to a different configuration or evaluator")
    streams = manifest["seeds"]
    panel = make_panel(case, "test", streams["test"], streams["planning_test"])
    frozen = {**manifest["selected"], **manifest["references"]}
    policies = {}
    for family in manifest["policies"]:
        description = frozen[family]
        rule = describe_rule(family, description["rule"]) if "rule" in description else None
        plan = (CommitmentPlan(tuple(PreAction(**row) for row in description["plan"]["actions"]))
                if "plan" in description else None)
        factory = (partial(RelEvalRollingHorizon, planning_seconds=description["planning_seconds"])
                   if family == REL_EVAL_RH else None)
        signature = _panel_signature(case, panel, "test", family, digest(description))
        signature.update(manifest_hash=digest(manifest), replay=replay)
        record, source = archive.stage("test-" + family, signature,
                                       lambda: _run(case, family, panel, rule=rule, plan=plan, factory=factory))
        data = record["payload"]
        assert_replay(case, family, panel, data["runs"])
        policies[family] = {**data, "stage_hash": record["signature_hash"], "payload_hash": record["content_hash"],
                            "archive_source": source}
    return {"manifest_hash": digest(manifest), "panel": panel, "panel_hash": digest(panel),
            "policies": policies, "replay": replay, "verified": True}
