"""Rebuild consolidated JSON, CSV and figures using only saved H3.5 artifacts."""

from argparse import ArgumentParser
import csv
import json
from math import fsum
from pathlib import Path

from ato_pricing.experiment_statistics import by_training_block, paired
from h35_common import ES, EV, FAMILIES, RESULTS, SDS, SDV, SUPPORTED_POLICIES, digest, read_json, write_json
from h35_evaluation import read_manifest

MAIN_PAIRS = ((SDV, EV), (SDS, ES), (ES, EV), (SDS, SDV),
              *((n, ref) for n in FAMILIES for ref in ("MS-RH", "TS-COMMIT")))
PALETTE = ("#1e5371", "#21877d", "#a05a20", "#854475", "#35444e", "#6a5495", "#a33c32", "#496228", "#7d6757", "#00596c")


def _long_ledger(label, seed, rows, policy):
    for run in rows:
        for period in run["simulation"]["periods"]:
            state = period["state"]
            yield {"case": label, "seed": seed, "policy": policy, "trajectory": run["trajectory"],
                   "period": state["before"]["period"], "prices": state["action"]["prices"],
                   "orders": state["action"]["orders"], "available": state["before"]["available"],
                   "shock": state["shock"], "demand": state["demand"], "sales": period["sales"],
                   "lost_sales": period["lost_sales"], "inventory": period["ending_inventory"],
                   "pipeline": state["pending"], "revenue": period["revenue"],
                   "purchases": period["purchases"], "holding": period["holding"], "profit": period["profit"]}


def load_runs(root, case=None, family=None, replay=None):
    records = {}
    filename = "test.json.gz" if replay is None else f"test-{replay}.json.gz"
    for manifest_path in sorted((root / "runs").glob("*/manifest.json")):
        manifest = read_manifest(manifest_path)
        if case is not None and manifest["case"] != case:
            continue
        policies = manifest["policies"]
        if family is not None and family not in policies:
            continue
        # The default report concerns complete comparisons, not individual-family experiments.
        if family is None and len(policies) == 1:
            continue
        test_path = manifest_path.with_name(filename)
        if not test_path.is_file():
            raise FileNotFoundError(f"Unfinished required test stage: {test_path}")
        test = read_json(test_path)
        if (test["manifest_hash"] != digest(manifest) or not test["verified"]
                or test["panel_hash"] != digest(test["panel"])):
            raise ValueError(f"{test_path}: unverified test artifact")
        for record in test["policies"].values():
            for path, run in zip(test["panel"], record["runs"], strict=True):
                if (not run["verification"]["passed"] or path["trajectory"] != run["trajectory"]
                        or digest([p["state"]["shock"] for p in run["simulation"]["periods"]]) != digest(path["shocks"])):
                    raise ValueError(f"{test_path}: incomplete or nonpaired trajectory")
        signature = digest({n: manifest[n] for n in ("configuration_hash", "instance_hash", "solver", "online",
                                                      "branching", "policies", "training_version", "evaluation_version")})
        records.setdefault((manifest["case"], signature), []).append((manifest, test, manifest_path.parent))
    if not records:
        raise ValueError("No compatible finished experiment runs")
    names = [name for name, _ in records]
    return {name if names.count(name) == 1 else name + "-" + sig[:8]:
            sorted(rows, key=lambda row: row[0]["training_seed"]) for (name, sig), rows in records.items()}


