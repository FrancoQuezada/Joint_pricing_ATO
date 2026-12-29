"""Compute trajectory-level paired contrasts and generate campaign figures."""

from collections import defaultdict
from itertools import combinations
from math import fsum
from statistics import mean, median, stdev

from production_common import METHODS, parser, read_json
from rh_h42.production.consolidate_results import export_tables, ratio


def uncertainty(values):
    from scipy.stats import t
    n = len(values)
    if not n:
        return {"pairs": 0, "mean": None, "median": None, "sd": None, "ci_low": None, "ci_high": None}
    average = mean(values)
    sd = stdev(values) if n > 1 else None
    half = float(t.ppf(.975, n - 1)) * sd / n**.5 if sd is not None else None
    return {"pairs": n, "mean": average, "median": median(values), "sd": sd,
            "ci_low": average - half if half is not None else None,
            "ci_high": average + half if half is not None else None}


def aggregate(out):
    traj = read_json(out / "trajectories.json")
    periods = read_json(out / "periods.json")
    solves = read_json(out / "solves.json")
    inputs = read_json(out / "inputs.json")
    cfg = inputs["settings"]
    group = defaultdict(list)
    by_cell = {}
    for row in traj:
        key = (row["environment"], row["leaves"], row["method"])
        group[key].append(row)
        lookup = (*key, row["replica"])
        if lookup in by_cell:
            raise ValueError(f"Duplicated complete trajectory {lookup}")
        by_cell[lookup] = row

    comparisons, individual = [], []
    def paired(label, left_key, right_key, metric="profit_per_period"):
        context = {"contrast": label, "metric": metric,
                   "left_environment": left_key[0], "left_leaves": left_key[1], "left_method": left_key[2],
                   "right_environment": right_key[0], "right_leaves": right_key[1], "right_method": right_key[2]}
        deltas, percent = [], []
        for replica in range(1, cfg["replicas"] + 1):
            left, right = by_cell.get((*left_key, replica)), by_cell.get((*right_key, replica))
            if left is None or right is None:
                continue
            if (left["realized_seed"] != right["realized_seed"] or
                    left_key[0] == right_key[0] and left["path_hash"] != right["path_hash"]):
                raise ValueError(f"Incompatible paired realizations: {left_key} and {right_key}, replica {replica}")
            difference = left[metric] - right[metric]
            share = ratio(100 * difference, abs(left[metric] if label == "rel_time_savings" else right[metric]))
            if share is not None:
                percent.append(share)
            deltas.append(difference)
            individual.append({**context, "replica": replica, "left": left[metric], "right": right[metric],
                               "difference": difference, "difference_pct": share})
        comparisons.append({**context, **uncertainty(deltas), "target_pairs": cfg["replicas"],
                            "mean_difference_pct": mean(percent) if percent else None, "percent_pairs": len(percent),
                            "wins": sum(d > 1e-8 for d in deltas), "losses": sum(d < -1e-8 for d in deltas),
                            "ties": sum(abs(d) <= 1e-8 for d in deltas)})

    profiles, economic, compute = [], [], []
    grouped_periods = defaultdict(list)
    grouped_solves = defaultdict(list)
    for row in periods:
        grouped_periods[row["environment"], row["leaves"], row["method"], row["period"]].append(row)
    for row in solves:
        grouped_solves[row["environment"], row["leaves"], row["method"], row["phase"], row["model"]].append(row)
    def average_columns(rows, keys):
        return {key: mean(row[key] for row in rows) for key in keys}

    for (env, b, method), rows in sorted(group.items()):
        economic.append({"environment": env, "leaves": b, "method": method,
                         "trajectories": len(rows), "target_trajectories": cfg["replicas"],
                         **average_columns(rows, ("profit_per_period", "profit_total", "revenue", "purchases", "holding",
                                                  "first_profit_per_period", "last_profit_per_period", "lost_sales",
                                                  "iteration_seconds", "pre_total_seconds", "post_total_seconds")),
                         "fill_rate": ratio(fsum(x["sales"] for x in rows), fsum(x["demand"] for x in rows)),
                         "terminal_inventory": mean(fsum(x["terminal_inventory"]) for x in rows),
                         "terminal_pipeline": mean(fsum(r["quantity"] for r in x["terminal_pipeline"]) for x in rows),
                         "pre_fallback_pct": 100 * fsum(x["pre_fallbacks"] for x in rows) / (len(rows) * cfg["simulation_periods"]),
                         "post_fallback_pct": 100 * fsum(x["post_fallbacks"] for x in rows) / (len(rows) * cfg["simulation_periods"])})

    for (env, b, method, period), rows in sorted(grouped_periods.items()):
        keys = ["inventory", "orders", "profit", "lost_sales"]
        keys.extend(k for k in rows[0] if k.startswith(("price_", "purchase_qty_", "inventory_qty_")))
        profiles.append({"environment": env, "leaves": b, "method": method, "period": period,
                         "trajectories": len(rows), **average_columns(rows, keys),
                         "fill_rate": ratio(fsum(x["sales"] for x in rows), fsum(x["demand"] for x in rows))})

    for (env, b, method, phase, model), rows in sorted(grouped_solves.items()):
        executed = [row for row in rows if row["status_code"] is not None]
        native = [row["relative_gap"] for row in executed if row["relative_gap"] is not None and row["bb_nodes"] is not None]
        compute.append({"environment": env, "leaves": b, "method": method, "phase": phase, "model": model,
                        "attempts": len(rows), "cplex_solves": len(executed),
                        "optimal": sum(r["optimal"] is True for r in executed),
                        "optimal_pct": ratio(100 * sum(r["optimal"] is True for r in executed), len(executed)),
                        "mean_mip_gap_pct": 100 * mean(native) if native else None})

    environments = list(dict.fromkeys(cell["environment"] for cell in cfg["cells"]))
    sizes = sorted({cell["leaves"] for cell in cfg["cells"]})
    for e in environments:
        for b in sizes:
            for a, r in (("MS-RH", "TS-RH"), ("REL-EVAL-RH", "MS-RH"), ("REL-EVAL-RH", "TS-RH")):
                paired("policy_profit", (e, b, a), (e, b, r))
            for metric in ("iteration_seconds", "pre_total_seconds", "post_total_seconds"):
                paired("rel_time_savings", (e, b, "MS-RH"), (e, b, "REL-EVAL-RH"), metric)
        for low, high in zip(sizes, sizes[1:]):
            for method in METHODS:
                for metric in ("profit_per_period", "iteration_seconds"):
                    paired("tree_size", (e, high, method), (e, low, method), metric)
    for low, high in combinations(environments, 2):
        for b in sizes:
            for method in METHODS:
                for metric in ("profit_per_period", "iteration_seconds"):
                    paired("uncertainty", (high, b, method), (low, b, method), metric)

    tables = {"economic_summary": economic, "time_profiles": profiles, "solver_summary": compute,
              "paired_contrasts": comparisons, "paired_trajectories": individual}
    export_tables(out, tables)
    return tables


