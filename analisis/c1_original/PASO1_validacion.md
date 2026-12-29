# Paso 1 — Validación de la campaña H4 de producción (histórico)

> **ESTADO: HISTÓRICO — NO UTILIZAR COMO DIAGNÓSTICO DE LA CAMPAÑA CORREGIDA.**
>
> Actualización del 29-12-2026: el responsable del proyecto informa que la campaña completa fue relanzada después de corregir la tolerancia de inventario (commit `e471a64f`, decisión C.6). Este documento describe exclusivamente la primera ejecución del 22–23 de diciembre, anterior a esa corrección.
>
> Verificación independiente de los archivos publicados en el commit `3b22e05c`: `out/consolidado/is.csv` contiene 1.507 registros para 200 instancias (25 completas); `out/consolidado/oos.csv` contiene 225 registros de 25 instancias S1. El directorio `out/pilot_consolidado/` contiene 120 registros IS y 102 OOS de 10 instancias. Por tanto, esos archivos tampoco son el consolidado de la campaña completa corregida.
>
> La ejecución corregida completa no es verificable con estos artefactos publicados. No interpretar los 175 fallos históricos, la cobertura incompleta ni las estimaciones/recomendaciones de relanzamiento de este documento como el estado actual. No se ha establecido que sea necesario relanzar nuevamente. Los datos definitivos deben consolidarse desde el directorio real de la ejecución corregida y publicarse antes de emitir un nuevo diagnóstico.
>
> Se conserva el contenido original a continuación únicamente para trazabilidad histórica.


> **Nota (2026-12-29):** rutas actualizadas tras separar las campañas. Los datos de esta campaña están en `campaign/h4-c1-ce51d79/` (antes `campaign/production/`) y su análisis en `analisis/c1_original/`. Los scripts se ejecutan con `--campana c1`; véase `analisis/README.md`.

Commit inspeccionado: `ce51d79` (árbol limpio). Datos: `campaign/h4-c1-ce51d79/` (solo lectura).
Fecha: 2026-12-23.

## Reproducir

```bash
PYTHONPATH=src:campaign:examples python3 analisis/01_fallos_is.py --campana c1
PYTHONPATH=src:campaign:examples python3 campaign/consolidate_results.py \
    --root campaign/h4-c1-ce51d79 --out analisis/c1_original/consolidado
python3 analisis/02_validacion_is.py --campana c1
python3 analisis/03_anomalias_is.py --campana c1
```

Salidas en `analisis/c1_original/out/` (`01_fallos_is.csv`, `02_validacion_is.json`, `03_anomalias_is.json` y los CSV de casos).

## Veredicto

**La comparación prevista no es válida con los datos actuales.** Solo 25 de 200 instancias tienen los 12 registros IS y OOS. Las 25 son de S1. S2–S5 tienen 0 instancias completas, igual que la configuración de referencia S4-B256-K10-U00.

## (a) Hechos observados

| Hallazgo | n |
|---|---|
| Fase IS completada | 25/200 (todas S1) |
| IS fallida, `ValueError: Available inventory must be nonnegative` | 175/200 |
| Método caído SD-LDR-S; no se ejecutan IH, MAX-PRICE, S-FREE-QP ni S-FREE-UB | 166 |
| Método caído SD-LDR-V-AO; tampoco se ejecutan E-LDR-S ni los siguientes | 9 |
| Validación y OOS ejecutadas | 25/200 |
| Mínimo de disponibilidad del candidato caído en [−1e-8, 0) | 173/175 |
| Peor valor | −9.95e-9 (la tolerancia de factibilidad del verificador es 1e-7) |
| Fallos no reproducidos desde el checkpoint (los candidatos persistidos no tienen negativos) | 2/175 |

Por cobertura IS de cada método, de 200: V-FREE, MS-TREE, TS-COMMIT, REL-EVAL y E-LDR-V tienen 200. SD-LDR-V-AO y E-LDR-S tienen 191. SD-LDR-S, IH, MAX-PRICE, S-FREE-QP y S-FREE-UB tienen 25.