def consolidate(root, records):
    result, csvs = {}, {name: [] for name in ("training", "solver_calls", "validation", "test_blocks", "stage_timing",
                                               "trajectories", "periods", "paired", "statistics",
                                               "pair_paths", "training_costs")}
    unique_training = set()
    for case, rows in records.items():
        stats, values, pairs = {}, {}, {}
        confidence = rows[0][0]["confidence"]
        if len({m["training_seed"] for m, _, _ in rows}) != len(rows):
            raise ValueError("The same trained adjustment appears multiple times")
        if len({t["panel_hash"] for _, t, _ in rows}) != len(rows):
            raise ValueError("Test panels must be independent across training blocks")
        for manifest, test, run_dir in rows:
            seed = manifest["training_seed"]
            base = {"case": case, "seed": seed}
            stages = manifest["training_stages"]
            for name, data in stages.items():
                stage_id = data["content_hash"]
                shared = stage_id in unique_training
                unique_training.add(stage_id)
                incremental = data["wall_seconds"]
                dependency = {SDV: EV, SDS: ES, "IH-V-MANUSCRIPT-v0": EV}.get(name)
                inclusive = incremental + (stages[dependency]["wall_seconds"] if dependency in stages else 0)
                csvs["training_costs"].append({**base, "method": name, "training_stage": stage_id,
                                               "incremental_seconds": incremental, "full_seconds": inclusive,
                                               "unique_cost_seconds": 0.0 if shared else incremental,
                                               "shared_with_other_block": shared, "source": data["archive_source"],
                                               "new_pipeline_seconds": data["new_wall_seconds"],
                                               "calls": len(data["calls"]), "new_calls": data["new_calls"],
                                               "solver_seconds": data["solver_seconds"],
                                               "construction_seconds": data["construction_seconds"],
                                               "verification_and_overhead_seconds": data["verification_and_overhead_seconds"],
                                               "iterations": data["iterations"], "stop": data["stop"]})
                for i, call in enumerate(data["calls"], 1):
                    csvs["solver_calls"].append({**base, "method": name, "call": i, **call})
            for name, quality in manifest["training_quality"]["families"].items():
                candidate = manifest["selected"][name]
                fit_path = root / "objects" / f"train-{name}" / f"{stages[name]['artifact']}.json.gz"
                raw = read_json(fit_path)["payload"]["candidates"][candidate["method"]]
                if digest(raw) != candidate["fit_hash"]:
                    raise ValueError("Training candidate does not match the manifest")
                call = raw["solution"]["report"]
                dep = {SDV: EV, SDS: ES}.get(name)
                csvs["training"].append({**base, "policy": name, "domain": "vector_relaxed" if name in (EV, SDV)
                                        else "scalar_continuous", "candidate": candidate["id"],
                                        "incumbent": quality["selected"], "best_incumbent": quality["best_incumbent"],
                                        **{f"certificate_{k}": v for k, v in quality["selected_certificate"].items()},
                                        **{f"family_certificate_{k}": v for k, v in quality["family_certificate"].items()},
                                        "solver_status": call["status"], "selected_solver_bound": call["best_bound"],
                                        "variables": call["variable_count"], "constraints": call["constraint_count"],
                                        "binaries": call["binary_variables"],
                                        "nominal_coefficients": quality["nominal_coefficients"],
                                        "independent_coefficients": quality["independent_coefficients"],
                                        "projected_profit": quality["projection"]["value"],
                                        "projection_seconds": quality["projection"]["seconds"],
                                        "loss_interval": quality["loss"],
                                        "state_gain": manifest["training_quality"]["gains"].get(name),
                                        "fit_wall_seconds": stages[name]["wall_seconds"]
                                        + (stages[dep]["wall_seconds"] if dep else 0),
                                        "selected_fit_seconds": raw["wall_seconds"],
                                        "validation_mean": candidate["validation_mean"],
                                        "test_mean": test["policies"][name]["summary"]["mean_profit"]})
            validation = read_json(run_dir / "validation.json.gz")
            if digest(validation) != manifest["validation_hash"]:
                raise ValueError("Validation result no longer matches the frozen manifest")
            timings = {row["validation_stage"]: row for summary in validation["families"].values()
                       for row in summary["candidates"].values()}
            csvs["stage_timing"].append({
                **base, "verified_candidate_checks_seconds": manifest["eligibility_replay_seconds"],
                "validation_candidates": sum(len(x["candidates"]) for x in validation["families"].values()),
                "validation_unique_rules": len(timings),
                "validation_unique_execution_seconds": fsum(r["wall_seconds"] for r in timings.values()),
                "validation_logical_path_evaluations": validation["candidate_path_evaluations"],
                "validation_new_path_evaluations": validation["new_candidate_path_evaluations"],
                "test_execution_seconds": fsum(r["wall_seconds"] for r in test["policies"].values()),
                "test_verification_and_overhead_seconds": fsum(
                    r["simulation_verification_and_overhead_seconds"] for r in test["policies"].values()),
                "test_ledger_reconciliation_seconds": fsum(
                    r["archive_reconciliation_seconds"] for r in test["policies"].values()),
            })
            for family, family_summary in validation["families"].items():
                for cand, row in family_summary["candidates"].items():
                    csvs["validation"].append({**base, "family": family, "candidate": cand,
                                              "selected": cand == family_summary["selection"]["selected"],
                                              "selection_reason": family_summary["selection"]["reason"],
                                              "validation_seconds": row["wall_seconds"],
                                              "validation_stage": row["validation_stage"], "archive_source": row["source"],
                                              "training_objective": row["training_objective"],
                                              "validation_profits": row["profits"], **row["summary"]})
            for name, payload in test["policies"].items():
                runs = payload["runs"]
                values.setdefault(name, {})[seed] = [r["metrics"]["profit"] for r in runs]
                csvs["test_blocks"].append({**base, "policy": name, "paths": len(runs),
                                            "panel_hash": test["panel_hash"], **payload["summary"]})
                for r in runs:
                    csvs["trajectories"].append({**base, "policy": name, "path": r["trajectory"],
                                                "verified": r["verification"]["passed"], **r["metrics"]})
                csvs["periods"].extend(_long_ledger(case, seed, runs, name))
            for left, right in MAIN_PAIRS:
                if left not in test["policies"] or right not in test["policies"]:
                    continue
                differences = paired(test["policies"][left]["runs"], test["policies"][right]["runs"])
                key = f"{left} − {right}"
                pairs.setdefault(key, {})[seed] = list(differences.values())
                csvs["pair_paths"].extend({**base, "comparison": key, "path": path, "difference": value}
                                          for path, value in differences.items())

        stats["policies"] = {name: by_training_block(blocks, confidence) for name, blocks in values.items()}
        stats["paired"] = {name: by_training_block(blocks, confidence) for name, blocks in pairs.items()}
        for name, row in stats["policies"].items():
            csvs["statistics"].append({"case": case, "policy": name, **row["independent_training_blocks"],
                                       "within_block_sd": row["average_within_block_sd"],
                                       "conditional": row["conditional_by_block"],
                                       "pooled_descriptive": row["pooled_descriptive"]})
        for name, row in stats["paired"].items():
            csvs["paired"].append({"case": case, "comparison": name, **row["independent_training_blocks"],
                                   "within_block_sd": row["average_within_block_sd"],
                                   "conditional": row["conditional_by_block"]})
        result[case] = stats
    return result, csvs


