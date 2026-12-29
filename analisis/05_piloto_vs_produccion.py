"""Puntos 2 y 3: compara el piloto (código con tolerancia) con producción (código original).

Las entradas son idénticas (firmas de config.json iguales). Una diferencia solo puede venir del
código o de la no reproducibilidad de corridas limitadas por reloj.

Entrada: tablas consolidadas de ambos directorios, producidas sin escribir en campaign/:
    PYTHONPATH=src:campaign:examples python3 campaign/consolidate_results.py \
        --root campaign/pilot-tolerance --out analisis/out/pilot_consolidado
Uso:    python3 analisis/05_piloto_vs_produccion.py
Salida: analisis/out/05_*.csv y analisis/out/05_piloto_vs_produccion.json
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "analisis" / "out"
PILOT = ROOT / "campaign" / "pilot-tolerance" / "instances"
REL = 1e-6
VALUES = ["best_discrete_profit", "training_objective", "ms_best_bound", "explicit_lp_optimum"]
# Paradas que no dependen del reloj: el resultado debería repetirse con el mismo código y entrada.
DETERMINISTIC = {"optimal", "integer optimal solution", "completed", "iteration_limit", "stagnation",
                 "incomplete_block", "inapplicable_clipped_demand", "exogenous_unavailable",
                 "operational_improvement_below_tolerance"}


def close(a, b):
    both_nan = a.isna() & b.isna()
    return both_nan | ((a - b).abs() <= REL * np.maximum(1.0, a.abs().fillna(0)))


def main():
    prod = pd.read_csv(OUT / "consolidado" / "is.csv")
    pilot = pd.read_csv(OUT / "pilot_consolidado" / "is.csv")
    ids = sorted(pilot["id"].unique())
    m = prod[prod["id"].isin(ids)].merge(pilot, on=["id", "method"], suffixes=("_prod", "_pilot"))
    m["clock_limited"] = ~(m["stop_prod"].isin(DETERMINISTIC) & m["stop_pilot"].isin(DETERMINISTIC))
    for v in VALUES:
        m[f"same_{v}"] = close(m[f"{v}_prod"], m[f"{v}_pilot"])
    m["same_stop"] = m["stop_prod"] == m["stop_pilot"]
    m["identical"] = m[[f"same_{v}" for v in VALUES]].all(axis=1) & m["same_stop"]
    m["rel_diff_profit_pct"] = 100 * (m["best_discrete_profit_pilot"] - m["best_discrete_profit_prod"]) \
        / m["best_discrete_profit_prod"].abs()
    cols = ["id", "method", "stop_prod", "stop_pilot", "clock_limited", "identical",
            "best_discrete_profit_prod", "best_discrete_profit_pilot", "rel_diff_profit_pct",
            "full_seconds_prod", "full_seconds_pilot"]
    m[cols].to_csv(OUT / "05_is_pares.csv", index=False)
    summary = {
        "instances": ids, "pairs": len(m),
        "by_class": m.groupby("clock_limited")["identical"].agg(["size", "sum"]).rename(
            columns={"size": "pairs", "sum": "identical"}).astype(int).to_dict("index"),
        "deterministic_not_identical": m[~m["clock_limited"] & ~m["identical"]][cols].to_dict("records"),
        "clock_limited_profit_diff_pct": m[m["clock_limited"]]["rel_diff_profit_pct"].describe().round(4).to_dict(),
        "only_in_pilot": pilot[pilot["id"].isin(ids)].merge(prod, on=["id", "method"], how="left",
                                                            indicator=True).query("_merge == 'left_only'")
                         .groupby("method").size().to_dict(),
    }
    # Métodos que fallaban en producción: estado en el piloto.
    summary["pilot_stop_by_method"] = pilot.groupby(["method", "stop"]).size().reset_index(name="n").to_dict("records")
    summary["pilot_sd_consistency"] = pilot[pilot["best_sd_consistent"].notna()].groupby("method")[
        "best_sd_consistent"].apply(lambda s: f"{(s.astype(str) == 'True').sum()}/{len(s)} consistentes").to_dict()

    # OOS de la instancia completa en producción: comparación trayectoria a trayectoria.
    tp = pd.read_csv(OUT / "consolidado" / "trajectories.csv")
    tq = pd.read_csv(OUT / "pilot_consolidado" / "trajectories.csv")
    k = ["id", "method", "online_cap", "trajectory"]
    t = tp.merge(tq, on=k, suffixes=("_prod", "_pilot"))
    t["same"] = close(t["profit_prod"], t["profit_pilot"])
    summary["oos_trajectories"] = t.groupby(["id", "method"]).agg(
        n=("same", "size"), identical=("same", "sum"),
        max_abs_diff=("profit_prod", lambda s: float((s - t.loc[s.index, "profit_pilot"]).abs().max()))
    ).reset_index().to_dict("records")

    # Tiempos por fase del piloto (para el punto 4).
    phases = []
    for d in sorted(PILOT.iterdir()):
        if d.name not in ids:
            continue
        row = {"id": d.name}
        for ph in ("is", "validation", "oos"):
            p = d / "state" / f"{ph}-all.json"
            s = json.loads(p.read_text()) if p.exists() else {}
            row[f"{ph}_status"] = s.get("status", "pending")
            row[f"{ph}_hours"] = (s["finished"] - s["started"]) / 3600 if "finished" in s else None
            row[f"{ph}_rss_mib"] = (s.get("peak_rss_kib") or 0) / 1024
        phases.append(row)
    pd.DataFrame(phases).to_csv(OUT / "05_piloto_fases.csv", index=False)
    summary["phases"] = phases
    (OUT / "05_piloto_vs_produccion.json").write_text(json.dumps(summary, indent=2, default=str))
    print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()
