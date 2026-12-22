# ATO-Pricing — paquete de trabajo para CODEX

Preparado para Franco Quezada · 22 de diciembre de 2026 · Versión documental 2.1.

## Estado y objetivo

El proyecto estudia precios y operaciones ATO multietapa con demanda y plazos inciertos. H3.5 integra las cuatro familias LDR en un pipeline validado localmente con CPLEX, desde el entrenamiento hasta la comparación fuera de muestra de políticas congeladas. [Informe H3.5](docs/h3_5_experimental_pipeline_report.md)

## Cómo continuar

1. Abrir el checkout local y consultar [AGENTS.md](AGENTS.md) y el [plan de investigación](docs/research_plan.md).
2. Desde la raíz, ejecutar `PYTHONPATH=src python3 examples/h35_pipeline.py --resume` para el piloto B16-K2/B81-K5 con CPLEX.
3. Ejecutar `PYTHONPATH=src python3 examples/h35_reporting.py` para reconstruir las tablas y figuras a partir de los registros.
4. Consultar el informe H3.5 para repetir test desde el manifiesto o ejecutar una familia y una semilla.

El repositorio [varce104/ATO_PRICING](https://github.com/varce104/ATO_PRICING) y el manuscrito de Vicente son referencias de lectura. El prompt 01 se conserva como registro del encargo inicial, no como tarea vigente.

## Documentos y orden de lectura

| Archivo | Función |
|---|---|
| [AGENTS.md](AGENTS.md) | Reglas de trabajo, CPLEX, trazabilidad y definición de terminado. |
| [docs/research_plan.md](docs/research_plan.md) | Preguntas de investigación, hitos y secuencia de comparación. |
| [docs/decisions.md](docs/decisions.md) | Decisiones acordadas, convenciones v0 y cuestiones abiertas. |
| [docs/mathematical_model.md](docs/mathematical_model.md) | Formulación MILP de referencia y relación con el manuscrito. |
| [docs/information_structure.md](docs/information_structure.md) | Cronología, observabilidad, escenarios, pipeline y semillas. |
| [docs/decision_rules.md](docs/decision_rules.md) | Familias LDR, literatura, discretización de precios y dificultades del estado endógeno. |
| [docs/evaluation_framework.md](docs/evaluation_framework.md) | Políticas completas y comparación fuera de muestra. |
| [docs/validation_plan.md](docs/validation_plan.md) | Casos analíticos y criterios de aceptación. |
| [docs/sources_and_audit.md](docs/sources_and_audit.md) | Fuentes, evidencia revisada y límites de la auditoría. |
| [prompts/01_codex_start.md](prompts/01_codex_start.md) | Encargo histórico H0–H2. |
| [prompts/02_vector_ldr.md](prompts/02_vector_ldr.md) | Encargo histórico H3.3.1–H3.3.2. |
| [docs/h3_5_experimental_pipeline_report.md](docs/h3_5_experimental_pipeline_report.md) | Pipeline validado, piloto y comandos reproducibles. |
| [docs/h3_6_rel_eval_validation_report.md](docs/h3_6_rel_eval_validation_report.md) | REL-EVAL en el árbol y referencia causal opcional en W2/W4. |

El manuscrito y el README adjuntado se incluyen como referencias de solo lectura:

- [references/Manuscrito_VicenteArce.pdf](references/Manuscrito_VicenteArce.pdf).
- [references/README_legacy_attached.md](references/README_legacy_attached.md).

El README adjuntado describe una versión anterior de la estructura del proyecto. No se debe tratar como inventario actualizado del repositorio.

## Qué está definido y qué sigue abierto

Diseño factorial de cuatro familias: E-LDR-V, SD-LDR-V, E-LDR-S y SD-LDR-S. V usa pesos por precio y S una regla escalar de precio; SD añade inventario disponible a la misma historia exógena. No hay binarias de pricing en el entrenamiento principal de LDR. El catálogo discreto se conserva para la comparación operativa principal; el experimento continuo es separado. Véanse [decisiones](docs/decisions.md) y [reglas de decisión](docs/decision_rules.md).

H0–H2: informes [auditoría](docs/implementation_audit.md) y [validación base](docs/baseline_validation_report.md). H3.2: [validación two-stage](docs/h3_2_two_stage_validation_report.md). La validación local reportada en H3.2 comprende 35 pruebas y las 13 referencias analíticas H2.

Quedan pendientes el estudio estadístico H4 y las políticas de literatura. La reducción de memoria, la agregación de características y la regularización quedan postergadas.

## Uso y mantenimiento

Las referencias a rutas futuras dentro del repositorio son contratos de organización, no archivos ya implementados. Los documentos se actualizarán cuando una decisión abierta se cierre o una prueba aporte evidencia nueva. Las conclusiones científicas deben proceder de resultados reproducibles, no de la posición de una política en el plan.

## Campaña H4

Consulta el [README de campaña](campaign/README.md) para generar, lanzar, reanudar y analizar las 200 instancias localmente. El [informe H4](docs/h4_experimental_campaign.md) recoge la procedencia de los datos, el presupuesto, los certificados y la validación del lanzador.
