"""Paso 1a: diagnóstico de los fallos de la fase IS de una campaña.

Solo lectura sobre la raíz de datos de la campaña. Para cada instancia:
  - estado de la fase IS y último método registrado en run.log;
  - método que lanzó la excepción y archivo/línea de origen;
  - para el método caído, reconstruye cada candidato verificado de su checkpoint
    con restore_fit (la misma vía que run_instance.train_method) y mide el mínimo
    de la disponibilidad pre-decisión que se pasa a rule.select en project().

Uso:  PYTHONPATH=src:campaign:examples python3 analisis/01_fallos_is.py --campana c1
Salidas: <carpeta de la campaña>/out/01_fallos_is.csv y 01_fallos_is_resumen.json
"""

import csv
import gzip
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for sub in ("src", "campaign", "examples"):
    sys.path.insert(0, str(ROOT / sub))

from common import METHODS, PARENTS, read_checked  # noqa: E402
from generate_instances import load_case  # noqa: E402
from h35_common import SDS, SDV, make_tree  # noqa: E402
from h35_training import availability, restore_fit  # noqa: E402
from h341_common import verified  # noqa: E402

sys.path.insert(0, str(ROOT / "analisis"))
from campanas import argumentos  # noqa: E402
TOL = 1e-7  # feasibility_tolerance por defecto de ato_pricing.verify.verify


def parse_log(text):
    done = re.findall(r"^  IS (\S+): (.+?) \(([\d.]+)s\)", text, re.M)
    crash = None
    if "Traceback" in text:
        tb = text[text.rindex("Traceback"):]
        frames = re.findall(r'File "([^"]+)", line (\d+), in (\S+)', tb)
        error = tb.strip().splitlines()[-1]
        crash = {"frame": f"{Path(frames[-1][0]).name}:{frames[-1][1]}" if frames else None,
                 "via": " > ".join(f"{Path(f).name}:{l}" for f, l, _ in frames[-4:]), "error": error}
    return done, crash


def min_availability(directory, method):
    cfg = read_checked(directory / "config.json")
    case = load_case(cfg)
    tree = make_tree(case, cfg["seeds_indexed"])
    data = json.load(gzip.open(directory / "checkpoints" / f"{method}.json.gz"))["payload"]
    # Candidatos de la etapa en curso si existen; si no, los persistidos (unión de ambos).
    candidates = dict(data["candidates"])
    candidates.update((data.get("training_stage") or {}).get("candidates") or {})
    rows = []
    for label, encoded in candidates.items():
        if not (encoded["verification"] and encoded["verification"]["passed"]):
            continue
        fit = restore_fit(case.instance, tree, encoded, vector=method == SDV)
        if not (verified(fit) and fit.rule is not None):
            continue
        values = [v for state in availability(fit).values() for v in state]
        negatives = [v for v in values if v < 0]
        rows.append({"candidate": label, "min": min(values), "n_negative": len(negatives),
                     "n_values": len(values), "projected": label in data["projections"]})
    return rows


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    table, summary = [], Counter()
    for directory in sorted(PROD.iterdir()):
        state = json.loads((directory / "state" / "is-all.json").read_text())
        done, crash = parse_log((directory / "run.log").read_text())
        finished = [m for m, *_ in done]
        crashed = next((m for m in METHODS if m not in finished), None) if crash else None
        row = {"instance": directory.name, "is_status": state.get("status"),
               "methods_finished": len(finished), "crashed_method": crashed,
               "never_run": ";".join(m for m in METHODS[METHODS.index(crashed) + 1:]) if crashed else "",
               "frame": crash and crash["frame"], "error": crash and crash["error"]}
        if crashed in (SDS, SDV):
            cands = min_availability(directory, crashed)
            row.update(n_candidates=len(cands),
                       candidates_with_negative=sum(c["n_negative"] > 0 for c in cands),
                       min_available=min(c["min"] for c in cands) if cands else None,
                       neg_values=sum(c["n_negative"] for c in cands),
                       total_values=sum(c["n_values"] for c in cands),
                       first_unprojected=next((c["candidate"] for c in cands if not c["projected"]), None))
        table.append(row)
        summary[(row["is_status"], crashed, row["error"])] += 1
        print(directory.name, row.get("crashed_method"), row.get("min_available"), flush=True)

    keys = sorted({k for r in table for k in r}, key=lambda k: list(table[-1]).index(k) if k in table[-1] else 99)
    with open(OUT / "01_fallos_is.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(table)
    mins = [r["min_available"] for r in table if r.get("min_available") is not None]
    result = {
        "n_instances": len(table),
        "by_status_method_error": [{"status": s, "crashed": m, "error": e, "n": n} for (s, m, e), n in summary.items()],
        "n_with_min": len(mins),
        "min_available": {"worst": min(mins), "best": max(mins),
                          "n_below_minus_tol": sum(v < -TOL for v in mins),
                          "n_in_[-tol,0)": sum(-TOL <= v < 0 for v in mins),
                          "n_nonnegative": sum(v >= 0 for v in mins)} if mins else None,
        "tolerance": TOL,
    }
    C.escribir_json("01_fallos_is_resumen.json", result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    C = argumentos(__doc__.splitlines()[0])
    PROD, OUT = C.instancias, C.out
    main()
