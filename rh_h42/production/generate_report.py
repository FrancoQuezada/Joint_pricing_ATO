"""Generate Markdown and PDF reports from this campaign's consolidated tables."""

from collections import Counter
import textwrap

from estimate import estimate
from production_common import parser, read_json, write
from rh_h42.production.consolidate_results import export_tables


def number(value, decimals=2):
    return "—" if value is None else f"{value:.{decimals}f}"


def build_report(out, workers):
    inputs = read_json(out / "inputs.json")
    results = read_json(out / "economic_summary.json")
    contrasts = read_json(out / "paired_contrasts.json")
    status = Counter(row["status"] for row in read_json(out / "status.json"))
    estimate_rows = estimate(inputs["settings"], workers)
    export_tables(out, {"duration_estimate": estimate_rows["rows"]})
    write(out / "duration_totals.json", estimate_rows)
    cfg = inputs["settings"]
    rows = [f"# H4.2 — {'Prueba técnica' if inputs['kind'] == 'smoke' else 'Campaña de producción'}",
            "", f"Resultados completos disponibles: {status['completed']}/{sum(status.values())}. "
            f"H={cfg['horizon']}, N={cfg['simulation_periods']}, presupuestos "
            f"{cfg['pre_seconds']} s predecisión y {cfg['post_seconds']} s posdecisión. "
            "La unidad estadística es la trayectoria.", "",
            "## Beneficios, servicio y esfuerzo", "",
            "| Ambiente | B | Método | n | Beneficio/periodo | Beneficio total | Fill rate | Perdidas | Tiempo, s |",
            "|---|---:|---|---:|---:|---:|---:|---:|---:|"]
    for row in results:
        values = [row["environment"], row["leaves"], row["method"], row["trajectories"],
                  *(number(row[k]) for k in ("profit_per_period", "profit_total", "fill_rate", "lost_sales", "iteration_seconds"))]
        rows.append("| " + " | ".join(map(str, values)) + " |")
    rows.extend(["", "## Contrastes de beneficio pareados", "",
                 "| Ambiente | B | Contraste | Pares | Media | Mediana | DE | IC 95 % | Dif. % | V/D/E |",
                 "|---|---:|---|---:|---:|---:|---:|---|---:|---|"])
    for row in (r for r in contrasts if r["contrast"] == "policy_profit"):
        pair = f'{row["left_method"]} − {row["right_method"]}'
        interval = ("—" if row["ci_low"] is None else f'[{number(row["ci_low"])}, {number(row["ci_high"])}]')
        values = (row["left_environment"], row["left_leaves"], pair, row["pairs"], number(row["mean"]),
                  number(row["median"]), number(row["sd"]), interval, number(row["mean_difference_pct"]),
                  f'{row["wins"]}/{row["losses"]}/{row["ties"]}')
        rows.append("| " + " | ".join(map(str, values)) + " |")
    rows.extend(["", "## Efectos de B, ambiente y costo de REL-EVAL", "",
                 "Los archivos de análisis incluyen diferencias por trayectoria, intervalos y tamaños pareados para "
                 "las transiciones entre tamaños, U11 frente a U00 y el ahorro computacional MS menos REL-EVAL. "
                 "Los porcentajes se promedian sobre los pares con denominador distinto de cero. El ahorro relativo "
                 "usa el tiempo MS como base. Los otros contrastes usan el valor absoluto de la política o condición de referencia.",
                 "", "## Actividad de CPLEX y efectos temporales", "",
                 "Los gaps nativos del MILP y los gaps certificados de REL-EVAL figuran por separado. "
                 f"Las ventanas económicas inicial y final usan {cfg['early_late_periods']} periodos por extremo. "
                 "Los backups se contabilizan en el beneficio realizado. El inventario y los pedidos finales "
                 "se reportan con sus cantidades y fechas.", "",
                 "## Proyección de capacidad", "",
                 f"Proyección desde el piloto H4.2 para {workers} procesos. Los tres escenarios son "
                 "supuestos de escalamiento y no son intervalos estadísticos.", "",
                 "| Escenario | Horas-proceso | Horas de reloj ideales |", "|---|---:|---:|"])
    for key, row in {**estimate_rows["totals"], "Nominal por límites": estimate_rows["nominal_ceiling"]}.items():
        rows.append(f"| {key} | {number(row['worker_hours'])} | {number(row['wall_hours_ideal'])} |")
    rows.extend(["", "## Artefactos", "", "- [Contrastes detallados](paired_contrasts.csv)",
                 "- [Trayectorias completas](trajectories.csv)", "- [Estado e incidencias](status.csv)",
                 "- [Evidencia CPLEX por llamada](solves.csv)", "- [Desglose de duración](duration_estimate.csv)",
                 "- [Figuras](figures/)"])
    return "\n".join(rows) + "\n"


def pdf_report(path, markdown):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_pdf import PdfPages

    lines = []
    for line in markdown.splitlines():
        if line.startswith("|"):
            lines.append(line)
        else:
            lines.extend(textwrap.wrap(line, width=110) or [""])
    temporary = path.with_name(".report.pdf")
    with PdfPages(temporary) as file:
        for i in range(0, len(lines), 48):
            page = Figure(figsize=(11.7, 8.3))
            page.text(.035, .96, "\n".join(lines[i:i + 48]), va="top", fontsize=7.6, family="monospace")
            page.text(.95, .04, str(i // 48 + 1), fontsize=8)
            file.savefig(page)
    temporary.replace(path)


def main():
    cli = parser(__doc__)
    cli.add_argument("--workers", type=int, default=12)
    args = cli.parse_args()
    if not 1 <= args.workers <= 12:
        cli.error("--workers must be between 1 and 12")
    out = args.root / "analysis"
    report = build_report(out, args.workers)
    temporary = out / ".report.md"
    temporary.write_text(report, encoding="utf-8")
    temporary.replace(out / "report.md")
    try:
        pdf_report(out / "report.pdf", report)
    except ImportError:
        print("Markdown report prepared. PDF requires Matplotlib.")
    print(out / "report.md")


if __name__ == "__main__":
    main()
