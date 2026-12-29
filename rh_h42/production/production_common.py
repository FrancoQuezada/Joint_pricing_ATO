"""Shared input and archive conventions for the H4.2 production experiment."""

import argparse
from contextlib import contextmanager
import fcntl
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), *(str(ROOT / sub) for sub in ("src", "campaign", "examples"))]

from common import Archive, THREADS, environment, read_json, write
from h35_common import fingerprints, runtime_signature, write_json
from ato_pricing.data import Instance, Product, Receipt
from ato_pricing.rh_fixed import METHODS, digest
from ato_pricing.rh_subtree import VERSION as POLICY_VERSION
from ato_pricing.uncertainty import IIDProcess

VERSION = "h42-production-v1"
DEFAULT = ROOT / "rh_h42/production/data"
CONFIG = ROOT / "configs/h4_2_production.json"
SCRIPT_DIR = Path(__file__).resolve().parent
PILOT = ROOT / "rh_h42/results/thirty_periods/summary.json"


def parser(description):
    result = argparse.ArgumentParser(description=description)
    result.add_argument("--root", type=Path, default=DEFAULT)
    return result


def pack(signature, payload):
    return {"signature": signature, "signature_hash": digest(signature),
            "payload": payload, "content_hash": digest(payload)}


def checked(path, signature):
    return Archive.load(path, signature)["payload"]


def seal(path, signature, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not write_json(path, pack(signature, payload), exclusive=True):
        if digest(checked(path, signature)) != digest(payload):
            raise ValueError(f"Existing immutable record differs: {path}")


def manifest(root):
    path = root / "instances.json"
    signature = read_json(path)["signature"]
    data = checked(path, signature)
    if signature != {"version": VERSION, "inputs": digest(data)}:
        raise ValueError(f"Invalid campaign manifest {path}")
    return data


def load_model(manifest, cell):
    config = manifest["settings"]
    physical = manifest["physical"]
    return (Instance(**dict(physical, horizon=config["simulation_periods"],
                            products=tuple(Product(**row) for row in physical["products"]),
                            initial_pipeline=tuple(Receipt(**r) for r in physical["initial_pipeline"]))),
            IIDProcess(**manifest["laws"][cell["environment"]]))


def select(data, cell=None, replica=None):
    return [task for task in data["instances"] if (cell is None or task["cell"] == cell)
            and (replica is None or task["replica"] == replica)]


def directory(root, task):
    return root / "runs" / task["id"]


def runtime():
    modules = ("baseline", "data", "ms_rh", "rel_eval", "rh_fixed", "rh_subtree", "simulation",
               "solution", "solve_context", "tree", "uncertainty", "vector_rule", "verify")
    sources = (*(f"src/ato_pricing/{name}.py" for name in modules),
               "examples/h35_common.py", "campaign/common.py",
               "rh_h42/production/production_common.py", "rh_h42/production/run_instance.py")
    import cplex
    with cplex.Cplex() as engine:
        versions = dict(runtime_signature(), cplex_runtime=engine.get_version())
    return {"versions": versions, "sources": fingerprints(sources)}


def run_signature(data, identity):
    return {"version": VERSION, "policy": POLICY_VERSION, "inputs": digest(data), "execution": identity}


def make_run_header(root, data):
    signature = run_signature(data, runtime())
    seal(root / "execution.json", signature, signature)
    return signature


def read_run_header(root, data):
    path = root / "execution.json"
    key = read_json(path)["signature"]
    if key != run_signature(data, key["execution"]) or key != checked(path, key):
        raise ValueError(f"Incompatible campaign execution {path}")
    return key


def record_key(signature, task, method=None, period=None, previous=None):
    return {"execution": digest(signature), "instance": task["id"], "method": method,
            "period": period, "previous": previous}


def read_prefix(folder, task, method, signature, n):
    location = folder / method
    paths = sorted(location.glob("period-*.json.gz"))
    periods, predecessor = [], None
    if len(paths) > n:
        raise ValueError(f"Too many checkpoints in {location}")
    for t, path in enumerate(paths, 1):
        if path.name != f"period-{t:02d}.json.gz":
            raise ValueError(f"Nonconsecutive checkpoints in {location}")
        payload = checked(path, record_key(signature, task, method, t, predecessor))
        if payload["ledger"]["state"]["before"]["period"] != t:
            raise ValueError(f"Period mismatch in {path}")
        periods.append(payload)
        predecessor = digest(payload)
    return periods, predecessor


@contextmanager
def lock(folder):
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / ".lock").open("a") as file:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def locked(folder):
    path = folder / ".lock"
    if not path.exists():
        return False
    with path.open() as file:
        try:
            fcntl.flock(file, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def memory(pid):
    path = Path(f"/proc/{pid}/status")
    try:
        values = {row.split(":", 1)[0]: int(row.split()[1])
                  for row in path.read_text().splitlines() if row.startswith(("VmRSS:", "VmHWM:"))}
    except (FileNotFoundError, ProcessLookupError, PermissionError):
        return {}
    return {"rss_kib": values.get("VmRSS"), "peak_rss_kib": values.get("VmHWM")}
