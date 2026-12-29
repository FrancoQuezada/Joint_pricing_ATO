# Reporte general OFICIAL: campaña H4 c2 (corregida y completa)

**Fuente oficial para el paper:** únicamente los datos de `analisis/c2_relanzada/consolidado/` y las salidas c2 de `out/`. Las cifras históricas de c1 que aparecen en la sección 2 se usan exclusivamente como control de reproducibilidad, no se incorporan a las comparaciones de desempeño.

Este reporte cubre la campaña relanzada con el código del commit `e471a64` (tolerancia de inventario C.6). Todas las cifras salen de scripts en `analisis/`. Las marcas significan:

- **[H]**: hecho observado.
- **[I]**: interpretación.
- **[P]**: hipótesis por probar.

## 0. Cómo se calculó

- **Consolidación:** `consolidate_results.py --root campaign/h4-c2-e471a64 --out analisis/c2_relanzada/consolidado`. No se escribió nada en `campaign/`. Las trayectorias están comprimidas (`trajectories.csv.gz`, `trajectories.json.gz`); véase `MANIFIESTO.md`.
- **Validación:**
  - `00_inventario.py`, `02_validacion_is.py` y `03_anomalias_is.py`, con `--campana c2`;
  - salida en `analisis/c2_relanzada/out/`.
- **Resultados:** `07_reporte_general.py --campana c2`, con salida en `analisis/c2_relanzada/out/07_*`.
- **Unidad estadística:** la réplica (`docs/evaluation_framework.md` §6.2).
  - d_r es la media de (A − B) sobre las 100 trayectorias de test comunes.
  - Por celda se informa la media y un IC t al 95 % con n = réplicas en que existen ambas políticas.
- **Políticas ausentes:** no se imputan. Bajan n y se informan en la §4.1.
- **Agregación:** la agregada entre celdas es descriptiva: cuenta las celdas con IC > 0, < 0 o que contiene 0, y da la mediana del efecto en %. Las 20 celdas comparten la semilla de cada réplica, así que no son muestras independientes.
- **Límite online:** el principal es 16 hojas. Los límites 64 y 128 (B3) se tratan aparte.

## 1. Integridad

| Elemento | Esperado | Encontrado |
|---|---:|---:|
| Instancias, 1 lanzamiento cada una, código de salida 0 | 200 | **200** |
| Registros IS | 2400 | **2400** |
| Archivos OOS (180 × 1 + 20 B3 × 3) | 240 | **240** |
| Errores | — | **0** |

- **Ejecución:** del 2026-12-23 16:23 al 2026-12-24 21:47 UTC.
- **Tiempo:** 346 h sumando el tiempo de pared de todas las instancias; la más larga tardó 6,3 h.
- **Memoria:** pico de RSS de 1,4 GiB.

### Chequeos de validación IS

| Chequeo | n evaluable | Fallos |
|---|---:|---:|
| Beneficio discreto > UB = min(cota MS, LP V-FREE) | 1601 | 0 |
| Beneficio > óptimo MS certificado | 536 | 0 |
| Incumbente MS > cota MS | 200 | 0 |
| LP V-FREE < óptimo MS | 60 | 0 |
| LP V-FREE ≠ LP de REL-EVAL | 200 | 0 (diferencia máxima 0) |
| Gaps negativos (BKS, certificado, exacto, entrenamiento) | 536–1601 | 0 |
| Valores no finitos | 132 000 | 0 |
| Tiempo > presupuesto + 5 s | 2400 | 5, todos de MS-TREE; el exceso máximo es 16,4 s, en S4-B1024 |

### Estados que no son fallos pero hay que mostrar

- **E-LDR-V sin incumbente en 900 s:** 64 de 200 instancias.
  - Celdas afectadas: S4-B512, S4-B1024 y S5-U10 (10 de 10 cada una), S4-K20 (9), S5-U00 (9), S5-U11 (9) y S5-U01 (7).
  - Consecuencias en esas instancias: SD-LDR-V-AO queda `exogenous_unavailable` (64), IH también (64), y E-LDR-V y SD-LDR-V-AO quedan sin política OOS.
- **IH sin política OOS:** 70 instancias. Son las 64 anteriores, más 4 con `pricing_unverified` y 2 con `budget_exhausted_during_training`.
- **TS-COMMIT:** 1 instancia con `invalid_incumbent` (S4-B256-K10-U01-R01, la misma que en la campaña original), 17 con `feasible_incumbent` (16 en S5) y 182 óptimas.
- **MS-TREE:** óptimo certificado en 60 de 200 instancias (S3 10/10, S4 49/100, S5 1/40). En el resto se detiene por tiempo, con gap nativo mediano ≤ 0,15 %.
- **S-FREE-QP/UB:** inaplicables por diseño (demanda recortada) en 180 de 200 instancias.
- **[H] El calendario SD de mejor beneficio IS no coincide con lo que elige su propio selector** en 313 de 466 registros:
  - SD-LDR-S: 146/200;
  - SD-LDR-V-AO: 82/136;
  - IH: 85/130.
