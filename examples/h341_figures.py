"""Consolidate the H3.4.1 JSON results and draw nine reproducible figures."""

from argparse import ArgumentParser
import csv
import json
from pathlib import Path

from ato_pricing.ldr_diagnostics import feature_ranks, inventory_rank_diagnostics
from ato_pricing.vector_rule import FeatureScales
from h341_common import DESIGN, RESULTS, read_json, setup, training_tree
from h341_experiment import EV, SDV, IH, MAX, MIN, FREE
from h341_scalar import E as ES, SD as SDS, FREE_QP, FREE_UB

TREES = ("B16", "B81", "B128")
SIZES = (2, 5, 10)
POLICIES = ("MS-RH", "TS-COMMIT", MAX, MIN, EV, SDV, IH, ES, SDS)
SCALAR = (FREE_QP, FREE_UB, ES + "-QP", ES + "-AO", ES + "-LB", ES + "-UB", ES,
          SDS + "-AO-LP", SDS + "-AO-QP", SDS + "-AO-CVX", SDS)
VECTOR = (FREE, EV, SDV, IH)
LABEL = {FREE: "V libre", FREE_QP: "S libre QP", FREE_UB: "S libre UB", IH: "IH-V-v0",
         ES + "-QP": "E-S QP", ES + "-AO": "E-S AO", ES + "-LB": "E-S LB", ES + "-UB": "E-S UB",
         SDS + "-AO-LP": "SD-S AO-LP", SDS + "-AO-QP": "SD-S AO-QP", SDS + "-AO-CVX": "SD-S AO-CVX"}
COLORS = ("#1b4965", "#117969", "#a14b08", "#80336f", "#cd5c20", "#2d6d21", "#6655a2", "#ac5258", "#4f6770")


def write_csv(path, rows):
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def validate_matrix(data):
    baseline = data["B16-K2"]
    for case, payload in data.items():
        if (payload["test_panel"] != baseline["test_panel"] or payload["online"] != baseline["online"]
                or payload["instance"]["bom"] != baseline["instance"]["bom"]):
            raise ValueError(f"{case}: different panel, online design or BOM")
        if len(payload["execution"]) + len(payload["unavailable_policies"]) != len(POLICIES):
            raise ValueError(f"{case}: missing policy status")
        reference = data[f"{payload['tree']}-K2"]
        for name in SCALAR:
            row = payload["methods"].get(name)
            if row is None:
                continue
            original = reference["methods"][name]
            if row["incumbent"] != original["incumbent"] or row["calls"] != original["calls"]:
                raise ValueError(f"{case}: scalar method {name} has a different training history")
            if payload["catalog_size"] != 2 and row["new_calls"] != 0:
                raise ValueError(f"{case}: reused scalar fit counted as a new solve")
        for name, run in payload["execution"].items():
            if len(run["runs"]) != len(payload["test_panel"]):
                raise ValueError(f"{case}: missing trajectory for {name}")
            for path, replay in zip(payload["test_panel"], run["runs"], strict=True):
                periods = replay["simulation"]["periods"]
                if not replay["verification"]["passed"] or [p["state"]["shock"] for p in periods] != path["shocks"]:
                    raise ValueError(f"{case}: invalid replay for {name}")
                for period in periods:
                    prices = period["state"]["action"]["prices"]
                    if any(p not in grid for p, grid in zip(prices, payload["catalogs"], strict=True)):
                        raise ValueError(f"{case}: executed price outside the common catalog")


