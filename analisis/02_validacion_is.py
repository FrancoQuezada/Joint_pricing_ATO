"""Paso 1b: validación de los registros IS consolidados (todas las instancias, incluidas las parciales).

Entrada: analisis/out/consolidado/is.csv, producido sin escribir en campaign/production por
    PYTHONPATH=src:campaign:examples python3 campaign/consolidate_results.py \
        --root campaign/production --out analisis/out/consolidado
Uso:    python3 analisis/02_validacion_is.py
Salida: analisis/out/02_validacion_is.json y analisis/out/02_*.csv

Cada chequeo informa n evaluable (filas o instancias con ambos valores presentes) y n que falla.
Tolerancia relativa: 1e-6 * max(1, |referencia|), la de consolidate_results.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "analisis" / "out"
sys.path.insert(0, str(ROOT / "campaign"))
from common import METHODS  # noqa: E402

TOL = 1e-6


def tol(ref):
    return TOL * np.maximum(1.0, np.abs(ref))


def check(name, frame, mask_eval, mask_fail, cols):
    ev = frame[mask_eval]
    bad = ev[mask_fail[mask_eval]]
    if len(bad):
        bad[["id", "method", *cols]].to_csv(OUT / f"02_{name}.csv", index=False)
    return {"check": name, "n_evaluable": int(len(ev)), "n_fail": int(len(bad)),
            "examples": bad[["id", "method", *cols]].head(5).to_dict("records")}


def main():
    d = pd.read_csv(OUT / "consolidado" / "is.csv")
    d["cell"] = d["case"]
    inst = d.groupby("id")
    res = {"n_rows": len(d), "n_instances": d["id"].nunique()}

    # Cobertura: métodos con registro IS por instancia y por celda.
    have = d.pivot_table(index="id", columns="method", values="stop", aggfunc="size").reindex(columns=METHODS)
    have = have.notna()
    res["coverage_by_method"] = have.sum().astype(int).to_dict()
    res["instances_all_12"] = int(have.all(axis=1).sum())
    cells = d[["id", "case"]].drop_duplicates().set_index("id")["case"]
    full = have.all(axis=1).groupby(cells).agg(["sum", "size"])
    res["complete_by_cell"] = {k: f"{int(v['sum'])}/{int(v['size'])}" for k, v in full.iterrows()}

    # Verificación discreta: registros sin beneficio discreto verificado.
    res["no_verified_discrete_profit"] = (d[d["best_discrete_profit"].isna()]
                                          .groupby(["method", "stop"]).size().reset_index(name="n")
                                          .to_dict("records"))

    checks = []
    num = d.select_dtypes("number")
    checks.append({"check": "non_finite_numeric", "n_evaluable": int(num.size),
                   "n_fail": int(np.isinf(num.to_numpy()).sum())})
    # 1) Ningún beneficio discreto verificado por encima de UB = min(MS best bound, LP libre).
    m = d["best_discrete_profit"].notna() & d["ub"].notna()
    checks.append(check("profit_above_ub", d, m, d["best_discrete_profit"] > d["ub"] + tol(d["ub"]),
                        ["best_discrete_profit", "ub", "ub_source"]))
    # 2) Ningún beneficio por encima del óptimo MS certificado.
    m = d["best_discrete_profit"].notna() & d["ms_exact"].notna()
    ms_exact = d.groupby("id")["ms_exact"].transform("max")
    m = d["best_discrete_profit"].notna() & ms_exact.notna()
    checks.append(check("profit_above_ms_exact", d.assign(ms_exact_inst=ms_exact), m,
                        d["best_discrete_profit"] > ms_exact + tol(ms_exact),
                        ["best_discrete_profit", "ms_exact_inst"]))
    ms = d[d["method"] == "MS-TREE"].set_index("id")
    vf = d[d["method"] == "V-FREE"].set_index("id")
    re_ = d[d["method"] == "REL-EVAL"].set_index("id")
    # 3) Coherencia interna MS: incumbente <= mejor cota; cota >= óptimo.
    m = ms["ms_incumbent"].notna() & ms["ms_best_bound"].notna()
    checks.append({"check": "ms_incumbent_above_bound", "n_evaluable": int(m.sum()),
                   "n_fail": int((ms.loc[m, "ms_incumbent"] > ms.loc[m, "ms_best_bound"]
                                  + tol(ms.loc[m, "ms_best_bound"])).sum())})
    # 4) LP libre (relajación de MS) >= óptimo MS y >= todo beneficio discreto.
    j = ms[["ms_exact", "ms_incumbent", "ms_best_bound"]].join(vf[["explicit_lp_optimum"]])
    m = j["ms_exact"].notna() & j["explicit_lp_optimum"].notna()
    checks.append({"check": "lp_below_ms_exact", "n_evaluable": int(m.sum()),
                   "n_fail": int((j.loc[m, "explicit_lp_optimum"] < j.loc[m, "ms_exact"]
                                  - tol(j.loc[m, "ms_exact"])).sum())})
    # 5) Dos métodos que dicen resolver el mismo LP libre: V-FREE y la primera etapa de REL-EVAL.
    k = vf[["explicit_lp_optimum"]].join(re_[["training_objective"]].rename(columns={"training_objective": "rel_lp"}))
    m = k["explicit_lp_optimum"].notna() & k["rel_lp"].notna()
    diff = (k["explicit_lp_optimum"] - k["rel_lp"]).abs()
    checks.append({"check": "vfree_vs_releval_lp_differ", "n_evaluable": int(m.sum()),
                   "n_fail": int((diff[m] > tol(k.loc[m, "explicit_lp_optimum"])).sum()),
                   "max_abs_diff": float(diff[m].max()) if m.any() else None})
    # 6) Cota MS vs LP libre: la cota B&B no debería superar al LP raíz (informativo, no error).
    m = j["ms_best_bound"].notna() & j["explicit_lp_optimum"].notna()
    checks.append({"check": "ms_bound_above_lp_info", "n_evaluable": int(m.sum()),
                   "n_fail": int((j.loc[m, "ms_best_bound"] > j.loc[m, "explicit_lp_optimum"]
                                  + tol(j.loc[m, "explicit_lp_optimum"])).sum())})
    # 7) Gaps negativos y gap nativo reportado por MS con estado óptimo.
    for col in ("gap_bks_pct", "gap_certified_pct", "gap_exact_pct", "training_gap_pct"):
        m = d[col].notna()
        checks.append(check(f"negative_{col}", d, m, d[col] < -1e-9, [col]))
    m = (d["method"] == "MS-TREE") & d["stop"].str.contains("optimal") & d["native_relative_gap"].notna()
    checks.append(check("ms_optimal_with_gap_gt_1e-4", d, m, d["native_relative_gap"] > 1e-4,
                        ["native_relative_gap", "stop"]))
    # 8) Tiempo por encima del presupuesto.
    m = d["full_seconds"].notna() & d["budget_seconds"].notna()
    checks.append(check("time_over_budget_gt_5s", d, m, d["full_seconds"] > d["budget_seconds"] + 5,
                        ["full_seconds", "budget_seconds", "overrun_seconds", "stop"]))
    res["overrun_seconds_by_method"] = (d.groupby("method")["overrun_seconds"]
                                        .agg(["count", "max", lambda s: int((s > 1).sum())])
                                        .rename(columns={"<lambda_0>": "n_gt_1s"}).round(2).to_dict("index"))
    # 9) Calendarios SD cuyo selector cambia al reevaluar en el stock del plan.
    m = d["best_sd_consistent"].notna()
    checks.append(check("sd_inconsistent_best", d, m, d["best_sd_consistent"].astype(str) == "False",
                        ["best_sd_inconsistent_nodes"]))
    # 10) Dependencias: SD-LDR-V-AO sin referencia E-LDR-V.
    ev = d[d["method"] == "E-LDR-V"].set_index("id")["stop"]
    sv = d[d["method"] == "SD-LDR-V-AO"].set_index("id")["stop"]
    res["sdv_stop_vs_ev_stop"] = pd.crosstab(ev.reindex(sv.index), sv).to_dict()
    res["checks"] = checks

    # 11) Outliers: z robusto del beneficio por método dentro de cada celda (10 réplicas).
    g = d.groupby(["case", "method"])["best_discrete_profit"]
    med, mad = g.transform("median"), g.transform(lambda s: (s - s.median()).abs().median())
    z = (d["best_discrete_profit"] - med) / (1.4826 * mad.replace(0, np.nan))
    out = d.assign(robust_z=z)[z.abs() > 5][["id", "method", "best_discrete_profit", "robust_z", "stop"]]
    out.to_csv(OUT / "02_outliers_profit.csv", index=False)
    res["outliers_profit_|z|>5"] = {"n_evaluable": int(z.notna().sum()), "n": len(out),
                                    "by_method": out.groupby("method").size().to_dict()}
    # Rango de gaps certificados por método (detecta valores extremos o imposibles).
    res["gap_certified_pct_by_method"] = (d.groupby("method")["gap_certified_pct"]
                                          .describe()[["count", "min", "50%", "max"]].round(3).to_dict("index"))
    res["ts_commit_stops"] = d[d["method"] == "TS-COMMIT"].groupby("stop")["id"].apply(list).map(
        lambda v: v if len(v) < 5 else len(v)).to_dict()

    (OUT / "02_validacion_is.json").write_text(json.dumps(res, indent=2, default=str))
    print(json.dumps(res, indent=2, default=str))


if __name__ == "__main__":
    main()
