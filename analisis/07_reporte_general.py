"""Reporte general OOS e IS de una campaña completa.

Entrada: <carpeta de la campaña>/consolidado (véase su MANIFIESTO.md).
Uso:    python3 analisis/07_reporte_general.py --campana c2
Salida: <carpeta de la campaña>/out/07_*.csv y 07_reporte_general.json

Unidad estadística (docs/evaluation_framework.md §6.2): la réplica. Para cada instancia,
d_r = media sobre las 100 trayectorias de test comunes de (beneficio A − beneficio B). Por celda:
media de d_r, IC t 95 % con n = réplicas en que ambas políticas existen. Una política ausente en
una réplica no se imputa: n baja y se informa. Las agregaciones entre celdas son descriptivas
(las celdas comparten la semilla de cada réplica; no son muestras independientes).
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analisis"))
from campanas import argumentos  # noqa: E402
CAP = 16
POLICIES = ["MS-RH", "TS-COMMIT", "REL-EVAL-RH", "E-LDR-V", "SD-LDR-V-AO", "E-LDR-S", "SD-LDR-S",
            "IH-V-MANUSCRIPT-v0", "MAX-PRICE"]
LDR = ["E-LDR-V", "SD-LDR-V-AO", "E-LDR-S", "SD-LDR-S"]
# Contrastes predefinidos (evaluation_framework §6.2) y referencias (exploratorios).
CONTRASTS = [("SD-LDR-V-AO", "E-LDR-V", "estado V"), ("SD-LDR-S", "E-LDR-S", "estado S"),
             ("E-LDR-S", "E-LDR-V", "representación E"), ("SD-LDR-S", "SD-LDR-V-AO", "representación SD")]
CONTRASTS += [(m, ref, f"vs {ref}") for ref in ("MS-RH", "TS-COMMIT", "REL-EVAL-RH", "MAX-PRICE")
              for m in LDR + ["IH-V-MANUSCRIPT-v0"]]
CONTRASTS += [("MS-RH", "TS-COMMIT", "referencias"), ("REL-EVAL-RH", "MS-RH", "referencias")]


def ci(x):
    x = np.asarray(x, float)
    n = len(x)
    if n < 2:
        return n, (x.mean() if n else np.nan), np.nan, np.nan
    h = stats.t.ppf(.975, n - 1) * x.std(ddof=1) / np.sqrt(n)
    return n, x.mean(), x.mean() - h, x.mean() + h


def sign(lo, hi):
    return "A>B" if lo > 0 else "A<B" if hi < 0 else "n.s." if np.isfinite(lo) else "n<2"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    res = {}
    is_ = C.tabla("is")
    oos = C.tabla("oos")
    tr = C.tabla("trajectories")
    unav = C.tabla("unavailable")

    # 1. IS: gap certificado (UB = min(cota MS, LP V-FREE)) del mejor candidato y del elegido por validación.
    g = is_.assign(sel_gap_pct=100 * (is_["ub"] - is_["selected_discrete_profit"]) / is_["ub"].abs())
    is_tab = g.groupby(["system", "method"]).agg(
        n=("id", "size"), n_verified=("best_discrete_profit", lambda s: int(s.notna().sum())),
        gap_best_median=("gap_certified_pct", "median"), gap_best_mean=("gap_certified_pct", "mean"),
        gap_selected_median=("sel_gap_pct", "median"),
        full_s_median=("full_seconds", "median"), incr_s_median=("incremental_seconds", "median"),
    ).round(3).reset_index()
    is_tab.to_csv(OUT / "07_is_por_sistema.csv", index=False)
    res["is_global"] = g.groupby("method").agg(
        n_verified=("best_discrete_profit", lambda s: int(s.notna().sum())),
        gap_best_median=("gap_certified_pct", "median"), gap_selected_median=("sel_gap_pct", "median"),
        full_s_median=("full_seconds", "median"), full_s_max=("full_seconds", "max"),
    ).round(2).reindex([m for m in POLICIES + ["V-FREE", "MS-TREE", "REL-EVAL", "S-FREE-QP", "S-FREE-UB"]
                        if m in set(g["method"])]).to_dict("index")

    # 2. OOS: disponibilidad por política (cap 16) y beneficio medio por celda.
    o16 = oos[oos["online_cap"] == CAP]
    avail = o16.pivot_table(index="case", columns="method", values="id", aggfunc="size").reindex(
        columns=POLICIES).fillna(0).astype(int)
    avail.to_csv(OUT / "07_disponibilidad_oos.csv")
    res["disponibilidad_oos_total"] = avail.sum().to_dict()
    res["no_disponibles_por_motivo"] = unav.groupby(["method", "reason"]).size().reset_index(name="n") \
        .to_dict("records")
    prof = o16.pivot_table(index="case", columns="method", values="mean_profit", aggfunc="mean").reindex(
        columns=POLICIES)
    prof.round(2).to_csv(OUT / "07_beneficio_oos_por_celda.csv")

    # 3. Diferencias pareadas por réplica desde las trayectorias.
    t16 = tr[tr["online_cap"] == CAP]
    wide = t16.pivot_table(index=["case", "id", "trajectory"], columns="method", values="profit")
    rep = {}
    for a, b, fam in CONTRASTS:
        if a not in wide or b not in wide:
            continue
        both = wide[[a, b]].dropna()
        dr = (both[a] - both[b]).groupby(level=["case", "id"]).mean()
        ref = both[b].groupby(level=["case", "id"]).mean()
        rep[(a, b, fam)] = (dr, ref)
    rows = []
    for (a, b, fam), (dr, ref) in rep.items():
        for case, x in dr.groupby(level="case"):
            n, m, lo, hi = ci(x.values)
            base = ref.loc[case].mean()
            rows.append({"family": fam, "A": a, "B": b, "case": case, "system": case[:2], "n": n,
                         "mean_diff": m, "ci_low": lo, "ci_high": hi, "pct_of_B": 100 * m / abs(base),
                         "ci_low_pct": 100 * lo / abs(base), "ci_high_pct": 100 * hi / abs(base),
                         "wins_A": int((x > 1e-9).sum()), "ties": int((x.abs() <= 1e-9).sum()),
                         "result": sign(lo, hi)})
    cells = pd.DataFrame(rows)
    cells.round(4).to_csv(OUT / "07_contrastes_por_celda.csv", index=False)

    # Agregado descriptivo: por contraste, celdas por veredicto, efecto % mediano entre celdas,
    # réplicas en que A gana; y por sistema.
    agg = cells.groupby(["family", "A", "B"]).agg(
        cells=("case", "size"), replicas=("n", "sum"),
        A_mayor=("result", lambda s: int((s == "A>B").sum())), A_menor=("result", lambda s: int((s == "A<B").sum())),
        ns=("result", lambda s: int((s == "n.s.").sum())),
        pct_median=("pct_of_B", "median"), pct_min=("pct_of_B", "min"), pct_max=("pct_of_B", "max"),
        wins_A=("wins_A", "sum"), ties=("ties", "sum")).round(2).reset_index()
    agg.to_csv(OUT / "07_contrastes_agregados.csv", index=False)
    res["contrastes_agregados"] = agg.to_dict("records")
    bysys = cells.groupby(["family", "A", "B", "system"]).agg(
        cells=("case", "size"), replicas=("n", "sum"), A_mayor=("result", lambda s: int((s == "A>B").sum())),
        A_menor=("result", lambda s: int((s == "A<B").sum())), pct_median=("pct_of_B", "median"),
        wins_A=("wins_A", "sum")).round(2).reset_index()
    bysys.to_csv(OUT / "07_contrastes_por_sistema.csv", index=False)

    # 4. Ranking por instancia (cap 16) entre las políticas disponibles en esa instancia.
    pm = o16.pivot_table(index="id", columns="method", values="mean_profit").reindex(columns=POLICIES)
    rk = pm.rank(axis=1, ascending=False, method="min")
    res["ranking"] = pd.DataFrame({"instancias": pm.notna().sum(), "mejor": (rk == 1).sum(),
                                   "rango_medio": rk.mean().round(2)}).to_dict("index")
    rk.assign(system=rk.index.str[:2]).groupby("system").mean().round(2).to_csv(OUT / "07_rango_por_sistema.csv")

    # 5. Tiempos: entrenamiento offline (full_seconds, incluye dependencias) y online por trayectoria.
    on = o16.groupby(["system", "method"]).agg(online_s_traj_median=("mean_online_seconds", "median"),
                                               offline_s_median=("offline_training_seconds", "median")
                                               ).round(3).reset_index()
    on.to_csv(OUT / "07_tiempos.csv", index=False)
    res["tiempos_globales"] = o16.groupby("method").agg(
        offline_s_median=("offline_training_seconds", "median"), offline_s_max=("offline_training_seconds", "max"),
        online_s_traj_median=("mean_online_seconds", "median"),
        online_s_traj_max=("mean_online_seconds", "max")).round(3).reindex(POLICIES).to_dict("index")

    # 6. B2 y B3: efecto del tamaño del árbol offline y del límite online (intervals.csv de consolidate).
    iv = C.tabla("intervals")
    b = iv[iv["contrast"].isin(["offline_tree", "online_tree"])].round(3)
    b.to_csv(OUT / "07_b2_b3.csv", index=False)
    res["b2_b3"] = b.to_dict("records")

    # 7. Diagnósticos online de las políticas (consistencia, fallbacks, dominio).
    diag = o16.groupby("method")[["solver_errors", "fallbacks", "out_of_domain", "inconsistent_decisions",
                                  "unit_sum_violations", "negative_weight_violations"]].sum()
    res["diagnosticos_online"] = diag.reindex(POLICIES).to_dict("index")
    res["fill_rate_median"] = o16.groupby("method")["fill_rate"].median().round(4).reindex(POLICIES).to_dict()

    C.escribir_json("07_reporte_general.json", res, indent=1, default=float)
    print((OUT / "07_reporte_general.json").read_text())


if __name__ == "__main__":
    C = argumentos(__doc__.splitlines()[0])
    OUT = C.out
    main()