**Causa.** `project()` ([run_instance.py:54](../campaign/run_instance.py#L54)) entrega a `rule.select` la disponibilidad del ledger sin recortarla. `ScalarRule.evaluate` y `VectorRule.select` exigen `>= 0` sin tolerancia ([data.py:15](../src/ato_pricing/data.py#L15)). El verificador sí recorta con `max(0, ·)` ([scalar_verify.py:43](../src/ato_pricing/scalar_verify.py#L43)) y acepta residuos hasta 1e-7. Dos componentes del mismo código aplican, por tanto, criterios distintos al mismo residuo. Es un error de infraestructura y no un resultado del método.

### Chequeos sobre los registros IS existentes (1507 filas, 200 instancias)

| Chequeo | evaluables | fallos |
|---|---|---|
| Valores no finitos | 82 885 | 0 |
| Beneficio discreto verificado > UB = min(cota MS, LP libre) | 1122 | 0 |
| Beneficio > óptimo MS certificado | 361 | 0 |
| Incumbente MS > cota MS | 200 | 0 |
| LP libre < óptimo MS | 61 | 0 |
| V-FREE ≠ LP de REL-EVAL (mismo problema) | 200 | 0 (diferencia máxima 0.0) |
| Gaps negativos (BKS, certificado, exacto, entrenamiento) | 225 / 1122 / 361 / 1170 | 0 |
| MS "óptimo" con gap nativo > 1e-4 | 61 | 0 |
| Tiempo > presupuesto + 5 s | 1507 | 3 (MS +27.0 s, MS +7.4 s, TS +5.6 s) |
| Outliers de beneficio por celda, z robusto > 5 | 1118 | 0 |

No se encontraron cotas inconsistentes ni valores imposibles en lo que existe.

### Anomalías a seguir (no invalidan la comparación)

1. **IH-V-MANUSCRIPT-v0 = MAX-PRICE** en 23/25 instancias S1; en las 2 restantes MAX-PRICE es mejor.
2. **Calendarios SD inconsistentes con su selector.** El mejor calendario IS es inconsistente en 37/38 casos de SD-LDR-V-AO en S1 y en 17/25 de SD-LDR-S en S1. En total, 91/174. La convención documentada lo admite en el BKS, pero en esos casos el beneficio IS de SD no corresponde a ejecutar la regla SD.
3. **SD-LDR-V-AO = E-LDR-V** (la referencia γ=0 gana) en 51/124: S4 40/66, S5 5/5 y S1 1/38. SD-LDR-V-AO no existe cuando E-LDR-V agota el tiempo (`exogenous_unavailable`, 67/67), lo que afecta sobre todo a S5 (35/40).
4. **MS-TREE agota el tiempo en las 40 instancias S1 y en las 10 S2**, pero es óptimo en 10/10 de S3. El gap certificado mediano de MS es 0.019 % (máximo 0.363 %).
5. **E-LDR-S iguala el óptimo MS** en 8/10 de S4-K2-U00, siempre con el candidato `AO/max`.
6. **TS-COMMIT `invalid_incumbent`** en S4-B256-K10-U01-R01 (1/200).

## (b) Interpretación

Las 25 instancias completas no son una muestra aleatoria del diseño. Pertenecen al sistema más pequeño y quedaron seleccionadas por no presentar residuos numéricos de CPLEX en la proyección SD. Cualquier conclusión global extraída de ellas sería una extrapolación.

## (c) Hipótesis por probar

- Recortar a 0 los residuos dentro de la tolerancia no cambia ningún registro ya completado. Las proyecciones que terminaron no tenían negativos, porque de lo contrario habrían fallado.
- La simulación OOS puede tropezar con el mismo chequeo estricto en S2–S5. Aunque en S1 no ocurrió, no está demostrado que no ocurra.
