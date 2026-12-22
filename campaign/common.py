"""Campaign inputs and per-instance artifact conventions."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "examples")]

from h35_common import Archive, digest, read_json, write_json

DEFAULT = ROOT / "campaign" / "production"
METHODS = ("V-FREE", "MS-TREE", "TS-COMMIT", "REL-EVAL", "E-LDR-V", "SD-LDR-V-AO",
           "E-LDR-S", "SD-LDR-S", "IH-V-MANUSCRIPT-v0", "MAX-PRICE", "S-FREE-QP", "S-FREE-UB")
REFERENCES = {"V-FREE", "S-FREE-QP", "S-FREE-UB"}
PARENTS = {"REL-EVAL": ("V-FREE",), "SD-LDR-V-AO": ("E-LDR-V",),
           "SD-LDR-S": ("E-LDR-S",), "IH-V-MANUSCRIPT-v0": ("E-LDR-V",)}
OOS = {"MS-TREE": "MS-RH", "REL-EVAL": "REL-EVAL-RH"}
THREADS = dict.fromkeys(("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
                         "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "BLIS_NUM_THREADS",
                         "NUMBA_NUM_THREADS"), "1")


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json(path, data)


def seal(path, payload):
    if path.exists():
        return Archive.load(path, payload)
    record = {"signature": payload, "signature_hash": digest(payload),
              "payload": payload, "content_hash": digest(payload)}
    write(path, record)
    return record


def read_checked(path):
    record = read_json(path)
    if record["signature_hash"] != record["content_hash"]:
        raise ValueError(f"Sealed input differs from its signature: {path}")
    return Archive.load(path, record["signature"])["payload"]


def selected(root, case=None, replica=None):
    rows = read_checked(root / "index.json")
    return [row for row in rows if (case is None or row["case"] == case)
            and (replica is None or row["replica"] == replica)]


def environment():
    return dict(os.environ, **THREADS)