- **[I] Consecuencia:** el valor IS de SD no siempre corresponde a ejecutar la regla SD. Por eso, para SD solo la OOS es evidencia limpia.

## 2. Control histórico de reproducibilidad frente a c1 (1507 registros comunes; no usar como resultados del paper)

- **[H] IS, métodos que terminan sin depender del reloj:** 1229 de 1237 registros son idénticos. Los 8 distintos son todos de SD-LDR-V-AO:
  - en 4, la disponibilidad cambia porque E-LDR-V terminó justo antes o justo después del límite;
  - en 4, la parada es `incomplete_block`, que también depende del presupuesto.
- **[H] IS, métodos que paran por reloj:** 150 de 270 registros son idénticos.
- **[H] OOS, en las 25 instancias comparables, trayectoria por trayectoria:**
  - E-LDR-V, SD-LDR-V-AO, SD-LDR-S, IH, MAX-PRICE, REL-EVAL-RH y TS-COMMIT: 2500/2500;
  - E-LDR-S: 2400/2500, porque una instancia eligió otro candidato;
  - MS-RH: 2139/2500, por sus resoluciones online con tope de tiempo.
- **[I]** El arreglo de tolerancia no cambió resultados. Las diferencias que aparecen vienen de cortes por tiempo.

## 3. Dentro de la muestra (IS, árbol de entrenamiento)

Las medianas son sobre las instancias con beneficio verificado. El gap es (UB − beneficio)/|UB|. El tiempo es `full_seconds`, que incluye el tiempo de los métodos de los que depende cada uno.

| Método | n verificado | Gap mediano (mejor candidato) | Gap mediano (elegido en validación) | Tiempo mediano | Tiempo máximo |
|---|---:|---:|---:|---:|---:|
| MS-TREE | 200 | 0,02 % | — | 896 s | 916 s |
| REL-EVAL | 200 | 0,54 % | — | 15 s | 79 s |
| SD-LDR-V-AO | 136 | 1,12 % | 1,17 % | 811 s | 895 s |
| E-LDR-V | 136 | 1,27 % | 1,27 % | 244 s | 823 s |
| TS-COMMIT | 199 | 7,53 % | — | 57 s | 901 s |
| IH-V-MANUSCRIPT-v0 | 130 | 11,54 % | — | 306 s | 826 s |
| SD-LDR-S | 200 | 12,85 % | 12,91 % | 159 s | 814 s |
| E-LDR-S | 200 | 12,96 % | 13,30 % | 38 s | 275 s |
| MAX-PRICE | 200 | 12,96 % | — | 1,6 s | 10 s |

- **[H] Las LDR escalares y MAX-PRICE tienen el mismo gap mediano en IS.** IH es idéntica a MAX-PRICE en 38 de 40 instancias de S1.

## 4. Fuera de la muestra (OOS, límite online 16, 100 trayectorias por réplica)

### 4.1 Disponibilidad (instancias con política OOS, de 200)

| Política | Instancias |
|---|---:|
| MS-RH, REL-EVAL-RH, E-LDR-S, SD-LDR-S, MAX-PRICE | 200 |
| TS-COMMIT | 199 |
| E-LDR-V, SD-LDR-V-AO | 136 |
| IH | 130 |

### 4.2 Ranking por instancia (entre las políticas disponibles)

| Política | Veces mejor | Rango medio |
|---|---:|---:|
| **TS-COMMIT** | **185/199** | **1,38** |
| MS-RH | 15/200 | 2,12 |
| REL-EVAL-RH | 0 | 3,16 |
| SD-LDR-V-AO | 0 | 4,35 |
| MAX-PRICE | 0 | 4,88 |
| E-LDR-V | 0 | 5,10 |
| SD-LDR-S | 0 | 6,54 |
| E-LDR-S | 0 | 6,82 |
| IH | 0 | 7,99 |

El beneficio medio por celda y política está en `analisis/c2_relanzada/out/07_beneficio_oos_por_celda.csv`.

### 4.3 Contrastes predefinidos (`evaluation_framework` §6.2)

En las tablas, **Celdas A>B / A<B / n.s.** cuenta las celdas cuyo IC al 95 % está entero por encima de 0, entero por debajo, o contiene 0. **Mediana %** es la mediana entre celdas del efecto en % de B. **Réplicas A gana** cuenta las réplicas con d_r > 0, y entre paréntesis los empates.

