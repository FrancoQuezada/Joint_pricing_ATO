"""Input, reproducible random streams and content-addressed artifacts for H3.5."""

from dataclasses import asdict, dataclass, replace
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
from platform import python_version
from random import Random
import re
from tempfile import NamedTemporaryFile

from ato_pricing.baseline import SolveOptions
from ato_pricing.data import Instance, Product, Receipt, Shock, nonnegative, positive_int
from ato_pricing.rel_eval import REL_EVAL_RH
from ato_pricing.tree import ScenarioTree
from ato_pricing.uncertainty import FiniteProcess, IIDProcess, ShockStreams, indexed_seed, sample_path
from ato_pricing.vector_ih import METHOD as IH
from h341_common import grid, read_json

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "configs/h3_5.json"
RESULTS = ROOT / "results/h3_5"
EV, SDV, ES, SDS = "E-LDR-V", "SD-LDR-V-AO", "E-LDR-S", "SD-LDR-S"
FAMILIES = (EV, SDV, ES, SDS)
REFERENCES = ("MS-RH", "TS-COMMIT", "MAX-PRICE", "MIN-PRICE", IH)
DEFAULT_POLICIES = (*FAMILIES, *REFERENCES)
SUPPORTED_POLICIES = (*DEFAULT_POLICIES, REL_EVAL_RH)


def digest(value):
    canonical = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return sha256(canonical.encode()).hexdigest()


def write_json(path, payload, *, exclusive=False):
    """Write atomically even if several runs share the result directory."""
    data = json.dumps(payload, allow_nan=False, separators=(",", ":"), ensure_ascii=False).encode() + b"\n"
    if path.suffix == ".gz":
        data = gzip.compress(data, mtime=0)
    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(data)
            file.flush()
            if exclusive:
                try:
                    os.link(temporary, path)
                except FileExistsError:
                    return False
            else:
                temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    return True


def fingerprints(files):
    return {f: sha256((ROOT / f).read_bytes()).hexdigest() for f in files}


def runtime_signature():
    import cplex
    import docplex

    return {"python": python_version(), "docplex": docplex.__version__, "cplex_api": cplex.__version__}


def safe_name(label):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", label):
        raise ValueError(f"Invalid experiment identifier {label!r}")
    return label


@dataclass(frozen=True)
class Case:
    name: str
    instance: Instance
    process: IIDProcess | FiniteProcess
    solver: SolveOptions
    branching: tuple[int, ...]
    config: dict


def _generate_components(physical, draws, seed):
    data = dict(physical)
    for field in ("purchase_cost", "holding_cost", "initial_inventory"):
        if field in draws:
            bounds = draws[field]
            if len(bounds) != len(data["bom"]):
                raise ValueError(f"{field} needs one interval per component")
            rng = Random(indexed_seed(seed, field))
            data[field] = [rng.uniform(low, high) for low, high in bounds]
    unknown = set(draws) - {"purchase_cost", "holding_cost", "initial_inventory"}
    if unknown:
        raise ValueError(f"Unsupported structural draws: {sorted(unknown)}")
    return data


def load_cases(path):
    conf = read_json(path)
    base = read_json(path.parent / conf["base"]) if "base" in conf else {}
    validate_settings(conf)
    cases = {}
    for name, changes in conf["cases"].items():
        safe_name(name)
        physical = {**base.get("instance", {}), **conf.get("instance", {}), **changes.get("instance", {})}
        draws = changes.get("structural_draws", conf.get("structural_draws", {}))
        physical = _generate_components(physical, draws, conf["seeds"]["instance"])
        physical["initial_pipeline"] = tuple(Receipt(**r) for r in physical.get("initial_pipeline", ()))
        products = [Product(**p) for p in physical["products"]]
        if "catalog_size" in changes:
            products = [replace(p, prices=grid(p.prices[0], p.prices[-1], changes["catalog_size"]))
                        for p in products]
        instance = Instance(**dict(physical, products=tuple(products)))
        law = {**base.get("process", {}), **conf.get("process", {}), **changes.get("process", {})}
        kind = law.pop("kind", "iid")
        if kind == "finite":
            process = FiniteProcess(tuple(tuple((Shock(**entry["shock"]), entry["probability"]) for entry in stage)
                                          for stage in law["stages"]))
            if len(process.stages) != instance.horizon:
                raise ValueError("A finite process needs the same horizon as the instance")
        elif kind == "iid":
            process = IIDProcess(**law)
        else:
            raise ValueError(f"Unknown existing process kind {kind!r}")
        options = SolveOptions(**{**base.get("solver", {}), **conf.get("solver", {}), **changes.get("solver", {})})
        branching = tuple(changes.get("branching", base.get("branching", ())))
        online = dict(conf["online"], **changes.get("online", {}))
        if instance.horizon != len(branching) or instance.horizon != len(online["branching"]):
            raise ValueError("Both branching vectors must cover the entire horizon")
        for factor in (*branching, *online["branching"]):
            positive_int(factor, "Branching factor")
        if not (online["solve_seconds"] > 0 and online["decision_seconds"] > 0):
            raise ValueError("Online time limits must be positive")
        positive_int(online["iterations"], "RH-ITER iterations")
        effective = dict(conf, online=online, input_process_kind=kind, structural_draws=draws)
        cases[name] = Case(name, instance, process, options, branching, effective)
    return cases


