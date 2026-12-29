# c1: campaña H4 original

| Campo | Valor |
|---|---|
| Id en `campanas.py` | `c1` |
| Datos crudos | `campaign/h4-c1-ce51d79/` (antes `campaign/production/`). Fuera de Git, solo lectura, 2,0 GB |
| Código | commit `ce51d79c487136ae4d5ace59d590e0197f8b7dde` |
| Identidad de código (IS, validación y OOS) | `fd1f796df9c3b4901918bd8eccb0cfcbcc6ade19996ff7a6391b848d90da76c2`, igual en las 200 instancias |
| Entradas | `configs/h4_campaign.json`, `base_commit` `c1bba71`. Son idénticas a las de c2 |
| Ejecución | 2026-12-22 21:03 a 2026-12-23 06:38 UTC, 12 workers, CPLEX 22.1.1.0 con 1 hilo |
| Estado | **Incompleta.** IS completa en 25 de 200 instancias (todas S1). Hay 1507 de 2400 registros IS y 25 de 240 archivos OOS. 175 instancias abortaron con `ValueError: Available inventory must be nonnegative` |

## Uso

Sirve como evidencia del fallo corregido por el arreglo C.6 (`docs/decisions.md`) y como control de reproducibilidad de c2. **No es fuente de resultados.** Para resultados, véase `../c2_relanzada/`.

## Contenido

| Archivo | Origen |
|---|---|
| `consolidado/` | `consolidate_results.py --root campaign/h4-c1-ce51d79 --out analisis/c1_original/consolidado` |
| `out/00_*`–`out/03_*` | Scripts `00`–`03` con `--campana c1` |
| `PASO1_validacion.md` | Informe del paso 1 de validación (2026-12-23) |
| `CONTEXTO.md` | Contexto del proyecto y de la campaña (2026-12-23) |

Los JSON de `out/` generados antes de la separación no llevan el sello `_campana`. Se regeneraron con `--campana c1` y salieron idénticos, salvo por ese sello.