| Contraste | Celdas (réplicas) | Celdas A>B / A<B / n.s. | Mediana % (mín, máx) | Réplicas A gana |
|---|---|---|---|---|
| Estado V: SD-LDR-V-AO − E-LDR-V | 17 (136) | 6 / 0 / 8, y 3 celdas con n<2 | +1,0 % (−0,2, +8,0) | 67 (51 empates) |
| Estado S: SD-LDR-S − E-LDR-S | 20 (200) | 4 / 1 / 15 | +2,1 % (−1,8, +7,7) | 107 (22 empates) |
| Representación E: E-LDR-S − E-LDR-V | 17 (136) | 0 / 12 / 2 | −9,2 % (−47,9, −0,3) | 15 |
| Representación SD: SD-LDR-S − SD-LDR-V-AO | 17 (136) | 0 / 13 / 1 | −10,6 % (−29,2, +0,9) | 11 |

Lo que muestran estos contrastes:

- **[H] Estado:** el efecto crece con el tamaño del sistema.
  - SD-S − E-S, mediana por sistema: S1 −0,5 %, S2 +0,5 %, S3 +2,2 %, S4 +2,5 %, S5 +5,5 %.
  - SD-V − E-V: S1 +0,3 %, S4 +3,0 %.
  - En S5 casi no hay SD-V; en las 5 réplicas disponibles coincide con E-V.
- **[I]** El estado aporta una ganancia OOS pequeña y positiva en los sistemas grandes. A diferencia del IS, aquí no es mecánica, porque la OOS ejecuta la regla.
- **[H] Representación:** la vectorial supera a la escalar en casi todas las celdas, por 3–24 % según el sistema.

### 4.4 Comparación con las referencias (exploratoria)

| A − B | Celdas A>B / A<B / n.s. | Mediana % |
|---|---|---|
| E-LDR-V − MS-RH | 0 / 14 / 0 | −7,0 % |
| SD-LDR-V-AO − MS-RH | 0 / 13 / 1 | −6,4 % |
| E-LDR-S − MS-RH | 0 / 20 / 0 | −17,7 % |
| SD-LDR-S − MS-RH | 0 / 20 / 0 | −15,6 % |
| LDR − TS-COMMIT (las cuatro) | 0–1 / 12–19 | −23 a −33 % |
| E-LDR-V − MAX-PRICE | 5 / 2 / 7 | −0,7 % |
| SD-LDR-V-AO − MAX-PRICE | 7 / 2 / 5 | +1,7 % |
| E-LDR-S − MAX-PRICE | 0 / 17 / 3 | −11,0 % |
| SD-LDR-S − MAX-PRICE | 0 / 17 / 3 | −9,3 % |
| IH − MAX-PRICE | 0 / 10 / 3 | −13,1 % |
| MS-RH − TS-COMMIT | 1 / 18 / 1 | −14,5 % |
| REL-EVAL-RH − MS-RH | 0 / 19 / 1 | −1,3 % |

## 5. Costo computacional

| Política | Entrenamiento offline, mediana (máx.) | Tiempo online por trayectoria, mediana (máx.) |
|---|---|---|
| MS-RH | 0 | 4,75 s (11,5) |
| REL-EVAL-RH | 0 | 6,52 s (13,8) |
| TS-COMMIT | 57 s (901) | 1,05 s (2,3) |
| E-LDR-V | 71 s (823) | 1,01 s (2,7) |
| SD-LDR-V-AO | 810 s (895) | 1,15 s (4,5) |
| E-LDR-S | 38 s (275) | 0,91 s (1,7) |
| SD-LDR-S | 159 s (814) | 2,23 s (5,8) |
| IH | 67 s (776) | 2,00 s (3,5) |
| MAX-PRICE | 0 | 0,93 s (1,8) |

- **[H] La parte offline concentra el costo de las LDR.**
  - SD-LDR-V-AO casi agota el presupuesto: su tiempo incluye el de E-LDR-V.
  - Online, las LDR añaden entre 0,1 y 1,3 s por trayectoria sobre MAX-PRICE, que solo paga el controlador operativo.
- **[H] Cortes y desvíos online de las reglas:**
  - SD-LDR-S recurre a su respaldo (`fallbacks`) en el 16,5 % de las decisiones, SD-LDR-V-AO en el 10,6 % e IH en el 6,7 %. En cada caso el respaldo coincide con decisiones inconsistentes con el selector.
  - Las observaciones online caen fuera del dominio de entrenamiento en el 70 % de los casos para E-LDR-V y SD-LDR-V-AO (todas con pesos negativos), en el 39–45 % para las escalares y en el 45 % para IH.
- **[H] Ruido de medición:** los tiempos se midieron con 12 procesos simultáneos en un i7-1260P de núcleos heterogéneos (P y E). En las instancias B3, la evaluación OOS tardó 5,2 h en campaña frente a 2,0 h en el piloto.

