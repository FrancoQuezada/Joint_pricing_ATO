# ATO-Pricing — paquete de trabajo para CODEX

Preparado para Franco Quezada · 8 de diciembre de 2026 · Versión documental 1.0.

## Objetivo del paquete

Iniciar una reconstrucción incremental del núcleo de ATO-Pricing con CPLEX, conservando el repositorio anterior como referencia. El objetivo científico es estudiar decisiones conjuntas de precios, reposición y ensamblaje en un sistema ATO multietapa con demanda y lead times inciertos.

La prioridad es obtener una comparación pequeña, causal y reproducible de políticas. La escalabilidad se estudiará después de verificar la formulación y el interés de cada política. Este paquete contiene especificaciones y un prompt; no contiene una implementación nueva ni resultados computacionales.

## Cómo empezar

1. Abrir en CODEX el repositorio de destino o un checkout de trabajo aislado. No hace falta crear otro repositorio remoto para empezar.
2. Incorporar estos documentos conservando sus rutas relativas. Si ya existe un `AGENTS.md`, integrar las instrucciones pertinentes sin borrar instrucciones existentes ni cambios del usuario.
3. Mantener el código anterior disponible como referencia de solo lectura. El repositorio de referencia es [varce104/ATO_PRICING](https://github.com/varce104/ATO_PRICING).
4. Pegar el contenido de [prompts/01_codex_start.md](prompts/01_codex_start.md) en CODEX.
5. Dejar que complete H0–H2 y entregue el informe de validación. El prompt inicial no autoriza a saltar directamente al entrenamiento de todas las LDR ni a experimentos grandes.

Si el destino ya contiene el código anterior, se puede construir el núcleo nuevo en un paquete aislado, por ejemplo `src/ato_pricing/`, sin eliminar el legado. Si el destino está vacío, se crea una estructura mínima. La ubicación concreta se decide tras inspeccionar el workspace; no se supone que un repositorio remoto esté vacío.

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
| [prompts/01_codex_start.md](prompts/01_codex_start.md) | Instrucción inicial lista para copiar. |

El manuscrito y el README adjuntado se incluyen como referencias de solo lectura:

- [references/Manuscrito_VicenteArce.pdf](references/Manuscrito_VicenteArce.pdf).
- [references/README_legacy_attached.md](references/README_legacy_attached.md).

El README adjuntado describe una versión anterior de la estructura del proyecto. No se debe tratar como inventario actualizado del repositorio.

## Qué está definido y qué sigue abierto

**Acordado con el usuario:** usar CPLEX, preservar el trabajo previo, comparar primero las políticas en casos pequeños, revisar escenarios y LDR antes de escalabilidad.

**Convenciones explícitas v0 para que el primer hito sea ejecutable:** precios y pedidos antes de la incertidumbre actual; ensamblaje después; lead time positivo anunciado después de ordenar; observación completa de los shocks después del evento; demanda total recortada en cero; horizonte finito y valor terminal cero. Son supuestos de esta primera especificación, no afirmaciones de que todos estén inequívocamente establecidos en el manuscrito.

**Abierto para H3:** representación exacta del precio discreto en la LDR, alcance de la optimalidad de la SD-LDR y adaptación concreta de una política de la literatura. Estas decisiones no bloquean la construcción y validación del MILP base.

## Primer resultado esperado de CODEX

Un núcleo pequeño que:

- represente correctamente las historias observables y las llegadas;
- construya y resuelva el MILP multietapa en CPLEX;
- supere casos cuyo resultado se conoce manualmente;
- exporte solución, estado del solver y comprobación independiente de factibilidad;
- documente cualquier diferencia respecto al legado.

Si CPLEX no está accesible desde el entorno donde se ejecuta CODEX, se completa el trabajo independiente del solver y se informa qué validación falta ejecutar en el PC del usuario. La instalación de CPLEX en el PC no implica que exista en una sesión remota.

## Uso y mantenimiento

Las referencias a rutas futuras dentro del repositorio son contratos de organización, no archivos ya implementados. Los documentos se actualizarán cuando una decisión abierta se cierre o una prueba aporte evidencia nueva. Las conclusiones científicas deben proceder de resultados reproducibles, no de la posición de una política en el plan.