def export_csv(path, rows):
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, tuple, dict))
                             else v for k, v in row.items()})


def make_figures(output, stats, tables):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    matplotlib.rcParams.update({"font.family": "DejaVu Sans", "axes.spines.top": False,
                                "axes.spines.right": False, "pdf.fonttype": 42})
    cases = list(stats)
    policies = [n for n in SUPPORTED_POLICIES if any(n in fig["policies"] for fig in stats.values())]
    colors = dict(zip(policies, PALETTE))
    indices = {n: i for i, n in enumerate(policies)}
    train = tables["training"]
    online = tables["test_blocks"]
    path_rows = tables["trajectories"]

    def mean(rows, key):
        data = [r[key] for r in rows if r.get(key) is not None]
        return fsum(data) / len(data) if data else None

    def frame(title, nrows=1):
        fig, grid = plt.subplots(nrows, len(cases), figsize=(6.3 * len(cases), 4.1 * nrows),
                                 squeeze=False, layout="constrained")
        fig.suptitle(title, fontweight="bold")
        return fig, grid

    def axis(ax, title, caption):
        ax.set_title(title, loc="left", fontweight="bold")
        ax.set_ylabel(caption)
        ax.grid(axis="y", alpha=.2)
        ax.set_axisbelow(True)

    def category_axis(ax, names):
        ax.set_xticks(range(len(names)), names, rotation=34, ha="right", fontsize=8)

    def title(case):
        first = next(iter(stats[case]["policies"].values()))
        return f"{case} · {first['independent_training_blocks']['n']} ajustes / {first['pooled_descriptive']['n']} trayectorias"

    def save(fig, name):
        for suffix in ("pdf", "png"):
            fig.savefig(output / f"{name}.{suffix}", bbox_inches="tight", dpi=165)
        plt.close(fig)

    fig, grid = frame("Beneficio ejecutado · media de los ajustes")
    for ax, case in zip(grid[0], cases, strict=True):
        names = list(stats[case]["policies"])
        means = [stats[case]["policies"][n]["independent_training_blocks"]["mean"] for n in names]
        ax.bar(range(len(names)), means, color=[colors[n] for n in names])
        for i, n in enumerate(names):
            vals = stats[case]["policies"][n]["conditional_by_block"].values()
            ax.scatter([i] * len(vals), [r["mean"] for r in vals], c="#222", s=18, zorder=5)
        category_axis(ax, names)
        axis(ax, title(case), "Beneficio")
    save(fig, "01_mean_profit")

    fig, grid = frame("Distribución descriptiva de beneficios por trayectoria")
    for ax, case in zip(grid[0], cases, strict=True):
        names = list(stats[case]["policies"])
        values = [[r["profit"] for r in path_rows if r["case"] == case and r["policy"] == n] for n in names]
        box = ax.boxplot(values, patch_artist=True, positions=range(len(names)),
                         medianprops={"color": "#111", "linewidth": 1.4})
        for patch, name in zip(box["boxes"], names, strict=True):
            patch.set_facecolor(colors[name])
            patch.set_alpha(.48)
        category_axis(ax, names)
        axis(ax, title(case), "Beneficio por trayectoria")
    save(fig, "02_profit_distribution")

    fig, grid = frame("Diferencias pareadas · intervalo t entre ajustes")
    for ax, case in zip(grid[0], cases, strict=True):
        for i, (name, row) in enumerate(stats[case]["paired"].items()):
            group = row["independent_training_blocks"]
            bound = group["interval"]
            if bound:
                ax.plot(bound, [i, i], color="#88a8ba", linewidth=1.5)
            ax.scatter(group["mean"], i, c="#1e5371", s=24, zorder=4)
            ax.scatter([b["mean"] for b in row["conditional_by_block"].values()],
                       [i] * len(row["conditional_by_block"]), c="#a05a20", marker="|", s=43, zorder=5)
        ax.set_yticks(range(len(stats[case]["paired"])), list(stats[case]["paired"]), fontsize=7)
        ax.axvline(0, color="0.5", linestyle="--", linewidth=1)
        ax.set_title(title(case), loc="left")
        ax.set_xlabel("Diferencia de beneficio · marcas = medias por ajuste")
        ax.invert_yaxis()
    save(fig, "03_paired_differences")

    fig, grid = frame("Entrenamiento · costo incremental y costo con la referencia exógena")
    for ax, case in zip(grid[0], cases, strict=True):
        rows = [r for r in tables["training_costs"] if r["case"] == case]
        names = [n for n in (*FAMILIES, "MS-TREE", "TS-COMMIT", "IH-V-MANUSCRIPT-v0") if any(r["method"] == n for r in rows)]
        incremental = [mean([r for r in rows if r["method"] == n], "incremental_seconds") for n in names]
        full = [mean([r for r in rows if r["method"] == n], "full_seconds") for n in names]
        x = np.arange(len(names))
        ax.bar(x - .18, incremental, width=.33, label="Incremental", color="#507f9e")
        ax.bar(x + .18, full, width=.33, label="Completo", color="#d2a35f")
        ax.set_yscale("log")
        category_axis(ax, names)
        axis(ax, title(case), "Segundos por ajuste")
        ax.legend(frameon=False, fontsize=8)
    save(fig, "04_training_time")

    fig, grid = frame("Costo online medio · planning causal")
    for ax, case in zip(grid[0], cases, strict=True):
        names = list(stats[case]["policies"])
        times = [[r["mean_online_seconds"] for r in online if r["case"] == case and r["policy"] == n] for n in names]
        ax.bar(range(len(names)), [fsum(t) / len(t) for t in times], color=[colors[n] for n in names])
        for i, row in enumerate(times):
            ax.scatter([i] * len(row), row, c="0.2", s=15, zorder=4)
        category_axis(ax, names)
        axis(ax, title(case), "Segundos por trayectoria")
    save(fig, "05_online_time")

    fig, grid = frame("Beneficio frente a tiempo online")
    for ax, case in zip(grid[0], cases, strict=True):
        for name in stats[case]["policies"]:
            rows = [r for r in online if r["case"] == case and r["policy"] == name]
            ax.scatter([r["mean_online_seconds"] for r in rows], [r["mean_profit"] for r in rows],
                       color=colors[name], label=name, s=35)
        axis(ax, title(case), "Beneficio medio del ajuste")
        ax.set_xlabel("Segundos online por trayectoria")
        ax.legend(frameon=False, fontsize=7, ncols=2)
    save(fig, "06_profit_time")

    fig, grid = frame("Calidad y costo del entrenamiento por dominio", nrows=2)
    for i, (domain, domain_title) in enumerate((("vector_relaxed", "V · pesos relajados"), ("scalar_continuous", "S · precio continuo"))):
        for ax, case in zip(grid[i], cases, strict=True):
            for name in FAMILIES:
                rows = [r for r in train if r["case"] == case and r["domain"] == domain and r["policy"] == name]
                if rows:
                    ax.scatter([r["fit_wall_seconds"] for r in rows], [r["incumbent"] for r in rows],
                               color=colors[name], label=name, s=38)
            axis(ax, f"{case} · {domain_title}", "Objetivo verificado")
            ax.set_xlabel("Costo completo (s)")
            if ax.has_data():
                ax.set_xscale("log")
                ax.legend(frameon=False, fontsize=7)
    save(fig, "07_incumbent_training_cost")

    fig, grid = frame("Incumbentes seleccionados, cotas superiores y brecha", nrows=2)
    for i, domain in enumerate(("vector_relaxed", "scalar_continuous")):
        for ax, case in zip(grid[i], cases, strict=True):
            rows = [r for r in train if r["case"] == case and r["domain"] == domain]
            for j, r in enumerate(rows):
                incumbent = r["incumbent"]
                bound = r["certificate_upper"]
                if bound is not None:
                    ax.plot([incumbent, bound], [j, j], c=colors[r["policy"]], alpha=.55)
                    ax.scatter(bound, j, marker="|", color=colors[r["policy"]], s=85)
                    ax.annotate(f'{r["certificate_absolute_gap"]:.3f}', (bound, j),
                                xytext=(5, 0), textcoords="offset points", va="center", fontsize=7)
                ax.scatter(incumbent, j, s=28, color=colors[r["policy"]])
            ax.margins(x=.18)
            ax.set_yticks(range(len(rows)), [f'{r["policy"]} / {r["seed"]}' for r in rows], fontsize=7)
            ax.invert_yaxis()
            ax.set_title(case + (" · V relajada" if not i else " · S continua"), loc="left")
            ax.set_xlabel("Objetivo · etiquetas = brecha absoluta")
    save(fig, "08_incumbents_bounds_gaps")

    fig, grid = frame("Dimensión de las reglas congeladas")
    for ax, case in zip(grid[0], cases, strict=True):
        names = [n for n in FAMILIES if any(r["case"] == case and r["policy"] == n for r in train)]
        subset = [[r for r in train if r["case"] == case and r["policy"] == n] for n in names]
        x = np.arange(len(names))
        ax.bar(x - .18, [mean(r, "nominal_coefficients") for r in subset], width=.33, color="#507f9e",
               label="Nominales")
        ax.bar(x + .18, [mean(r, "independent_coefficients") for r in subset], width=.33, color="#d2a35f",
               label="Independientes")
        category_axis(ax, names)
        axis(ax, case, "Coeficientes")
        ax.legend(frameon=False, fontsize=8)
    save(fig, "09_rule_dimensions")

    fig, grid = frame("Entrenamiento, validación y test · escalas por dominio y etapa", nrows=3)
    for j, case in enumerate(cases):
        for i, domain in enumerate(("vector_relaxed", "scalar_continuous")):
            ax = grid[i, j]
            rows = [r for r in train if r["case"] == case and r["domain"] == domain]
            names = list(dict.fromkeys(r["policy"] for r in rows))
            for k, n in enumerate(names):
                selected = [r for r in rows if r["policy"] == n]
                ax.scatter([k] * len(selected), [r["incumbent"] for r in selected], color=colors[n])
            category_axis(ax, names)
            axis(ax, f"{case} · {'V relajada' if i == 0 else 'S continua'}", "Entrenamiento")
        ax = grid[2, j]
        subset = [r for r in train if r["case"] == case]
        names = list(dict.fromkeys(r["policy"] for r in subset))
        for k, n in enumerate(names):
            rows = [r for r in subset if r["policy"] == n]
            for h, row in enumerate(rows):
                x = k + (h - (len(rows) - 1) / 2) * .17
                ax.plot([x - .04, x + .04], [row["validation_mean"], row["test_mean"]], color="0.6")
                ax.scatter(x - .04, row["validation_mean"], color="#1e5371", marker="o",
                           label="Validación" if k == h == 0 else None)
                ax.scatter(x + .04, row["test_mean"], color="#a05a20", marker="D", s=25,
                           label="Test" if k == h == 0 else None)
        category_axis(ax, names)
        axis(ax, case + " · beneficios causales", "Beneficio medio por ajuste")
        ax.legend(frameon=False, fontsize=7)
    save(fig, "10_stage_performance")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=RESULTS)
    parser.add_argument("--output", type=Path, help="Defaults to results/tables_figures")
    parser.add_argument("--case")
    parser.add_argument("--family", choices=FAMILIES)
    parser.add_argument("--replay-name")
    args = parser.parse_args()
    output = args.output or args.results / "tables_figures"
    output.mkdir(parents=True, exist_ok=True)
    records = load_runs(args.results, args.case, args.family, args.replay_name)
    stats, tables = consolidate(args.results, records)
    write_json(output / "consolidated.json", {"diagnostic_only": True, "statistics": stats,
                                             "training": tables["training"], "test_blocks": tables["test_blocks"]})
    for name, rows in tables.items():
        export_csv(output / (name + ".csv"), rows)
    make_figures(output, stats, tables)


if __name__ == "__main__":
    main()
