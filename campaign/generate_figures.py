"""Generate publication-ready campaign diagnostics from consolidated tables."""

import argparse
from collections import defaultdict
from pathlib import Path
from statistics import median, mean

from common import DEFAULT, METHODS, REFERENCES, read_json


def generate(directory, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    matplotlib.rcParams.update({"figure.dpi": 120, "savefig.dpi": 180, "font.size": 9,
                                "axes.spines.top": False, "axes.spines.right": False})
    offline = read_json(directory / "is.json")
    online = read_json(directory / "oos.json")
    trajectories = read_json(directory / "trajectories.json")
    intervals = read_json(directory / "intervals.json")
    out.mkdir(parents=True, exist_ok=True)
    colors = dict(zip([*METHODS, "MS-RH", "REL-EVAL-RH"], plt.cm.tab20.colors))
    figures = []
    smallest_cap = {}
    for row in online:
        case, cap = row["case"], row["online_cap"]
        smallest_cap[case] = min(cap, smallest_cap.get(case, cap))

    def save(figure, name):
        figure.tight_layout()
        for ext in ("png", "pdf"):
            temporary = out / f".{name}.{ext}"
            figure.savefig(temporary, format=ext, bbox_inches="tight")
            temporary.replace(out / f"{name}.{ext}")
        figures.append(name)
        plt.close(figure)

    def box(axis, rows, key, title, *, log=False):
        data = defaultdict(list)
        for row in rows:
            value = row.get(key)
            if value is not None and (not log or value > 0):
                data[row["method"]].append(value)
        if data:
            axis.boxplot(list(data.values()), vert=False)
            axis.set_yticks(range(1, len(data) + 1), list(data))
            if log:
                axis.set_xscale("log")
        axis.set_title(title, loc="left")
        axis.grid(axis="x", alpha=.2)

    def cloud(axis, rows, x, y, xlabel, ylabel):
        data = defaultdict(list)
        for row in rows:
            if row.get(x) is not None and row.get(y) is not None and row[x] > 0:
                data[row["method"]].append((row[x], row[y]))
        for method, points in data.items():
            xx, yy = zip(*points)
            axis.scatter(xx, yy, alpha=.56, s=12, label=method, color=colors.get(method))
        axis.set(xlabel=xlabel, ylabel=ylabel, xscale="log")
        if data:
            axis.legend(fontsize=7)

    if offline:
        figure, axes = plt.subplots(2, 2, figsize=(12, 8))
        for axis, key, title, log in zip(axes.flat,
                ("full_seconds", "gap_bks_pct", "gap_certified_pct", "nodes_explored"),
                ("Tiempo total IS (s)", "Gap frente a BKS (%)", "Gap certificado (%)", "Nodos B&B"),
                (True, False, False, False)):
            box(axis, offline, key, title, log=log)
        save(figure, "is_esfuerzo_y_gaps")

        figure, axes = plt.subplots(2, 2, figsize=(12, 8))
        for axis, key, title in zip(axes.flat,
                ("peak_variables", "peak_constraints", "binary_variables", "integer_variables"),
                ("Pico de variables", "Pico de restricciones", "Variables binarias", "Variables enteras")):
            box(axis, offline, key, title)
        save(figure, "is_dimensiones")

        ms = sorted((r for r in offline if r["method"] == "MS-TREE"), key=lambda r: (r["case"], r["replica"]))
        if ms:
            figure, axis = plt.subplots(figsize=(11, 4))
            for key, name, symbol in (("ms_incumbent", "Incumbente", "o"), ("ms_best_bound", "Cota MS", "x"),
                                       ("explicit_lp_optimum", "LP explícito", "+"),
                                       ("ms_processed_root_bound", "Raíz procesada", "^")):
                points = [(index, row[key]) for index, row in enumerate(ms, 1) if row[key] is not None]
                if points:
                    axis.scatter(*zip(*points), s=16, marker=symbol, label=name)
            axis.set(xlabel="Índice de instancia", ylabel="Objetivo esperado")
            if axis.has_data():
                axis.legend()
            save(figure, "is_certificados_ms")

        main = [r for r in offline if r["method"] not in REFERENCES and r["is_complete"]]
        figure, axis = plt.subplots(figsize=(9, 5))
        cloud(axis, main, "full_seconds", "gap_bks_pct", "Tiempo total IS (s)", "Gap frente a BKS (%)")
        save(figure, "is_calidad_tiempo")

        if main:
            figure, axes = plt.subplots(1, 2, figsize=(12, 4.5))
            grouped = defaultdict(dict)
            for row in main:
                grouped[row["id"]][row["method"]] = row
            for method in (m for m in METHODS if m not in REFERENCES):
                ratios, gaps = [], []
                for candidates in grouped.values():
                    eligible = [r["full_seconds"] for r in candidates.values()
                                if r["best_discrete_profit"] is not None and r["full_seconds"] > 0]
                    item = candidates.get(method)
                    if item and item["best_discrete_profit"] is not None and eligible:
                        ratios.append(item["full_seconds"] / min(eligible))
                        if item["gap_bks_pct"] is not None:
                            gaps.append(item["gap_bks_pct"])
                for axis, xs, measures in ((axes[0], [1 + i * .1 for i in range(191)], ratios),
                                           (axes[1], list(range(101)), gaps)):
                    axis.plot(xs, [sum(v <= x for v in measures) / len(grouped) for x in xs],
                              label=method, color=colors.get(method))
            axes[0].set(xlabel="Factor respecto al método factible más rápido", ylabel="Fracción de instancias",
                        xscale="log", ylim=(0, 1.02))
            axes[1].set(xlabel="Gap BKS tolerado (%)", ylim=(0, 1.02))
            axes[1].legend(fontsize=7, loc="lower right")
            save(figure, "is_perfiles")

        figure, axes = plt.subplots(3, 2, figsize=(12, 10))
        for panels, (experiment, factor) in zip(axes, (("A1", "scenarios"), ("A2", "catalog"), ("A3", "system"))):
            data = defaultdict(list)
            for row in main:
                if experiment in row["panels"].split(","):
                    data[row["method"], row[factor]].append(row)
            for method in dict.fromkeys(m for m, _ in data):
                xs = sorted(x for m, x in data if m == method)
                for axis, key, title in zip(panels, ("full_seconds", "gap_bks_pct"), ("Tiempo IS (s)", "Gap BKS (%)")):
                    points = [(x, median(values)) for x in xs
                              if (values := [r[key] for r in data[method, x] if r[key] is not None])]
                    if points:
                        axis.plot(*zip(*points), marker=".", label=method, color=colors.get(method))
                    axis.set_title(f"{experiment} · {title}", loc="left")
            panels[0].set_yscale("log")
        if axes[0, 0].has_data():
            axes[0, 0].legend(fontsize=6, ncol=2)
        save(figure, "is_diseno")

    if online:
        figure, axes = plt.subplots(1, 2, figsize=(12, 5))
        box(axes[0], online, "mean_profit", "Beneficio medio por réplica")
        base_caps = ("16", "2")
        box(axes[1], [r for r in trajectories if str(r["online_cap"]) in base_caps], "profit",
            "Distribución del beneficio por trayectoria")
        save(figure, "oos_beneficios")

        figure, axes = plt.subplots(2, 2, figsize=(12, 8))
        for axis, key, title in zip(axes.flat,
                ("mean_revenue", "mean_purchases", "mean_holding", "fill_rate"),
                ("Ingreso", "Compras", "Holding", "Fracción satisfecha")):
            box(axis, online, key, title)
        save(figure, "oos_componentes")

        figure, axes = plt.subplots(2, 2, figsize=(12, 8))
        for axis, key, title in zip(axes.flat,
               ("mean_online_seconds", "mean_pricing_seconds", "mean_operational_seconds", "mean_joint_seconds"),
               ("Tiempo online total (s)", "Evaluación de precios (s)",
                "Optimización con precios fijos (s)", "Optimización conjunta (s)")):
            box(axis, online, key, title, log=False)
        save(figure, "oos_tiempos")

        figure, axis = plt.subplots(figsize=(9, 5))
        cloud(axis, online, "mean_online_seconds", "mean_profit", "Tiempo online por trayectoria (s)",
              "Beneficio medio")
        save(figure, "oos_calidad_tiempo")

        figure, axes = plt.subplots(1, 3, figsize=(13, 5))
        for axis, key, title in zip(axes, ("cycles", "inconsistent_decisions", "fallbacks"),
                                     ("Ciclos", "Inconsistencias", "Fallbacks")):
            box(axis, online, key, title)
        save(figure, "oos_continuacion")

        for panel, label, key in (("B2", "Hojas offline", "scenarios"),
                                  ("B3", "Límite de hojas online", "online_cap")):
            figure, axes = plt.subplots(1, 2, figsize=(12, 5))
            data = defaultdict(list)
            for row in online:
                if panel not in row["panels"].split(","):
                    continue
                if panel == "B2" and row["online_cap"] != smallest_cap[row["case"]]:
                    continue
                data[row["method"], row["uncertainty"], row[key]].append(row)
            lines = sorted({(m, env) for m, env, _ in data})
            for method, env in lines:
                xs = sorted(x for m, e, x in data if (m, e) == (method, env))
                for axis, measure in zip(axes, ("mean_profit", "mean_online_seconds")):
                    ys = [mean(r[measure] for r in data[method, env, x]) for x in xs]
                    axis.plot(xs, ys, marker=".", label=f"{method} {env}", color=colors.get(method),
                              linestyle="--" if env == "U11" else "-")
            axes[0].set(xlabel=label, ylabel="Beneficio medio")
            axes[1].set(xlabel=label, ylabel="Tiempo online por trayectoria (s)")
            if lines:
                axes[1].legend(fontsize=6, ncol=2)
            save(figure, f"oos_{panel.lower()}")

        b1 = [row for row in online if "B1" in row["panels"].split(",")
              and row["online_cap"] == row["primary_online_cap"]]
        systems = sorted({row["system"] for row in b1})
        if systems:
            figure, axes = plt.subplots(1, len(systems), figsize=(4.5 * len(systems), 5), squeeze=False)
            for axis, system in zip(axes.flat, systems):
                values = defaultdict(list)
                for row in b1:
                    if row["system"] == system:
                        values[row["method"], row["uncertainty"]].append(row["mean_profit"])
                for method in dict.fromkeys(m for m, _ in values):
                    envs = sorted(env for m, env in values if m == method)
                    axis.plot(envs, [mean(values[method, env]) for env in envs], marker=".", label=method,
                              color=colors.get(method))
                axis.set(xlabel="Ambiente", ylabel="Beneficio medio", title=system)
            axes[0, -1].legend(fontsize=7)
            save(figure, "oos_b1")

        amortized = defaultdict(list)
        for row in online:
            if row["offline_training_seconds"] is not None:
                amortized[row["method"]].append(row)
        figure, axis = plt.subplots(figsize=(9, 5))
        for method, rows in sorted(amortized.items()):
            xs = [1, 3, 10, 30, 100, 300, 1000, 3000]
            axis.plot(xs, [median(r["offline_training_seconds"] / n + r["mean_online_seconds"] for r in rows)
                           for n in xs], label=method, color=colors.get(method))
        axis.set(xscale="log", yscale="log", xlabel="Trayectorias ejecutadas",
                 ylabel="Mediana de segundos por trayectoria con ajuste amortizado")
        if amortized:
            axis.legend(fontsize=7)
        save(figure, "oos_amortizacion")

    for contrast, name in (("profit", "oos_intervalos"), ("policy", "oos_pareadas"),
                           ("offline_tree", "oos_pareadas_b2"), ("online_tree", "oos_pareadas_b3")):
        subset = sorted((row for row in intervals if row["contrast"] == contrast and
                         (contrast != "policy" or "MS-RH" in (row["method"], row["reference"]))),
                        key=lambda r: (r["case"], r["online_cap"], r["method"], r["reference"] or ""))
        for index in range(0, len(subset), 48):
            page = subset[index:index + 48]
            figure, axis = plt.subplots(figsize=(11, max(3, len(page) * .27)))
            for y, row in enumerate(page):
                left, right = row["ci_low"], row["ci_high"]
                if left is not None:
                    axis.hlines(y, left, right, color=colors.get(row["method"]))
                axis.plot(row["mean"], y, ".", color=colors.get(row["method"]))
            axis.set_yticks(range(len(page)), [f"{r['case']} / {r['online_cap']} / {r['method']}"
                            + (f" − {r['reference']}" if r["reference"] else "") for r in page], fontsize=7)
            axis.set_xlabel("Beneficio medio" if contrast == "profit" else "Diferencia media pareada")
            if contrast != "profit":
                axis.axvline(0, color=".5", linewidth=.7)
            axis.invert_yaxis()
            save(figure, f"{name}_{index // 48 + 1:02d}")
    return figures


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT)
    parser.add_argument("--analysis", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    analysis = args.analysis or args.root / "analysis"
    figures = generate(analysis, args.out or analysis / "figures")
    print(f"{len(figures)} figuras PNG/PDF")
