# ATO-Pricing — paquete de trabajo para CODEX

Preparado para Franco Quezada · 21 de diciembre de 2026 · Versión documental 2.0.

## Estado y objetivo

Consolidar, validar y eventualmente extender el trabajo de Vicente Arce sobre joint pricing y operaciones ATO multietapa con demanda y lead times inciertos. El código CPLEX de H0–H3.2 está implementado y validado localmente; el último hito de código antes de esta actualización documental es el commit 74ccb0ac (TS-COMMIT y TS-CLAIRVOYANT). No se afirma que la auditoría remota independiente de H3.2 esté concluida.

## Cómo continuar

1. Desde el checkout local de Joint_pricing_ATO, ejecutar `git pull --ff-only origin main` si la copia de trabajo está preparada.
2. Abrir ese checkout en CODEX, leer AGENTS.md y este documento.
3. Ejecutar íntegramente [prompts/02_vector_ldr.md](prompts/02_vector_ldr.md). El encargo cubre E-LDR-V y SD-LDR-V; no incluye aún las escalares ni el estudio OOS completo.
4. Usar CPLEX local, conservar las regresiones y entregar el informe y resultados reproducibles. No publicar cambios sin autorización.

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
| [prompts/02_vector_ldr.md](prompts/02_vector_ldr.md) | Encargo vigente H3.3.1–H3.3.2. |

El manuscrito y el README adjuntado se incluyen como referencias de solo lectura:

- [references/Manuscrito_VicenteArce.pdf](references/Manuscrito_VicenteArce.pdf).
- [references/README_legacy_attached.md](references/README_legacy_attached.md).

El README adjuntado describe una versión anterior de la estructura del proyecto. No se debe tratar como inventario actualizado del repositorio.

## Qué está definido y qué sigue abierto

Diseño factorial de cuatro familias: E-LDR-V, SD-LDR-V, E-LDR-S y SD-LDR-S. V usa pesos por precio y S una regla escalar de precio; SD añade inventario disponible a la misma historia exógena. No hay binarias de pricing en el entrenamiento principal de LDR. El catálogo discreto se conserva para la comparación operativa principal; el experimento continuo es separado. Véanse [decisiones](docs/decisions.md) y [reglas de decisión](docs/decision_rules.md).

H0–H2: informes [auditoría](docs/implementation_audit.md) y [validación base](docs/baseline_validation_report.md). H3.2: [validación two-stage](docs/h3_2_two_stage_validation_report.md). La validación local reportada en H3.2 comprende 35 pruebas y las 13 referencias analíticas H2.

Pendientes: validar las LDR vectoriales; desarrollar las escalares; completar el controlador causal SD, incluido el selector futuro dependiente de estados; adaptar una política de literatura y realizar la comparación fuera de muestra. No se declaran resultados LDR antes de ejecutar las pruebas.

## Uso y mantenimiento

Las referencias a rutas futuras dentro del repositorio son contratos de organización, no archivos ya implementados. Los documentos se actualizarán cuando una decisión abierta se cierre o una prueba aporte evidencia nueva. Las conclusiones científicas deben proceder de resultados reproducibles, no de la posición de una política en el plan.
