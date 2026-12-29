"""Punto 4: tiempo de pared de (A) relanzar las 200 instancias, (C) relanzar solo las 175
fallidas y (B) completar solo lo faltante, con 12 workers.

Fuentes medidas, por instancia y método:
- IS producción: incremental_seconds de cada registro completado (código original; el piloto
  reproduce estos tiempos, véase 05_is_pares.csv).
- Método que abortó en producción: su tiempo parcial hasta el fallo es una cota inferior de su
  duración completa (el fallo ocurría en la proyección, después del entrenamiento).
- Métodos sin registro en producción: media por sistema del piloto (más los 25 S1 completos).
- Validación y OOS: medias por sistema (producción S1 + piloto). Para B3 (límites 16/64/128) se usa la
  única instancia piloto con los tres límites.
Planificación: LPT (instancia más larga primero al worker libre), una instancia por worker.

Uso:    python3 analisis/06_estimacion_tiempos.py
Salida: analisis/piloto_tolerancia/out/06_estimacion_instancias.csv y 06_estimacion_tiempos.json
"""

import heapq
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT / "analisis"))
from campanas import abrir  # noqa: E402

C1, P = abrir("c1"), abrir("piloto")   # comparación fija: campaña original frente al piloto
OUT = P.out
PROD, PILOT = C1.instancias, P.instancias
WORKERS = 12
METHODS = ["V-FREE", "MS-TREE", "TS-COMMIT", "REL-EVAL", "E-LDR-V", "SD-LDR-V-AO", "E-LDR-S",
           "SD-LDR-S", "IH-V-MANUSCRIPT-v0", "MAX-PRICE", "S-FREE-QP", "S-FREE-UB"]
B3 = ("S4-B256-K10-U00", "S4-B256-K10-U11")


def state(directory, phase):
    p = directory / "state" / f"{phase}-all.json"
    return json.loads(p.read_text()) if p.exists() else {}


def hours(s):
    return (s["finished"] - s["started"]) / 3600 if "finished" in s and "started" in s else None


def lpt(durations, workers=WORKERS):
    loads = [0.0] * workers
    heapq.heapify(loads)
    for d in sorted(durations, reverse=True):
        heapq.heappush(loads, heapq.heappop(loads) + d)
    return max(loads)


def main():
    prod = C1.tabla("is")
    pilot = P.tabla("is")
    for d in (prod, pilot):
        d["sys"] = d["id"].str[:2]
    # Tiempo por método y sistema para lo no medido en producción.
    ref = pd.concat([pilot, prod[prod["sys"] == "S1"]])
    per_method = ref.groupby(["sys", "method"])["incremental_seconds"].mean() / 3600

    # Validación y OOS (límite 16) por sistema; OOS B3 con sus tres límites.
    phase_rows = []
    for root, label in ((PROD, "prod"), (PILOT, "pilot")):
        for d in sorted(root.iterdir()):
            v, o = hours(state(d, "validation")), hours(state(d, "oos"))
            if v is not None and o is not None:
                phase_rows.append({"id": d.name, "source": label, "sys": d.name[:2],
                                   "b3": d.name[:15] in B3, "val_h": v, "oos_h": o})
    phases = pd.DataFrame(phase_rows)
    b3_dir = PILOT / "S4-B256-K10-U00-R01"
    oos_start = state(b3_dir, "oos")["started"]
    caps = {int(f.name.split("-")[-1].split(".")[0]): f.stat().st_mtime for f in (b3_dir / "oos").iterdir()}
    cap16_h = (caps[16] - oos_start) / 3600
    non_b3 = phases[~phases["b3"]].groupby("sys")[["val_h", "oos_h"]].mean()
    non_b3.loc["S4", "oos_h"] = (phases.query("sys == 'S4' and not b3")["oos_h"].sum() + cap16_h) / 2
    b3_oos_h = phases.query("b3")["oos_h"].iloc[0]

    rows = []
    for d in sorted(PROD.iterdir()):
        sys, s = d.name[:2], state(d, "is")
        done = prod[prod["id"] == d.name].set_index("method")["incremental_seconds"] / 3600
        missing = [m for m in METHODS if m not in done.index]
        failed = s.get("status") == "failed"
        partial = (hours(s) - done.sum()) if failed else 0.0
        crash = missing[0] if failed else None
        est = {m: float(per_method.get((sys, m), 0.0)) for m in missing}
        if crash:
            est[crash] = max(est[crash], partial)   # el parcial es cota inferior
        val = non_b3.loc[sys, "val_h"]
        oos = b3_oos_h if d.name[:15] in B3 else non_b3.loc[sys, "oos_h"]
        rows.append({"id": d.name, "sys": sys, "b3": d.name[:15] in B3, "failed": failed, "crash": crash,
                     "is_measured_h": done.sum(), "crash_partial_h": partial,
                     "is_missing_h": sum(est.values()), "val_h": val, "oos_h": oos,
                     "full_h": done.sum() + sum(est.values()) + val + oos,
                     "complete_only_h": (sum(est.values()) + val + oos) if failed else 0.0})
    inst = pd.DataFrame(rows)
    inst.to_csv(OUT / "06_estimacion_instancias.csv", index=False)

    failed = inst[inst["failed"]]
    scen = {
        "A_relanzar_200": inst["full_h"],
        "C_relanzar_175_fallidas": failed["full_h"],
        "B_completar_faltante_175": failed["complete_only_h"],
    }
    summary = {
        "n_instancias": len(inst), "n_fallidas": int(inst["failed"].sum()),
        "fallo_por_metodo": failed["crash"].value_counts().to_dict(),
        "fases_referencia_h": {"val_oos_por_sistema": non_b3.round(3).to_dict("index"),
                               "oos_b3_tres_limites": round(b3_oos_h, 3), "oos_b3_limite16": round(cap16_h, 3),
                               "n_val_oos_por_sistema": phases.groupby("sys").size().to_dict()},
        "escenarios": {k: {"instancias": int(len(v)), "cpu_h_suma": round(v.sum(), 1),
                           "cota_suma_sobre_12_h": round(v.sum() / WORKERS, 1),
                           "makespan_LPT_12_h": round(lpt(v.tolist()), 1),
                           "instancia_max_h": round(v.max(), 2)} for k, v in scen.items()},
        "por_sistema_A_h": inst.groupby("sys")["full_h"].agg(["size", "mean", "max", "sum"]).round(2).to_dict("index"),
    }
    P.escribir_json("06_estimacion_tiempos.json", summary, fuentes=(C1,), default=float)
    print(json.dumps(summary, indent=2, default=float))


if __name__ == "__main__":
    main()