def figures(out, tables):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    source = out / "figures"
    source.mkdir(parents=True, exist_ok=True)
    inputs = read_json(out / "inputs.json")
    traj = read_json(out / "trajectories.json")
    solves = read_json(out / "solves.json")
    periods = read_json(out / "periods.json")
    summary = tables["economic_summary"]
    colors = dict(zip(METHODS, ("#23698a", "#a94c21", "#43774e")))
    prefix = "SMOKE · " if inputs["kind"] == "smoke" else ""

    def store(fig, name, title):
        fig.suptitle(prefix + title, fontsize=11)
        fig.tight_layout()
        for ext in ("png", "pdf"):
            temporary = source / f".{name}.{ext}"
            fig.savefig(temporary, format=ext, dpi=160)
            temporary.replace(source / f"{name}.{ext}")
        plt.close(fig)

    def series(axis, rows, key, ylabel, x="leaves"):
        for (env, who) in sorted({(r["environment"], r["method"]) for r in rows}):
            show = sorted((r for r in rows if r["environment"] == env and r["method"] == who
                           and r[key] is not None), key=lambda r: r[x])
            if show:
                axis.plot([r[x] for r in show], [r[key] for r in show], marker=".", label=f"{env} {who}",
                          color=colors[who], linestyle="--" if env == "U11" else "-")
        axis.set(xlabel="Hojas predecisión" if x == "leaves" else "Periodo", ylabel=ylabel)
        axis.grid(alpha=.2)
        if axis.has_data():
            axis.legend(fontsize=7)

    def boxes(axis, rows, key, xlabel):
        groups = defaultdict(list)
        for r in rows:
            if r[key] is not None:
                groups[r["method"]].append(r[key])
        if groups:
            axis.boxplot(list(groups.values()), vert=False)
            axis.set_yticks(range(1, len(groups) + 1), list(groups))
        axis.set_xlabel(xlabel)

    for name, title, key, xlabel in (
            ("01_beneficio_medio", "Beneficio medio por periodo", "profit_per_period", "Beneficio por periodo"),
            ("02_beneficio_acumulado", "Beneficio acumulado por trayectoria", "profit_total", "Beneficio"),
            ("04_tiempos", "Tiempo total por trayectoria", "iteration_seconds", "Segundos")):
        fig, axis = plt.subplots(figsize=(8, 4))
        boxes(axis, traj, key, xlabel)
        store(fig, name, title)

    fig, axis = plt.subplots(figsize=(10, 7))
    selected = [r for r in tables["paired_contrasts"] if r["contrast"] == "policy_profit" and r["pairs"]]
    for i, row in enumerate(selected):
        if row["ci_low"] is not None:
            axis.hlines(i, row["ci_low"], row["ci_high"], color=colors[row["left_method"]])
        axis.plot(row["mean"], i, ".", color=colors[row["left_method"]])
    axis.set_yticks(range(len(selected)), [f'{r["left_environment"]}/B{r["left_leaves"]}  {r["left_method"]} − {r["right_method"]}'
                                          for r in selected], fontsize=7)
    axis.axvline(0, color="gray", linewidth=.7)
    axis.set_xlabel("Diferencia de beneficio por periodo")
    store(fig, "03_pareadas", "Contrastes pareados por trayectoria")

    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    boxes(axes[0], [dict(r, gap=100 * r["relative_gap"]) for r in solves
                    if r["bb_nodes"] is not None and r["relative_gap"] is not None], "gap", "Gap nativo MILP (%)")
    boxes(axes[1], [dict(r, gap=100 * r["rel_relative_gap"]) for r in periods if r.get("rel_relative_gap") is not None],
          "gap", "Gap certificado REL-EVAL (%)")
    store(fig, "05_gaps", "Gaps con alcance explícito")

    fig, axis = plt.subplots(figsize=(10, 5))
    values = sorted(tables["solver_summary"], key=lambda r: (r["phase"], r["model"], r["leaves"], r["environment"]))
    labels = [f'{r["environment"]}/B{r["leaves"]} {r["method"]}/{r["model"]}' for r in values]
    axis.bar(range(len(labels)), [r["optimal_pct"] or 0 for r in values])
    axis.set_xticks(range(len(labels)), labels, rotation=90, fontsize=5)
    axis.set(ylabel="Óptimos certificados (%)", ylim=(0, 100))
    store(fig, "06_optimalidad", "Certificados de optimalidad por subproblema")

    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    series(axes[0], summary, "pre_total_seconds", "Segundos predecisión")
    series(axes[1], summary, "post_total_seconds", "Segundos posdecisión")
    store(fig, "07_escalabilidad", "Tiempo por tamaño de árbol")

    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    series(axes[0], summary, "fill_rate", "Fill rate")
    series(axes[1], summary, "lost_sales", "Ventas perdidas por trayectoria")
    store(fig, "08_servicio", "Servicio y ventas perdidas")

    time = tables["time_profiles"]
    sizes = sorted({r["leaves"] for r in time})
    fig, axes = plt.subplots(max(1, len(sizes)), 1, figsize=(10, 3 * max(1, len(sizes))), squeeze=False)
    for b, axis in zip(sizes, axes.flat):
        series(axis, [r for r in time if r["leaves"] == b], "inventory", f"B{b} · inventario", x="period")
    store(fig, "09_inventario", "Evolución temporal del inventario")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4))
    if sizes:
        center = sizes[len(sizes) // 2]
        shown = [r for r in time if r["leaves"] == center]
        series(axes[0], [dict(r, price=mean(r[f"price_{i}"] for i in range(1, 5))) for r in shown],
               "price", "Precio medio entre productos", x="period")
        series(axes[1], shown, "orders", "Compra total", x="period")
    store(fig, "10_precios_y_compras", "Precios y compras · tamaño de árbol central")

    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    series(axes[0], summary, "pre_fallback_pct", "Respaldos pre (%)")
    series(axes[1], summary, "post_fallback_pct", "Respaldos post (%)")
    store(fig, "11_respaldos", "Frecuencia de respaldos")

    fig, axis = plt.subplots(figsize=(8, 5))
    for method in METHODS:
        points = [r for r in summary if r["method"] == method]
        if points:
            axis.scatter([r["iteration_seconds"] for r in points], [r["profit_per_period"] for r in points],
                         color=colors[method], label=method, s=22)
            for r in points:
                axis.annotate(f'{r["environment"]}/B{r["leaves"]}', (r["iteration_seconds"], r["profit_per_period"]),
                              fontsize=6)
    if summary:
        axis.legend()
        by_environment = defaultdict(list)
        for row in summary:
            by_environment[row["environment"]].append(row)
        for env, options in by_environment.items():
            ordered = sorted(options, key=lambda row: (row["iteration_seconds"], -row["profit_per_period"]))
            best, frontier = float("-inf"), []
            for row in ordered:
                if row["profit_per_period"] > best:
                    frontier.append(row)
                    best = row["profit_per_period"]
            axis.plot([row["iteration_seconds"] for row in frontier],
                      [row["profit_per_period"] for row in frontier], alpha=.4,
                      linestyle="--" if env == "U11" else "-", color="black")
    axis.set(xlabel="Segundos por trayectoria", ylabel="Beneficio medio por periodo")
    store(fig, "12_calidad_tiempo", "Calidad económica frente a tiempo")


def main():
    cli = parser(__doc__)
    args = cli.parse_args()
    output = args.root / "analysis"
    tables = aggregate(output)
    figures(output, tables)
    print(f"{len(tables['paired_contrasts'])} contrasts and 12 groups of figures in {output}")


if __name__ == "__main__":
    main()