def tables(data, directory):
    methods, calls, online, ranks, losses, matches, paired = [], [], [], [], [], [], []
    for case, payload in data.items():
        key = {"case": case, "tree": payload["tree"], "catalog_size": payload["catalog_size"],
               "effective_leaves": payload["effective_leaves"]}
        for name, row in payload["methods"].items():
            report = row["report"] or {}
            fields = {k: v for k, v in row.items() if not isinstance(v, (dict, list))}
            methods.append({**key, **fields, **{f"certificate_{k}": v for k, v in row["certificate"].items()},
                            "stop_reasons": " / ".join(row["stops"]),
                            **{f"selected_{k}": report.get(k) for k in
                               ("variable_count", "constraint_count", "binary_variables", "integer_variables",
                                "status", "status_code", "best_bound", "relative_gap", "optimal")},
                            "projected_benefit": (row.get("projected") or {}).get("benefit"),
                            "projection_seconds": (row.get("projected") or {}).get("wall_seconds")})
            for index, call in enumerate(row["calls"], 1):
                calls.append({**key, "method": name, "call": index, "reused": row.get("reused_across_catalogs", False),
                              **{k: v for k, v in call.items() if k != "options"},
                              "limit_seconds": call["options"]["time_limit"]})
        for name, row in payload["execution"].items():
            online.append({**key, "policy": name, **row["summary"]})
        for row in payload["rank"]:
            ranks.append({**key, **{k: json.dumps(v) if isinstance(v, list) else v for k, v in row.items()}})
        l = payload["loss"]
        free_qp = payload["methods"].get(FREE_QP, {}).get("incumbent")
        scalar_e = payload["methods"][ES]["incumbent"]
        losses.append({**key, **{k: v for k, v in l.items() if not isinstance(v, dict)},
                       "scalar_exact_loss_from_full_row_rank": 0.0
                       if payload["scalar_e_bound_transfer_allowed"] else None,
                       "free_QP_minus_E_scalar_incumbents": free_qp - scalar_e
                       if free_qp is not None and scalar_e is not None else None,
                       **{f"{domain}_{k}": v for domain, interval in l.items() if isinstance(interval, dict)
                          for k, v in interval.items()}})
        ih = payload["ih_vs_max"]
        if ih is not None:
            matches.append({**key, **{k: json.dumps(v) if isinstance(v, (dict, list)) else v for k, v in ih.items()}})
        for name, row in payload["paired"].items():
            paired.append({**key, "comparison": name, "mean": row["mean"],
                           **{f"path_{i}": v for i, v in enumerate(row["paths"], 1)}})
    for name, content in (("training", methods), ("subproblems", calls), ("operations", online),
                          ("ranks", ranks), ("restriction_cost", losses), ("ih_vs_max", matches), ("paired", paired)):
        write_csv(directory / f"{name}.csv", content)


def candidate_rank_table(data, directory, config):
    """Include the operational fits of intermediate verified blocks as well as winners."""
    _, _, instance, process, seeds, _ = setup(config)
    scales = FeatureScales.unit(instance)
    rows = []

    def candidates(fit, path=()):
        if isinstance(fit, dict):
            verification = fit.get("verification")
            if verification and verification["passed"] and "solution" in fit:
                physical = verification.get("physical", verification)
                if "ledger" in physical:
                    yield "/".join(path), {r["pre_node"]: r["available"] for r in physical["ledger"].values()}
            else:
                for key, value in fit.items():
                    if key not in ("verification", "solution", "training_tree"):
                        yield from candidates(value, (*path, key))
        elif isinstance(fit, list):
            for i, value in enumerate(fit):
                yield from candidates(value, (*path, str(i + 1)))

    for tree_name in TREES:
        tree = training_tree(instance, process, seeds, data[f"{tree_name}-K2"]["branching"])
        exogenous = feature_ranks(tree, scales)
        scalar = read_json(directory / f"scalar-{tree_name}.json.gz")
        sources = [(f"{tree_name}-K2/K5/K10",
                    {"candidate_fits": scalar["candidates"], "selected_fits": scalar["models"]})]
        for size in SIZES:
            case = f"{tree_name}-K{size}"
            sources.append((case, read_json(directory / f"{case}-candidates.json.gz")["training"]))
        for source, archive in sources:
            for fit, state in candidates(archive):
                for phi, diag in zip(exogenous, inventory_rank_diagnostics(tree, scales, state, exogenous),
                                     strict=True):
                    rows.append({"case": source, "candidate": fit, "period": phi.period, "rank_phi": phi.rank,
                                 "rank_psi": diag["augmented"].rank, "rank_increment": diag["rank_increment"],
                                 "residual_norms": json.dumps(diag["residual_norm_by_component"]),
                                 "residual_singular_values": json.dumps(diag["residual_singular_values"]),
                                 "dependency_tolerance": diag["dependency_tolerance"]})
    write_csv(directory / "candidate_ranks.csv", rows)


