"""Paso 1c: seguimiento de anomalías detectadas en 02_validacion_is.

Uso:    python3 analisis/03_anomalias_is.py --campana c1|c2|piloto
Salida: <carpeta de la campaña>/out/03_anomalias_is.json
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analisis"))
from campanas import argumentos  # noqa: E402
REL = 1e-9


def same(a, b):
    return (a - b).abs() <= REL * np.maximum(1.0, a.abs())


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    d = C.tabla("is")
    p = d.pivot_table(index="id", columns="method", values="best_discrete_profit")
    sys_ = d.drop_duplicates("id").set_index("id")["system"]
    res = {}

    def pair(a, b):
        m = p[a].notna() & p[b].notna()
        eq = same(p.loc[m, a], p.loc[m, b])
        diff = p.loc[m, a] - p.loc[m, b]
        return {"n_both": int(m.sum()), "n_identical": int(eq.sum()),
                "n_a_better": int((diff > 1e-6).sum()), "n_b_better": int((diff < -1e-6).sum()),
                "identical_by_system": eq.groupby(sys_.reindex(eq.index)).agg(["sum", "size"]).astype(int)
                .apply(lambda r: f"{r['sum']}/{r['size']}", axis=1).to_dict()}

    res["IH_vs_MAX-PRICE"] = pair("IH-V-MANUSCRIPT-v0", "MAX-PRICE")
    res["SD-LDR-V-AO_vs_E-LDR-V"] = pair("SD-LDR-V-AO", "E-LDR-V")
    res["SD-LDR-S_vs_E-LDR-S"] = pair("SD-LDR-S", "E-LDR-S")
    res["REL-EVAL_vs_MS-TREE"] = pair("REL-EVAL", "MS-TREE")

    # Candidato que da el mejor beneficio SD: ¿la referencia gamma-cero (= política E)?
    sd = d[d["method"].isin(["SD-LDR-V-AO", "SD-LDR-S"])]
    res["sd_best_candidate"] = sd.groupby(["method", "best_discrete_candidate"]).size().unstack(0).fillna(0)\
        .astype(int).to_dict()
    # Inconsistencia de selector SD, por método y sistema, con nodos afectados.
    s = sd[sd["best_sd_consistent"].notna()]
    res["sd_inconsistent_by_method_system"] = (
        s.assign(incons=s["best_sd_consistent"].astype(str) == "False")
        .groupby(["method", "system"]).agg(n=("incons", "size"), inconsistent=("incons", "sum"),
                                           median_nodes=("best_sd_inconsistent_nodes", "median"),
                                           max_nodes=("best_sd_inconsistent_nodes", "max"))
        .reset_index().to_dict("records"))

    # E-LDR-S con gap certificado ~0.
    z = d[(d["method"] == "E-LDR-S") & (d["gap_certified_pct"] < 0.01)]
    res["E-LDR-S_gap_lt_0.01pct"] = z[["id", "best_discrete_profit", "ub", "ub_source",
                                       "best_discrete_candidate"]].to_dict("records")
    if len(z):
        ids = z["id"].tolist()
        res["E-LDR-S_gap0_context"] = d[d["id"].isin(ids[:3])].pivot_table(
            index="id", columns="method", values="best_discrete_profit").round(4).to_dict("index")

    # Estado MS-TREE y E-LDR-V por sistema.
    for meth in ("MS-TREE", "E-LDR-V", "TS-COMMIT"):
        res[f"{meth}_stop_by_system"] = (d[d["method"] == meth].groupby(["system", "stop"]).size()
                                        .unstack(fill_value=0).to_dict("index"))
    C.escribir_json("03_anomalias_is.json", res, default=str)
    print(json.dumps(res, indent=2, default=str))


if __name__ == "__main__":
    C = argumentos(__doc__.splitlines()[0])
    OUT = C.out
    main()