def validate_settings(conf):
    seeds = [*conf["training_seeds"], *(conf["seeds"][role] for role in
                                       ("instance", "validation", "test", "planning", "initialization"))]
    if not conf["training_seeds"] or any(type(s) is not int for s in seeds) or len(set(seeds)) != len(seeds):
        raise ValueError("Training seeds and independent role roots must be distinct integers")
    for key in ("validation_paths", "test_paths"):
        positive_int(conf[key], key)
    nonnegative(conf["tie_tolerance"], "Validation tie tolerance")
    if not 0 < conf["confidence"] < 1:
        raise ValueError("Confidence level must be between zero and one")
    if not conf["policies"] or set(conf["policies"]) - set(SUPPORTED_POLICIES):
        raise ValueError("Invalid configured policy list")
    allowed = {"exogenous_scalar_methods": ("QP", "AO", "LB", "UB"),
               "state_scalar_methods": ("AO-LP", "AO-QP", "AO-CVX"),
               "exogenous_initializations": ("min", "mid", "max"),
               "state_initializations": ("E-gamma-zero", "negative", "perturbed"),
               "scalar_free_methods": ("QP", "UB")}
    training = conf["training"]
    for key, names in allowed.items():
        values = training[key]
        if len(set(values)) != len(values) or set(values) - set(names):
            raise ValueError(f"Invalid configured list {key}")
    if "E-gamma-zero" not in training["state_initializations"]:
        raise ValueError("The zero-gamma starting solution must be retained")
    for key in ("vector_iterations", "exogenous_scalar_iterations", "state_scalar_iterations", "ih_iterations"):
        positive_int(training[key], key)
    if training["block_seconds"] <= 0:
        raise ValueError("Block time limit must be positive")
    nonnegative(training["inventory_perturbation"], "Inventory perturbation")


def split_seeds(case, seed):
    roots = case.config["seeds"]
    # The catalog is absent from the random-stream scope. A change of catalog
    # preserves the same sampled information structure and panel.
    scope = (asdict(case.process), case.instance.horizon)
    scope_key = digest(scope)
    result = {"instance": roots["instance"], "training": seed,
              "initialization": indexed_seed(roots["initialization"], seed, scope_key)}
    for phase in ("validation", "test"):
        result[phase] = indexed_seed(roots[phase], phase, seed, scope_key)
        result["planning_" + phase] = indexed_seed(roots["planning"], phase, seed, scope_key)
    return result


def make_tree(case, seeds):
    return ScenarioTree.sampled(case.instance.horizon, case.branching, case.process, ShockStreams(seeds["training"]))


def make_panel(case, phase, sample_seed, planning_seed):
    stream = ShockStreams(sample_seed)
    count = case.config[f"{phase}_paths"]
    return [{"trajectory": i, "shocks": [asdict(x) for x in sample_path(case.process, case.instance.horizon, stream)],
             "planning_seed": indexed_seed(planning_seed, "trajectory", i)}
            for i in range(1, count + 1)]


class Archive:
    """Atomic files with a signature check and a separate payload integrity check."""

    def __init__(self, directory, source=None):
        self.directory = directory
        self.source = source

    @staticmethod
    def load(path, signature):
        record = read_json(path)
        if record["signature_hash"] != digest(signature) or digest(record["signature"]) != digest(signature):
            raise ValueError(f"Incompatible archive {path}")
        if record["content_hash"] != digest(record["payload"]):
            raise ValueError(f"Corrupted archive {path}")
        return record

    def stage(self, name, signature, compute=None, *, reuse=True):
        identity = digest(signature)
        relative = Path("objects") / safe_name(name) / f"{identity}.json.gz"
        path = self.directory / relative
        if path.is_file():
            return self.load(path, signature), "local"
        if reuse and self.source is not None and (self.source / relative).is_file():
            record = self.load(self.source / relative, signature)
            path.parent.mkdir(parents=True, exist_ok=True)
            if write_json(path, record, exclusive=True):
                return record, "imported"
            return self.load(path, signature), "local"
        if compute is None:
            raise FileNotFoundError(f"No compatible archived stage for {name} ({identity[:12]})")
        payload = compute()
        record = {"signature": signature, "signature_hash": identity, "payload": payload,
                  "content_hash": digest(payload)}
        path.parent.mkdir(parents=True, exist_ok=True)
        if write_json(path, record, exclusive=True):
            return record, "computed"
        return self.load(path, signature), "local"