def figures(data, directory):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    matplotlib.rcParams.update({"font.family": "DejaVu Sans", "axes.spines.top": False,
                                "axes.spines.right": False, "pdf.fonttype": 42, "axes.titleweight": "bold"})
    cases = tuple(data)
    conditions = data[cases[0]]["training"]
    subtitle = (f"CPLEX · 1 hilo · global {conditions['global_seconds']} s · bloque "
                f"{conditions['block_seconds']} s · planificación online B16")
    tree_titles = {tree: f"{tree} · {data[f'{tree}-K2']['effective_leaves']} hojas" for tree in TREES}
    tags = {case: f"{case}\n{data[case]['effective_leaves']} hojas" for case in cases}

    def save(fig, name, title):
        fig.suptitle(title + "\n" + subtitle, fontsize=13, fontweight="bold")
        for suffix in ("pdf", "png"):
            fig.savefig(directory / f"{name}.{suffix}", bbox_inches="tight", dpi=170)
        plt.close(fig)

    def label(name):
        return LABEL.get(name, name)

    def axis(ax):
        ax.grid(axis="y", alpha=.2)
        ax.set_axisbelow(True)

    def heat(ax, matrix, row_names, col_names, *, decimal=0, log=False, palette="Blues", bound=None):
        numbers = np.array([[np.nan if x is None else x for x in row] for row in matrix])
        values = np.log1p(numbers) if log else numbers
        image = ax.imshow(values, aspect="auto", cmap=palette, vmin=0 if bound else None, vmax=bound)
        for i, row in enumerate(numbers):
            for j, value in enumerate(row):
                rgb = image.cmap(image.norm(values[i, j]))[:3]
                luminance = sum(weight * ((channel + .055) / 1.055) ** 2.4
                                for weight, channel in zip((.2126, .7152, .0722), rgb))
                color = "white" if not np.isnan(value) and luminance < .20 else "#111111"
                ax.text(j, i, "—" if np.isnan(value) else f"{value:.{decimal}f}", ha="center",
                        va="center", color=color, fontsize=6.8)
        ax.set_xticks(range(len(col_names)), col_names, fontsize=6.6)
        ax.set_yticks(range(len(row_names)), row_names, fontsize=7.1)
        ax.tick_params(length=0)

    # 1. Nodes and matrices derived from explicitly identified operational states.
    fig, grid = plt.subplots(3, 3, figsize=(12, 8), sharex=True, layout="constrained")
    sources = (("Phi", "Φ exógena", "#052d45"), ("MS-TREE", "Ψ MS-TREE", COLORS[1]),
               (EV, "Ψ E-LDR-V", COLORS[2]), (SDV, "Ψ SD-LDR-V-AO", COLORS[3]),
               (ES, "Ψ E-LDR-S", COLORS[5]), (SDS, "Ψ SD-LDR-S", COLORS[6]))
    for ax, case in zip(grid.flat, cases, strict=True):
        payload = data[case]
        ax.set_title(tags[case].replace("\n", " · "), loc="left", fontsize=9)
        rows = payload["rank"]
        nodes = [r for r in rows if r["source"] == "Phi"]
        ax.plot([r["period"] for r in nodes], [r["nodes"] for r in nodes], color="0.5",
                linestyle=":", linewidth=1.6, label="Nodos predecisión")
        for i, (source, name, color) in enumerate(sources):
            series = [r for r in rows if r["source"] == source]
            if series:
                ax.plot([r["period"] for r in series], [r["rank"] for r in series], c=color,
                        linewidth=1.1, marker=("o", "s", "^", "x", "D", "P")[i], markersize=4, label=name)
        ax.set_xticks((1, 2, 3, 4))
        axis(ax)
    grid[-1, 1].set_xlabel("Periodo")
    fig.supylabel("Número de nodos o rango")
    fig.legend(*grid[0, 0].get_legend_handles_labels(), loc="outside lower center", ncols=4, frameon=False)
    save(fig, "01_capacity", "Capacidad representacional con estados fijados")

    # 2. Nominal and free affine coefficients, invariant in number of histories.
    fig, grid = plt.subplots(1, 2, figsize=(10, 4), layout="constrained")
    for ax, key, title in zip(grid, ("nominal_coefficients", "independent_coefficients"),
                              ("Nominales", "Libres tras identidades"), strict=True):
        for i, name in enumerate((EV, SDV, ES, SDS)):
            ax.plot(SIZES, [data[f"B16-K{k}"]["methods"][name][key] for k in SIZES], label=name,
                    c=COLORS[i], marker=("o", "s", "^", "D")[i])
        ax.set_title(title + " · B16/B81/B128")
        ax.set_xlabel("Precios por producto")
        ax.set_ylabel("Número de coeficientes")
        ax.set_xticks(SIZES)
        axis(ax)
    fig.legend(*grid[0].get_legend_handles_labels(), loc="outside lower center", ncols=4, frameon=False)
    save(fig, "02_dimensions", "Dimensionalidad de las cuatro familias")

    # 3. Selected solve and maximum across calls in each method.
    names = ("MS-TREE", "TS-COMMIT", *VECTOR, *SCALAR)
    fig, grid = plt.subplots(3, 2, figsize=(15, 15), layout="constrained")
    for i, (key, max_key, name) in enumerate((("variable_count", "max_variables", "Variables"),
                                              ("constraint_count", "max_constraints", "Restricciones"),
                                              ("binary_variables", "max_binaries", "Binarias"))):
        for j, caption in enumerate(("Resolución seleccionada", "Máximo del método")):
            ax = grid[i, j]
            values = []
            for method in names:
                records = [data[case]["methods"].get(method, {}) for case in cases]
                values.append([(r.get("report") or {}).get(key) if j == 0 else r.get(max_key) for r in records])
            heat(ax, values, [label(k) for k in names], [tags[c] for c in cases], log=True)
            ax.set_title(f"{name} · {caption}", loc="left", fontsize=10)
    save(fig, "03_problem_sizes", "Tamaño de problemas y subproblemas")

    # 4. Relaxed vector objectives and the conditional IH benchmark.
    fig, grid = plt.subplots(1, 3, figsize=(12, 4.2), layout="constrained")
    for ax, tree in zip(grid, TREES, strict=True):
        ax.set_title(tree_titles[tree], loc="left")
        for i, method in enumerate(VECTOR):
            rows = [data[f"{tree}-K{k}"]["methods"][method] for k in SIZES]
            ax.plot(SIZES, [r["objective"] for r in rows], marker=("o", "s", "^", "D")[i],
                    c=COLORS[i], linestyle="--" if method == IH else "-",
                    label=label(method) + (" (pesos fijos)" if method == IH else ""))
        ax.set_xlabel("Precios por producto")
        ax.set_xticks(SIZES)
        ax.set_ylabel("Objetivo de entrenamiento")
        axis(ax)
    fig.legend(*grid[0].get_legend_handles_labels(), loc="outside lower center", ncols=4, frameon=False)
    save(fig, "04_vector_quality", "Calidad vectorial en árbol")

    # 5. True objective values as incumbents, with a same-domain upper bound.
    fig, grid = plt.subplots(1, 3, figsize=(12, 5.8), sharey=True, layout="constrained")
    for ax, tree in zip(grid, TREES, strict=True):
        payload = data[f"{tree}-K2"]
        for y, method in enumerate(SCALAR):
            row = payload["methods"].get(method)
            if not row or row["incumbent"] is None:
                continue
            incumbent = row["incumbent"]
            bound = row["certificate"]["upper"]
            color = COLORS[0] if method.startswith("S-FREE") else COLORS[2] if method.startswith(ES) else COLORS[5]
            if bound is not None:
                ax.plot([incumbent, bound], [y, y], c=color, alpha=.5)
                ax.scatter(bound, y, marker="|", c=color, s=90)
            ax.scatter(incumbent, y, c=color, s=24, marker=">" if row["time_limited_calls"] else "o")
        ax.set_title(tree_titles[tree] + " · K2/K5/K10", loc="left", fontsize=9)
        ax.set_xlabel("Beneficio continuo")
        ax.set_yticks(range(len(SCALAR)), [label(n) for n in SCALAR])
        axis(ax)
    grid[0].invert_yaxis()
    save(fig, "05_scalar_quality", "Incumbentes y cotas escalares · punto o triángulo = incumbente · barra = cota")

    # 6. Time per catalog across trees. Symbols show any time-limited solve.
    fig, grid = plt.subplots(2, 3, figsize=(13, 7.8), sharey="row", layout="constrained")
    timings = (("Discreto y vectorial", ("MS-TREE", "TS-COMMIT", *VECTOR)), ("Escalar continuo", SCALAR))
    for row_index, (domain, timed_names) in enumerate(timings):
        for ax, size in zip(grid[row_index], SIZES, strict=True):
            ax.set_title(f"{domain} · K{size}", loc="left", fontsize=9)
            for i, method in enumerate(timed_names):
                rows = [data[f"{tree}-K{size}"]["methods"].get(method, {}) for tree in TREES]
                values = [r.get("full_seconds", r.get("wall_seconds")) for r in rows]
                color = COLORS[i % len(COLORS)]
                ax.plot(range(3), values, c=color, marker="o", markersize=3, label=label(method),
                        linestyle="--" if i >= len(COLORS) else "-")
                for j, row in enumerate(rows):
                    if row.get("time_limited_calls") and values[j]:
                        ax.scatter(j, values[j], marker="x", s=32, c=color, zorder=5)
            ax.set_xticks(range(3), [str(data[f"{tree}-K{size}"]["effective_leaves"]) for tree in TREES])
            ax.set_xlabel("Hojas efectivas")
            ax.set_yscale("log")
            axis(ax)
        grid[row_index, 0].set_ylabel("Tiempo total del método (s)")
        grid[row_index, 2].legend(frameon=False, loc="upper left", bbox_to_anchor=(1, 1),
                                  fontsize=7, ncols=1)
    save(fig, "06_runtime", "Costo total de entrenamiento · × = límite · S compartido por los tres catálogos")

    # 7. Economic gains in training and in executed trajectories, separately.
    fig, grid = plt.subplots(2, 1, figsize=(12, 6), sharex=True, layout="constrained")
    for ax, training in zip(grid, (True, False), strict=True):
        for i, (domain, pair) in enumerate((("V", f"{SDV} - {EV}"), ("S", f"{SDS} - {ES}"))):
            values = [data[c]["loss"].get(f"{domain}_sd_incumbent_gain") if training else
                      data[c]["paired"].get(pair, {}).get("mean") for c in cases]
            ax.bar(np.arange(len(cases)) + (i - .5) * .32, [np.nan if v is None else v for v in values],
                   width=.29, color=COLORS[i], label=domain)
        ax.set_ylabel("SD − E")
        ax.set_title("Incumbentes de entrenamiento por dominio" if training else "Beneficio ejecutado medio",
                     loc="left")
        ax.axhline(0, color="0.4", linewidth=.7)
        axis(ax)
    grid[1].set_xticks(range(len(cases)), [tags[c] for c in cases], fontsize=8)
    grid[0].legend(frameon=False)
    save(fig, "07_inventory_value", "Diferencias observadas al añadir inventario")

    # 8. Separate domains, with marker shape distinguishing catalogs.
    fig, grid = plt.subplots(3, 3, figsize=(13, 9.2), layout="constrained")
    cohorts = ((FREE, EV, SDV), (FREE_QP, ES + "-QP", ES, SDS), POLICIES)
    for i, cohort in enumerate(cohorts):
        for j, tree in enumerate(TREES):
            ax = grid[i, j]
            ax.set_title(tree_titles[tree], loc="left", fontsize=9)
            for k, method in enumerate(cohort):
                for size, marker in zip(SIZES, ("o", "s", "^"), strict=True):
                    payload = data[f"{tree}-K{size}"]
                    record = payload["execution"].get(method, {}).get("summary") if i == 2 else payload["methods"].get(method)
                    if record is None:
                        continue
                    x, y = ((record["mean_online_seconds"], record["mean_profit"]) if i == 2 else
                            (record.get("full_seconds", record["wall_seconds"]), record["incumbent"]))
                    if x and y is not None:
                        ax.scatter(x, y, c=COLORS[k], marker=marker, s=27, alpha=.85,
                                   label=label(method) if size == 2 else None)
            ax.set_xscale("log")
            ax.set_xlabel("Online por trayectoria (s)" if i == 2 else "Entrenamiento total (s)")
            ax.set_ylabel(("Objetivo vectorial", "Beneficio continuo", "Beneficio ejecutado")[i])
            axis(ax)
            if j == 0:
                ax.legend(frameon=False, fontsize=6.3, loc="best")
    save(fig, "08_quality_time", "Compromiso calidad–tiempo · círculos K2 · cuadrados K5 · triángulos K10")

    # 9. Text-readable heatmaps of the actual execution metrics.
    fig, grid = plt.subplots(2, 2, figsize=(15, 8.5), layout="constrained")
    for ax, key, title in zip(grid.flat, ("mean_profit", "mean_revenue", "costs", "fill_rate"),
                              ("Beneficio", "Ingresos", "Compras + mantenimiento", "Nivel de servicio (%)"), strict=True):
        values = []
        for method in POLICIES:
            row = []
            for case in cases:
                summary = data[case]["execution"].get(method, {}).get("summary")
                if not summary:
                    row.append(None)
                elif key == "costs":
                    row.append(summary["mean_purchases"] + summary["mean_holding"])
                else:
                    value = summary[key]
                    row.append(value * 100 if key == "fill_rate" and value is not None else value)
            values.append(row)
        heat(ax, values, [label(n) for n in POLICIES], [tags[c] for c in cases], decimal=1,
             palette="Oranges" if key == "costs" else "Blues", bound=100 if key == "fill_rate" else None)
        ax.set_title(title, loc="left")
    save(fig, "09_execution", "Políticas ejecutadas · media de tres trayectorias compartidas")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=RESULTS)
    parser.add_argument("--config", type=Path, default=DESIGN)
    args = parser.parse_args()
    data = {f"{tree}-K{k}": read_json(args.results / f"{tree}-K{k}.json") for tree in TREES for k in SIZES}
    validate_matrix(data)
    tables(data, args.results)
    candidate_rank_table(data, args.results, args.config)
    figures(data, args.results)


if __name__ == "__main__":
    main()
