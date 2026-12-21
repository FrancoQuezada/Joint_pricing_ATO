"""Generate H3.4.0 tables and vector/raster figures from the two result JSONs."""

from argparse import ArgumentParser
import csv
import json
from pathlib import Path


DEFAULT = Path(__file__).resolve().parents[1] / "results/h3_4_0"
TRAINING_COLUMNS = (
    "problem_class", "algorithm", "objective_form", "constraint_form", "guarantee", "objective_kind",
    "objective", "pre_nodes", "nominal_coefficients", "independent_coefficients",
    "tree_price_dimension", "rank_scope", "variables", "constraints", "continuous_variables",
    "integer_variables", "binary_variables", "training_seconds", "accumulated_solver_seconds",
    "training_subproblems", "training_iterations", "archived_training",
)
COLORS = ("#1b4965", "#117969", "#a14b08", "#80336f", "#cd5c20", "#2d6d21", "#6655a2")
MARKERS = ("o", "s", "^", "D", "P", "v", "X")


def write_csv(path, records):
    fields = list(dict.fromkeys(key for row in records for key in row))
    with path.open("w", newline="", encoding="utf-8") as file:
        output = csv.DictWriter(file, fieldnames=fields)
        output.writeheader()
        output.writerows(records)


def tables(data, directory):
    training, problems, operations, paired, ranks, normalization = [], [], [], [], [], []
    for case, payload in data.items():
        for name, row in payload["training"].items():
            record = {"case": case, "policy": name, **{key: row.get(key) for key in TRAINING_COLUMNS},
                      **row["bound_certificate"]}
            solver = row.get("selected_solver_report")
            projection = row.get("projection")
            record["projected_tree_profit"] = projection["solution"]["report"]["objective"] if projection else None
            if solver:
                record.update({f"selected_{k}": solver[k] for k in ("status", "has_incumbent", "optimal",
                                                                    "best_bound", "relative_gap", "solver_seconds")})
            training.append(record)
            for i, subproblem in enumerate(row["subproblem_reports"], 1):
                problems.append({"case": case, "policy": name, "solve": i, **{
                    k: subproblem[k] for k in ("status", "has_incumbent", "optimal", "pre_nodes", "post_nodes",
                                              "variable_count", "constraint_count", "objective",
                                              "best_bound", "relative_gap", "solver_seconds",
                                              "wall_seconds")},
                                 "binary_variables": row["binary_variables"],
                                 "integer_variables": row["integer_variables"],
                                 "continuous_variables": subproblem["variable_count"]
                                                         - row["binary_variables"]
                                                         - row["integer_variables"]})
        for group in ("main", "diagnostic_RH_REL", "historical_normalization_replay"):
            for name, row in payload[group].items():
                operations.append({"case": case, "group": group, "policy": name, **row["summary"]})
        for name, row in payload["paired"].items():
            paired.append({"case": case, "comparison": name, "mean": row["mean"],
                           **{f"path_{i}": v for i, v in enumerate(row["by_trajectory"], 1)}})
        for row in payload["representability"]["exogenous"]:
            ranks.append({"case": case, **row, "singular_values": json.dumps(row["singular_values"])})
        for name, row in payload["normalization"].items():
            metrics = {k: v for k, v in row["historical_vs_normalized"].items() if k != "domain"}
            normalization.append({"case": case, "policy": name, **metrics,
                                  **{f"{side}_{k}": v for side, domain in
                                     row["historical_vs_normalized"]["domain"].items() for k, v in domain.items()},
                                  "training_weight_change": row["training"]["max_weight_change"],
                                  "retrained_selector_changes": row["historical_vs_retrained"]["selector_changes"]})
    for name, records in (("training", training), ("subproblems", problems), ("operations", operations),
                          ("paired", paired), ("rank", ranks), ("normalization", normalization)):
        write_csv(directory / f"{name}.csv", records)


def figures(data, directory):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    matplotlib.rcParams.update({"font.family": "DejaVu Sans", "axes.spines.top": False,
                                "axes.spines.right": False, "pdf.fonttype": 42})

    def save(figure, name):
        for suffix in ("pdf", "png"):
            figure.savefig(directory / f"{name}.{suffix}", bbox_inches="tight", dpi=180)
        plt.close(figure)

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.3), layout="constrained")
    for (case, payload), ax in zip(data.items(), axes, strict=True):
        ax.set_title(case, loc="left", fontweight="bold")
        ax.set_xlabel("Tiempo online medio por trayectoria (ms)")
        ax.set_ylabel("Beneficio ejecutado medio")
        ax.grid(axis="both", alpha=.2)
        for (name, row), color, marker in zip(payload["main"].items(), COLORS, MARKERS, strict=True):
            metrics = row["summary"]
            ax.scatter(1e3 * metrics["mean_online_seconds"], metrics["mean_profit"], c=color,
                       marker=marker, s=56, edgecolors="white", linewidths=.45, label=name)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="outside lower center", ncols=4, frameon=False)
    fig.suptitle("Beneficio causal y tiempo online · Tres trayectorias por caso", fontweight="bold")
    save(fig, "profit_online")

    fig, axes = plt.subplots(2, 2, figsize=(11, 6.5), layout="constrained")
    cohorts = (("Pesos relajados", ("relajacion-libre", "E-LDR-V", "SD-LDR-V-AO")),
               ("Precios continuos", ("E-LDR-S-QP", "E-LDR-S", "SD-LDR-S")))
    for i, (domain, names) in enumerate(cohorts):
        for j, (case, payload) in enumerate(data.items()):
            ax = axes[i][j]
            ax.set_title(f"{case} · {domain}", loc="left", fontweight="bold")
            ax.set_xscale("log")
            ax.set_xlabel("Tiempo total de entrenamiento (s, escala logarítmica)")
            ax.set_ylabel("Objetivo del incumbente")
            ax.ticklabel_format(axis="y", style="plain", useOffset=False)
            ax.grid(axis="both", alpha=.2)
            ax.margins(x=.18, y=.25)
            for k, name in enumerate(names):
                row = payload["training"][name]
                ax.scatter(row["training_seconds"], row["objective"], s=56, marker=MARKERS[k],
                           c=COLORS[k], label="Relajación libre" if name == "relajacion-libre" else name)
            bound = payload["training"][names[-1]]["bound_certificate"]["upper_bound"]
            if bound is not None:
                ax.axhline(bound, linestyle="--", linewidth=1, color="#63666a",
                           zorder=1, label="Cota válida")
            ax.legend(loc="best", frameon=False, fontsize=8)
    fig.suptitle("Calidad y costo de entrenamiento por dominio", fontweight="bold")
    save(fig, "quality_training")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=DEFAULT)
    args = parser.parse_args()
    data = {f"W{size}": json.loads((args.results / f"w{size}.json").read_bytes()) for size in (2, 4)}
    tables(data, args.results)
    figures(data, args.results)


if __name__ == "__main__":
    main()