## 6. Paneles B2 (árbol offline) y B3 (límite online), celda S4-B256-K10

- **[H] B3: subir el límite online de 16 a 64 o 128 mejora a casi todas las políticas, MAX-PRICE incluida.**

| Política | Cambio con límite 64 | Cambio con límite 128 |
|---|---:|---:|
| MAX-PRICE (U00) | +236 | +414 |
| E-LDR-V | ≈ +275 | ≈ +476 |
| MS-RH | +233 | +199 |
| TS-COMMIT | +14 | +25 |
| REL-EVAL-RH (U00) | — | −123 |

- **[H] Con límite 128, TS-COMMIT sigue primera:** 4655 frente a 4154 de MS-RH en U00.
- **[H] B2: con más hojas offline (512 o 1024 frente a 256), mejoran E-LDR-S (+176 a +247), SD-LDR-S (+188 a +203) y TS-COMMIT (+53 a +85).** MAX-PRICE, MS-RH y REL-EVAL-RH no cambian, como corresponde, porque no usan el árbol offline. Ahí no hay E-LDR-V ni SD-LDR-V-AO.

## 7. Hallazgos principales e hipótesis

1. **[H] TS-COMMIT domina fuera de la muestra:** es la mejor política en 185 de 199 instancias y supera a MS-RH en 18 de 20 celdas (mediana +14,5 %). Sin embargo:
   - fija precios y compras para todo el horizonte y solo ajusta el ensamblaje online;
   - en IS tiene un gap del 7,5 %, peor que las LDR vectoriales.

   **[I]** El orden de los métodos en IS se invierte fuera de la muestra.

   **[P1] El cuello de botella es el controlador operativo online**, no la regla de precios. Todas las políticas, salvo TS-COMMIT, deciden sus compras con un horizonte rodante sobre un árbol de 16 hojas y con resoluciones de 2 s. TS-COMMIT trae sus compras planificadas sobre el árbol IS de 256 hojas con 900 s. Lo apoyan cuatro observaciones:
   - MAX-PRICE, con precio fijo, mejora +414 al pasar el límite online de 16 a 128;
   - TS-COMMIT casi no cambia con el límite online;
   - la tasa de demanda atendida (fill rate) mediana de TS-COMMIT es 0,60, frente a 0,36 de MS-RH;
   - el beneficio de las LDR cae mucho entre el IS, donde las operaciones se reoptimizan sobre el árbol completo, y la OOS.

   Si P1 se confirma, la OOS actual mide sobre todo "regla de precios + un controlador operativo débil", y la comparación entre reglas de precio queda confundida con ese controlador.

   **Antes de interpretar**, conviene auditar la causalidad de la ruta OOS de TS-COMMIT y de las compras del horizonte rodante. La ventaja es grande y estable, y conviene descartar un artefacto.
2. **[H] Las LDR escalares e IH rinden por debajo de MAX-PRICE fuera de la muestra** (−9 a −13 %), aunque en IS empatan con ella. Las vectoriales quedan a la par de MAX-PRICE.

   **[P2]** Es un problema de extrapolación: entre el 39 % y el 70 % de las observaciones OOS caen fuera del dominio de entrenamiento. Las alternativas son regularizar, acotar el dominio o usar historias más cortas.
3. **[H] El efecto del estado es positivo, pequeño y crece con el tamaño del sistema**, pero la mayoría de las celdas no es significativa con n = 10.
4. **[H] La regla vectorial supera a la escalar en casi todas las celdas**, por 9–11 % en mediana.
5. **[H] Cobertura:** E-LDR-V no tiene incumbente en 900 s en el 32 % de las instancias, concentradas en las más grandes. Eso deja sin la familia V a los paneles A1 (512 y 1024 hojas), parte de A2 (K20) y casi todo S5.

   **[I]** Las conclusiones sobre V no se extienden a los sistemas grandes.
6. **[H] Los calendarios SD no coinciden con su selector** en el 67 % de los registros IS, y las reglas SD recurren a su respaldo online en el 7–17 % de las decisiones.

## 8. Próximos pasos sugeridos (pendientes de tu decisión)

1. **Auditar TS-COMMIT y las compras del horizonte rodante (P1).** Revisar la información disponible en cada decisión y comparar en IS las compras de TS-COMMIT con las de MS-RH.
2. **Experimento diagnóstico de P1:** evaluar las mismas reglas de precio con un controlador operativo más fuerte (más hojas o más tiempo online). El panel B3 ya es un primer indicio.
3. **Análisis por pasos del encargo original (pasos 2–6 e `INFORME.md`),** ahora sobre datos completos.
