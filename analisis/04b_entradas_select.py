"""Punto 2 (preciso): valores que el código original pasó realmente a una regla SD en los registros completos.

04_impacto_arreglo.py cuenta todos los valores guardados bajo available/availability, incluidos los que
ninguna regla SD leyó (p. ej. la proyección γ=0 heredada de E, run_instance.py:302-308). Aquí se
reconstruyen solo las entradas de las llamadas efectivas del código original:

  SD-LDR-V-AO, SD-LDR-S  proyecciones no heredadas: disponibilidad del candidato (run_instance.py:54,
                         vía :320-322) y del plan reoptimizado (check_schedule, run_instance.py:70)
  IH-V-MANUSCRIPT-v0     fixed_availability de cada paso (vector_ih.py:87), disponibilidad de cada
                         paso operacional (vector_ih.py:128) y plan de cada proyección ih-N (:70)

Además reproduce, en el orden de proyección del código (run_instance.py:312-322), los candidatos no
proyectados de S1-B256-K10-U11-R08 hasta encontrar el que el código original no podía evaluar.

Uso: PYTHONPATH=src:campaign:examples python3 analisis/04b_entradas_select.py
Salida: analisis/piloto_tolerancia/out/04b_entradas_select.json
"""

import gzip
import json
import sys
from collections import Counter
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


def fit_availability(fit):
    """Pre-decision availability of an archived fit (vector: field; scalar: verification ledger)."""
    if fit.get("availability") is not None:
        return [v for state in fit["availability"].values() for v in state]
    ledger = fit["verification"]["physical"]["ledger"]
    rows = ledger.values() if isinstance(ledger, dict) else ledger
    return [v for row in rows for v in row["available"]]


def classify(values, counter, label):
    for v in values:
        counter[f"{label}:n"] += 1
        if v < -TOL:
            counter[f"{label}:below_-tol"] += 1
        elif v < 0:
            counter[f"{label}:in_[-tol,0)"] += 1


def main():
    counts, records = Counter(), Counter()
    for directory in sorted(PROD.iterdir()):
        for method in ("SD-LDR-V-AO", "SD-LDR-S", "IH-V-MANUSCRIPT-v0"):
            path = directory / "is" / f"{method}.json.gz"
            if not path.exists():
                continue
            stage = json.load(gzip.open(path))["payload"]
            records[method] += 1
            for label, proj in stage["projections"].items():
                if proj.get("inherited_from") or proj.get("fit") is None:
                    continue
                if method != "IH-V-MANUSCRIPT-v0":
                    classify(fit_availability(stage["candidates"][label]), counts, f"{method}:candidate")
                if proj.get("state_consistent") is not None:
                    classify(fit_availability(proj["fit"]), counts, f"{method}:projected_plan")
            if method == "IH-V-MANUSCRIPT-v0":
                for step in stage["details"]["steps"]:
                    classify([v for s in step["pricing"]["fixed_availability"].values() for v in s],
                             counts, f"{method}:pricing_input")
                    classify(fit_availability(step["operations"]), counts, f"{method}:operations_input")
    result = {"tolerance": TOL, "records": dict(records), "select_inputs": dict(sorted(counts.items()))}
    print(json.dumps(result, indent=2), flush=True)
    result["reproduction_S1-U11-R08"] = reproduce("S1-B256-K10-U11-R08", "SD-LDR-S")
    print(json.dumps(result["reproduction_S1-U11-R08"], indent=2))
    DESTINO.escribir_json("04b_entradas_select.json", result, fuentes=(DATOS,))


def reproduce(instance, method):
    from common import read_checked
    from generate_instances import load_case
    from h35_common import SDV, make_tree
    from h35_training import availability, restore_fit
    from h341_common import verified
    from run_instance import project

    directory = PROD / instance
    cfg = read_checked(directory / "config.json")
    case = load_case(cfg)
    tree = make_tree(case, cfg["seeds_indexed"])
    data = json.load(gzip.open(directory / "checkpoints" / f"{method}.json.gz"))["payload"]
    stage = data["training_stage"]
    candidates = {k: f for k, f in stage["candidates"].items() if f["verification"] and f["verification"]["passed"]}
    rows = sorted(candidates.items(), key=lambda r: (r[0] != "gamma-zero-reference",
                                                     -r[1]["verification"]["physical"]["recomputed_objective"]))
    out = []
    for label, encoded in rows:
        if label in data["projections"]:
            out.append({"candidate": label, "status": "already_projected_in_production"})
            continue
        fit = restore_fit(case.instance, tree, encoded, vector=method == SDV)
        if not (verified(fit) and fit.rule is not None):
            continue
        stock = availability(fit)
        cand_min = min(v for s in stock.values() for v in s)
        result = project(case, tree, fit.rule, stock, check_schedule=True)
        plan_min = min(fit_availability(result["fit"]))
        old_fails = cand_min < 0 or plan_min < 0
        out.append({"candidate": label, "candidate_min": cand_min, "projected_plan_min": plan_min,
                    "original_code_would_raise": old_fails, "profit_with_fix": result["profit"],
                    "state_consistent": result["state_consistent"]})
        if old_fails:
            break
    return out


if __name__ == "__main__":
    main()
