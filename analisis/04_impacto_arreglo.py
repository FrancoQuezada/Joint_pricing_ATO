"""Punto 2: ¿cambiarían numéricamente los resultados existentes con el arreglo de tolerancia?

El arreglo solo altera la salida de una regla SD cuando recibe una disponibilidad en
[-FEASIBILITY_TOLERANCE, 0): antes lanzaba ValueError y ahora usa 0. Este script:

(a) recorre todos los artefactos de la campaña c1 (registros IS completos, checkpoints
    de métodos interrumpidos y objetos de validación/test) y cuenta los valores de
    disponibilidad por rango, separando métodos cuya regla lee el inventario (SD, IH);
(b) reejecuta con el código corregido la proyección que falló en las 2 instancias cuyo
    candidato persistido no tenía negativos, para localizar el valor que disparó el error.

Solo lectura sobre los datos de c1. (b) resuelve LP pequeños de S1 con CPLEX.
Uso: PYTHONPATH=src:campaign:examples python3 analisis/04_impacto_arreglo.py
Salida: analisis/piloto_tolerancia/out/04_impacto_arreglo.json
"""

import gzip
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for sub in ("src", "campaign", "examples"):
    sys.path.insert(0, str(ROOT / sub))

from ato_pricing.data import FEASIBILITY_TOLERANCE as TOL  # noqa: E402

sys.path.insert(0, str(ROOT / "analisis"))
from campanas import abrir  # noqa: E402

# Análisis del arreglo C.6 sobre los datos de la campaña original (c1); resultados en la carpeta
# del piloto de tolerancia, que agrupa todo lo relativo al arreglo.
DATOS, DESTINO = abrir("c1"), abrir("piloto", verificar_datos=False)
PROD, OUT = DATOS.instancias, DESTINO.out
STATE_RULES = ("SD-LDR-V-AO", "SD-LDR-S", "IH-V-MANUSCRIPT-v0")
KEYS = {"available", "availability"}


def numbers(node):
    if isinstance(node, (int, float)) and not isinstance(node, bool):
        yield float(node)
    elif isinstance(node, dict):
        for value in node.values():
            yield from numbers(value)
    elif isinstance(node, (list, tuple)):
        for value in node:
            yield from numbers(value)


def availability_values(node):
    """Every number stored under a key named available/availability, at any depth."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key in KEYS:
                yield from numbers(value)
            else:
                yield from availability_values(value)
    elif isinstance(node, list):
        for value in node:
            yield from availability_values(value)


def bucket(counter, values):
    for v in values:
        counter["n"] += 1
        if v < -TOL:
            counter["below_-tol"] += 1
        elif v < 0:
            counter["in_[-tol,0)"] += 1
            counter["min_residue"] = min(counter.get("min_residue", 0.0), v)


def load(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt") as f:
        return json.load(f)


def scan():
    groups = defaultdict(lambda: defaultdict(float))
    for directory in sorted(PROD.iterdir()):
        for path in sorted((directory / "is").glob("*.json.gz")):
            method = path.name.removesuffix(".json.gz")
            kind = "SD/IH" if method in STATE_RULES else "other"
            bucket(groups[f"is_completed:{kind}"], availability_values(load(path)["payload"]))
            groups[f"is_completed:{kind}"]["records"] += 1
        completed = {p.name for p in (directory / "is").glob("*.json.gz")}
        for path in sorted((directory / "checkpoints").glob("*.json.gz")):
            if path.name in completed:
                continue  # Same content as the completed record.
            method = path.name.removesuffix(".json.gz")
            kind = "SD/IH" if method in STATE_RULES else "other"
            bucket(groups[f"checkpoint_interrupted:{kind}"], availability_values(load(path)["payload"]))
            groups[f"checkpoint_interrupted:{kind}"]["records"] += 1
        objects = directory / "objects"
        if objects.exists():
            for path in sorted(objects.rglob("*.json*")):
                stage = path.relative_to(objects).parts[0]
                kind = "SD" if "SD-" in stage else "other"
                bucket(groups[f"oos_objects:{stage.split('-')[0]}:{kind}"], availability_values(load(path)))
                groups[f"oos_objects:{stage.split('-')[0]}:{kind}"]["files"] += 1
    return {k: dict(v) for k, v in sorted(groups.items())}


def reproduce(instance, method, label):
    """Re-run the projection that crashed, with check_schedule as in train_method."""
    from common import read_checked
    from generate_instances import load_case
    from h35_common import SDV, make_tree
    from h35_training import availability, restore_fit
    from run_instance import project

    directory = PROD / instance
    cfg = read_checked(directory / "config.json")
    case = load_case(cfg)
    tree = make_tree(case, cfg["seeds_indexed"])
    data = load(directory / "checkpoints" / f"{method}.json.gz")["payload"]
    candidates = dict(data["candidates"])
    candidates.update((data.get("training_stage") or {}).get("candidates") or {})
    fit = restore_fit(case.instance, tree, candidates[label], vector=method == SDV)
    candidate_min = min(v for state in availability(fit).values() for v in state)
    result = project(case, tree, fit.rule, availability(fit), check_schedule=True)
    projected = result["fit"]
    projected_min = min(availability_values(projected), default=None)
    return {"instance": instance, "method": method, "candidate": label,
            "candidate_min_available": candidate_min,
            "projection_fit_min_available": projected_min,
            "projection_profit": result["profit"], "state_consistent": result["state_consistent"],
            "inconsistent_nodes": len(result["inconsistent_nodes"])}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    result = {"tolerance": TOL, "scan": scan()}
    print(json.dumps(result["scan"], indent=2), flush=True)
    result["reproductions"] = [reproduce("S1-B256-K10-U01-R10", "SD-LDR-S", "checkpoint-operation"),
                               reproduce("S1-B256-K10-U11-R08", "SD-LDR-S", "checkpoint-operation")]
    print(json.dumps(result["reproductions"], indent=2))
    DESTINO.escribir_json("04_impacto_arreglo.json", result, fuentes=(DATOS,))


if __name__ == "__main__":
    main()
