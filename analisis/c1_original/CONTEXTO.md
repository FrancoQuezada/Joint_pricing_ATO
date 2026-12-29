# CONTEXTO — campaña H4 de ATO-Pricing (histórico)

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

Comprensión del proyecto previa a interpretar resultados. Fecha: 2026-12-23. Commit inspeccionado: `ce51d79` (árbol limpio).
Las referencias `archivo:línea` son relativas a la raíz del repositorio. **[S]** marca una suposición o inferencia no verificada.

Los campos de contexto del encargo (problema, hipótesis, rutas) llegaron vacíos. Por eso se infirieron de la documentación:

| Campo | Valor usado |
|---|---|
| Documentación | `docs/`, `START_HERE.md`, `AGENTS.md` |
| Paper | `references/Manuscrito_VicenteArce.pdf` **[S: es el único paper del repositorio; puede no ser el paper cuyas afirmaciones quieres defender]** |
| Código | `src/ato_pricing/` (núcleo), `examples/` (pipelines H3.x que usa la campaña) |
| Scripts de campaña | `campaign/` |
| Configuración | `configs/h4_campaign.json`, más `configs/h3_5.json` como base |
| Resultados y logs | `campaign/h4-c1-ce51d79/` (ignorado por Git) |

Antes de esta etapa se ejecutó el paso 1 de validación del encargo siguiente. Sus scripts y su informe (`analisis/0[0-3]_*.py`, `analisis/c1_original/PASO1_validacion.md`) se conservan. Este documento usa solo los conteos, no interpretaciones de desempeño.

---

## 1. Problema, modelo y métodos

### Pregunta de investigación

- **Pregunta central** (`docs/research_plan.md:7`): «¿Cuánto mejora la coordinación de precios, reposición y ensamblaje cuando demanda y lead times son inciertos, y qué parte de ese valor puede conservarse con reglas de decisión compactas y ejecutables?».
- **Contribución** (`docs/research_plan.md:9`, `docs/decisions.md:15`): consolidar y validar el trabajo de Vicente Arce, es decir, la formulación multietapa, las LDR vectoriales y la evidencia operacional. Las LDR escalares son extensiones.
- **Contrastes predefinidos** (`docs/evaluation_framework.md:166`):
  - estado: SD-LDR-V − E-LDR-V y SD-LDR-S − E-LDR-S;
  - representación: E-LDR-S − E-LDR-V y SD-LDR-S − SD-LDR-V;
  - interacción entre ambos.
- **Roles:** MS-RH y TS-COMMIT son referencias. El resto de contrastes es exploratorio.
- **Hipótesis a defender:** **[S]** no se indicó. El plan prohíbe anticipar dominancias (`docs/research_plan.md:131`).

### Modelo

MILP multietapa en un árbol de escenarios (`docs/mathematical_model.md:160-229`, ecuaciones M1–M6):

- **Objetivo:** ingresos menos compras menos holding, ponderado por las probabilidades de los nodos.
- **Precio:** uno por producto y nodo predecisión, elegido de un catálogo discreto mediante binarias w (M2).
- **Ventas por precio:** acotadas por la demanda d·w (M3).
- **Balance de componentes:** M5, con recepciones de pedidos anteriores según el lead time anunciado (R1–R2).
- **Demanda v0:** D = max(0, ε(a − b·p) + δ) (`docs/mathematical_model.md:93-96`, implementada en `src/ato_pricing/data.py:117-120`).
- **Cronología decisión–hazard–decisión** (`docs/decisions.md:28`): precio y pedido usan información hasta t−1; el ensamblaje usa la demanda de t.
- **Otros supuestos v0:** ventas perdidas sin penalización, valor terminal cero y cantidades continuas (`docs/decisions.md:28-41`).

Las LDR parametrizan solo los precios (`docs/decision_rules.md:7-16`):

| | Vectorial (V): pesos por precio, ejecución por argmax | Escalar (S): precio afín, proyección al precio más cercano |
|---|---|---|
| E: historia exógena | E-LDR-V (LP) | E-LDR-S (QP no convexo o alternancia de LP) |
| SD: E + inventario disponible propio | SD-LDR-V-AO (LP alternados) | SD-LDR-S (alternancias LP/QP/CVX) |

Hay cuatro niveles de evaluación que no deben mezclarse (`docs/decision_rules.md:134`):

1. objetivo de entrenamiento (relajado o continuo);
2. verificación;
3. beneficio discreto reoptimizado en el árbol (IS);
4. beneficio causal OOS.

### Métodos de la campaña

`campaign/common.py:13-18` define 12 métodos IS en este orden de ejecución secuencial. Nueve son principales y tres son referencias (`REFERENCES`). OOS evalúa nueve políticas, con MS-TREE→MS-RH y REL-EVAL→REL-EVAL-RH.

| Método IS | Qué es | Política OOS |
|---|---|---|
| V-FREE (ref.) | LP de MS-TREE con selectores continuos; cota superior | — |
| MS-TREE | MILP de referencia en el árbol | MS-RH (reoptimización online) |
| TS-COMMIT | Precios y pedidos comprometidos al inicio | TS-COMMIT |
| REL-EVAL | Argmax de V-FREE y LP con precios fijos | REL-EVAL-RH |
| E-LDR-V | LDR vectorial exógena | E-LDR-V |
| SD-LDR-V-AO | LDR vectorial con estado, LP alternados iniciados en E-LDR-V | SD-LDR-V-AO |
| E-LDR-S | LDR escalar exógena: AO desde min/mid/max más QP/LB/UB si la demanda no se recorta | E-LDR-S |
| SD-LDR-S | LDR escalar con estado: AO-LP/AO-QP/AO-CVX con 3 inicializaciones | SD-LDR-S |
| IH-V-MANUSCRIPT-v0 | Adaptación del algoritmo 2 del manuscrito | IH-V-MANUSCRIPT-v0 |
| MAX-PRICE | Precio máximo fijo con LP causal | MAX-PRICE |
| S-FREE-QP, S-FREE-UB (ref.) | Referencia escalar libre (QP global y cota convexa superior) | — |

Las dependencias (`campaign/common.py:16-17`) cargan el tiempo del padre al hijo: REL-EVAL←V-FREE, SD-LDR-V-AO←E-LDR-V, SD-LDR-S←E-LDR-S e IH←E-LDR-V.

## 2. Mapa del código

| Método o pieza | Implementación | Despacho en la campaña |
|---|---|---|
| MS-TREE | `build_model` `src/ato_pricing/baseline.py:67`; `solve` `:254` | `_reference_stage` `examples/h35_training.py:144-155` vía `campaign/run_instance.py:181-185` |
| MS-RH (OOS) | `MSRollingHorizon` `src/ato_pricing/ms_rh.py:181`; base `RollingHorizonController` `:79` | `campaign/common.py:18` |
| TS-COMMIT | `train_ts_commit` `src/ato_pricing/two_stage.py:44`; política `TSCommitPolicy` `:84` | `examples/h35_training.py:145-147` |
| V-FREE | `free_relaxation` `src/ato_pricing/vector_ldr.py:143` | `examples/h35_training.py:65-68` |
| REL-EVAL | `round_prices` `src/ato_pricing/rel_eval.py:65`; `_solve_lp` `:80` | `campaign/run_instance.py:227-248` |
| REL-EVAL-RH (OOS) | `RelEvalRollingHorizon` `src/ato_pricing/rel_eval.py:163` | `examples/h35_evaluation.py:196-197` |
| E-LDR-V | `train_e` `src/ato_pricing/vector_ldr.py:148`; núcleo LP `_fit` `:90` | `examples/h35_training.py:61-64` |
| SD-LDR-V-AO | `train_sd` `src/ato_pricing/vector_ldr.py:175` | `examples/h35_training.py:69-78`; `exogenous_unavailable` si E no verifica, en `:69-71` |
| E-LDR-S | `train_ao` `src/ato_pricing/scalar_ldr.py:244`; `train_qp` `:221` | `examples/h35_training.py:100-120`; AO primero y tope de 1/4 del presupuesto por llamada en `campaign/run_instance.py:186-189` |
| SD-LDR-S | `train_sd_scalar` `src/ato_pricing/sd_scalar_ldr.py:185` | `examples/h35_training.py:121-141` |
| IH-V-MANUSCRIPT-v0 | `train_ih` `src/ato_pricing/vector_ih.py:94` | `campaign/run_instance.py:191-196`; proyección en `:324-337` |
| MAX-PRICE | `constant_rule(..., "max")` `src/ato_pricing/scalar_ldr.py:80` | `campaign/run_instance.py:249-252` |
| S-FREE-QP/UB | `train_free_scalar` `src/ato_pricing/scalar_ldr.py:233`; aplicabilidad en `check_price_interval` `:68` | `examples/h35_training.py:94-99` |
| Reglas | `VectorRule.select` `src/ato_pricing/vector_rule.py:160-170`; `ScalarRule.evaluate/select` `src/ato_pricing/scalar_rule.py:76-110` | — |
| Proyección discreta IS | `project` `campaign/run_instance.py:53-60`, bucle en `:310-323` | — |
| Verificación física | `verify` `src/ato_pricing/verify.py:53`; `verify_scalar` `src/ato_pricing/scalar_verify.py:30`; `verify_vector` `src/ato_pricing/vector_verify.py:27` | — |
| Simulación OOS | `simulate` `src/ato_pricing/simulation.py:125`; `evaluate_panel` `examples/causal_ldr.py:158`; controlador LDR `src/ato_pricing/ldr_rh.py:158` | `run_test` `examples/h35_evaluation.py:182-207` |
| Selección por validación | `select_validation` `src/ato_pricing/policy_selection.py:6`; `validation_stage` `examples/h35_evaluation.py:89` | `campaign/run_instance.py:398-424` |
| Presupuesto de tiempo | `Budget` `campaign/budget.py:17-81` | `campaign/run_instance.py:140-143` |
| Firmas de código | `training_version` `examples/h35_training.py:27-32`; `evaluation_version` `examples/h35_evaluation.py:19-24`; identidad `campaign/run_instance.py:452-454` | — |

## 3. Diseño de la campaña

**Celdas.** Las genera `design()` en `campaign/generate_instances.py:21-38`. Son 20 celdas con 10 réplicas cada una, 200 instancias en total.

| Panel | Qué varía | Celdas |
|---|---|---|
| A1 | Hojas del árbol B ∈ {128, 256, 512, 1024} | S4-K10-U00 |
| A2 | Catálogo K ∈ {2, 5, 10, 20} | S4-B256-U00 |
| A3 | Sistema S1–S5 | B256-K10-U00 |
| B1 | Ambiente U00/U10/U01/U11 | S1, S4 y S5, con B256-K10 |
| B2 | Reutiliza A1 con límite online 16 | — |
| B3 | Límites online 64 y 128 | Solo S4-B256-K10-U00 y U11 (`:36-37`) |

La referencia es S4-B256-K10-U00. Las celdas compartidas por varios paneles se ejecutan una sola vez.

**Sistemas** (`campaign/generate_instances.py:16, 49-70`; `docs/h4_experimental_campaign.md:7-15`):
- S1 es W4 (3×2, T=4, con pipeline inicial), leído de `configs/vector_ldr_w.json`.
- S2–S4 son 5×4 con T = 4, 6 y 8, y usan la BOM, los costos y la demanda 50 − 0.8p del commit legado `caf8ea9`.
- S5 es 10×8 con T=8, formado por dos bloques de S4.
- El inventario inicial es 10 × suma de fila de la BOM.

**Incertidumbre** (`campaign/generate_instances.py:62-70`):
- ε uniforme de ancho ±0.1 o ±0.2.
- δ normal con media 0 y desviación (0.5 o 1) × (a − b·p_medio)/3.
- Lead time con P(1)=0.75, P(2)=0.25 o con P(1)=0.875, P(3)=0.125.

**Árboles.** La ramificación por horizonte y número de hojas está en `configs/h4_campaign.json:13-17`. En las 200 instancias las hojas efectivas coinciden con las pedidas (`analisis/c1_original/consolidado/trees.csv`).

**Semillas:**
- La semilla de entrenamiento es `indexed_seed(43660, "replica", r)` (`campaign/generate_instances.py:136`, `configs/h4_campaign.json:4`). **Depende solo de la réplica y no de la celda.**
- Las semillas de validación, test, planificación e inicialización se indexan con la réplica y el alcance (ley de shocks, horizonte) (`examples/h35_common.py:174-185`). El catálogo no entra en el alcance, por lo que las celdas de A2 comparten árbol y paneles en cada réplica; verificado: un hash de árbol por réplica.
- CPLEX usa `random_seed=13` (`src/ato_pricing/baseline.py:201`).

**Límites:**
- 900 s de reloj por método e instancia, que incluyen construcción, verificación y el tiempo de las dependencias.
- Reserva de 90 s para proyección y de 5 s para verificación (`configs/h4_campaign.json:5-7`; `campaign/budget.py:49-55`).
- Cada llamada de QP o envolvente de E-LDR-S tiene un tope de 225 s (`campaign/run_instance.py:189`).
- Online: 2 s por llamada, 6 s por decisión y 4 iteraciones (`configs/h4_campaign.json:12`).
- CPLEX trabaja con `mip_gap=0` y `absolute_mip_gap=0`, con tolerancias de factibilidad e integralidad de 1e-8 (`src/ato_pricing/baseline.py:199-205`).
- El verificador usa una tolerancia de 1e-7 (`src/ato_pricing/verify.py:54`).

**Paneles:** 30 trayectorias de validación y 100 de test por instancia (`configs/h4_campaign.json:8-9`).

**Memoria:** no hay límite configurado (no se usa `rlimit`). Solo se registra el pico de RSS (`campaign/run_instance.py:475-478`).

**Paralelismo:** 12 procesos de instancia, cada uno con un hilo de CPLEX y un hilo en las librerías numéricas (`campaign/run_campaign.py:63, 94`; `campaign/common.py:19-21`).

**Hardware:** no se registra en los artefactos. La máquina actual es un Intel i7-1260P (4 núcleos P + 8 núcleos E, 16 hilos) con 31 GiB de RAM. **[S: que la campaña corrió en esta máquina.]**

**Versiones** (registradas en cada `state/is-all.json`): Python 3.10.12, DOcplex 2.31.254 y CPLEX API 22.1.1.0. NumPy 1.24.4, SciPy 1.10.1 y Matplotlib 3.10.8 constan solo en el informe (`docs/h4_experimental_campaign.md:70`). Las 200 instancias tienen una única identidad de código, y los 19 archivos con hash coinciden con el checkout actual.

**Ejecución:** un único lanzamiento por instancia, entre el 2026-12-22 a las 21:03 y el 2026-12-23 a las 06:38 UTC. La suma de los relojes de pared por instancia es de 110,7 h (`analisis/c1_original/out/00_inventario.json`).

## 4. Diccionario de datos

Las tablas se generan con `campaign/consolidate_results.py` (`--out analisis/c1_original/consolidado`). Las columnas de contexto de todas las tablas salen de `context()` en `:175-179`:

- `id`, `case`, `replica`, `panels`, `system`, `catalog` (K), `uncertainty`, `scenarios` (hojas B);
- `primary_online_cap`: primer límite online de la instancia.

### is.csv: una fila por instancia y método con registro IS

Las columnas salen de `summarize_is` (`:38-125`) y `compare` (`:128-160`). Unidades: beneficios en unidades monetarias del modelo; tiempos en segundos de reloj (`perf_counter`); `*_pct` en porcentaje; `native_relative_gap` en fracción.

| Columna | Significado (línea) |
|---|---|
| `method`, `objective_scope` | Método y alcance del objetivo de entrenamiento: free_vector_tree, free_scalar_tree, continuous_scalar_rule, weighted_vector_rule o fixed_catalog_tree (`:68-72`) |
| `training_objective` | Objetivo de entrenamiento del mejor candidato verificado; en REL-EVAL es el objetivo relajado y en IH el máximo de sus pasos (`:52, 62, 65`). No es comparable entre métodos |
| `best_discrete_profit` | **Máximo** beneficio discreto verificado sobre todas las proyecciones del método en el árbol IS (`:44-45, 67`). En SD incluye la referencia γ=0 (`campaign/run_instance.py:205-216, 302-308`) |
| `best_discrete_candidate` | Etiqueta del candidato que da ese máximo (`:45, 88`) |
| `selected_candidate`, `selected_training_objective`, `selected_discrete_profit` | Candidato elegido por validación y sus valores; solo existen para las 4 familias LDR con manifiesto (`:46-50, 89-90`) |
| `best_sd_consistent`, `selected_sd_consistent`, `*_inconsistent_nodes` | Si el selector SD, reevaluado sobre el stock del plan reoptimizado, reproduce los precios del calendario, y número de nodos que no los reproducen (`:91-94`; `campaign/run_instance.py:63-72`) |
| `stop` | Motivo de parada: estado CPLEX o etiqueta propia, como `exogenous_unavailable`, `inapplicable_clipped_demand` o `budget_exhausted_during_training` (`:95`) |
| `full_seconds` | Tiempo total = dependencias + núcleo escalar compartido + incremental (`campaign/budget.py:43-46`) |
| `incremental_seconds`, `shared_seconds`, `overrun_seconds`, `budget_seconds` | Tiempo propio, tiempo heredado, exceso sobre 900 s y presupuesto (`:95-97`) |
| `shared_scalar_seconds`, `shared_scalar_source`, `dependency_seconds` | Tiempo importado de un ajuste escalar de otra instancia y su origen; tiempo de los padres (`:97-98`) |
| `solver_seconds`, `solver_wall_seconds`, `construction_seconds`, `verification_seconds` | Sumas sobre las llamadas CPLEX propias y de los padres (`:99-104`) |
| `incremental_*_seconds` | Lo mismo, solo con las llamadas propias (`:105-107`) |
| `iterations`, `iterations_started`, `subproblems`, `full_subproblems` | Iteraciones y número de llamadas al solver, propias y totales (`:108`) |
| `variables`, `constraints`, `binary_variables`, `integer_variables` | Tamaño del modelo representativo: mejor candidato o reporte discreto (`:109-112`) |
| `peak_variables`, `peak_constraints` | Máximo sobre las llamadas propias (`:113-114`) |
| `nodes_explored` | Nodos B&B sumados en las llamadas con B&B (`:84-85, 115`) |
| `nodes_pending` | Nodos abiertos de MS-TREE o TS (`:116`) |
| `native_relative_gap` | Gap de CPLEX como **fracción**, solo para MS-TREE y TS-COMMIT (`:117`) |
| `training_bound`, `training_bound_source` | Cota del objetivo de entrenamiento, válida solo en su alcance. Para SD-V, IH y REL-EVAL se sustituye por el LP de V-FREE; para las escalares, por min(S-FREE-QP, S-FREE-UB) (`:76-81, 118, 140-147`) |
| `ms_processed_root_bound` | Siempre vacío por diseño (`:119`; `docs/h4_experimental_campaign.md:48`) |
| `ms_exact` | Óptimo MS certificado y verificado (`:86, 120`) |
| `ms_incumbent`, `ms_best_bound` | Incumbente y mejor cota de MS-TREE; la cota solo cuenta si `upper()` la considera válida (`:121-122`; `examples/h341_experiment.py:33-39`) |
| `explicit_lp_optimum` | Óptimo del LP V-FREE si está certificado (`:123-124, 158-159`) |
| `rel_eval_rounding_loss` | Cota LP menos beneficio de REL-EVAL (`campaign/run_instance.py:243-244`) |
| `is_complete` | Hay registro de los 9 métodos principales en la instancia (`:132`) |
| `bks`, `partial_bks` | Máximo de `best_discrete_profit`. `bks` solo existe si `is_complete` es verdadero (`:130-133`) |
| `ub`, `ub_source` | min(cota MS válida, LP V-FREE) (`:136-138`) |
| `gap_bks_*`, `gap_certified_*`, `gap_exact_*` | (referencia − `best_discrete_profit`) en absoluto y en % de \|referencia\| (`:23-30, 149-155`) |
| `training_gap_*` | (`training_bound` − `training_objective`) (`:152, 156`) |

### oos.csv: una fila por instancia, política y límite online

Las columnas salen de `aggregate` (`examples/causal_ldr.py:140-155`), `_summarize` (`examples/h35_evaluation.py:38-51`) y `consolidate_results.py:274-278`.

| Columna | Significado |
|---|---|
| `online_cap`, `panel_hash`, `manifest_hash` | Límite de hojas online, hash del panel de test común y hash del manifiesto congelado (`:267-268`) |
| `mean_profit`, `mean_revenue`, `mean_purchases`, `mean_holding` | Media por trayectoria (`causal_ldr.py:142, 147`) |
| `mean_online_seconds` | Media de tiempo online por trayectoria (`causal_ldr.py:126, 147`) |
| `fill_rate` | Σ ventas / Σ demanda de todo el panel; no es la media por trayectoria (`causal_ldr.py:149`) |
| `problems`, `solver_errors`, `iterations`, `consistent_decisions`, `consistency_checks`, `cycles`, `fallbacks`, `relaxed_decisions`, `planning_decisions` | Conteos sumados sobre las 100 trayectorias (`causal_ldr.py:143-145`; definiciones en `:105-136`) |
| `consistency_rate`, `cycle_rate`, `fallback_rate` | Cocientes de esos conteos (`causal_ldr.py:150-153`) |
| `domain_observations`, `out_of_domain` | Comprobaciones de dominio del selector y violaciones (`h35_evaluation.py:41-43`) |
| `unit_sum_violations`, `negative_weight_violations` | Solo en reglas V: pesos fuera del simplex en la raíz (`:44-48`) |
| `inconsistent_decisions` | Decisiones con `consistent is False` (`:49-50`) |
| `test_paths` | Número de trayectorias de test |
| `offline_training_seconds` | `full_seconds` IS del método; 0 para MS-RH, REL-EVAL-RH y MAX-PRICE (`:275-276`) |
| `mean_pricing_seconds`, `mean_operational_seconds`, `mean_joint_seconds` | Tiempo online por componente (`:168-172, 277-278`) |

### Otras tablas

- **trajectories.csv:** una fila por trayectoria con las métricas escalares de `metrics()` (`examples/causal_ldr.py:96-137`) más los tiempos por componente (`consolidate_results.py:269-273`). Su `profit` es el beneficio de la trayectoria.
- **paired.csv:** `mean_difference` es la media sobre las trayectorias comunes de (profit_method − profit_reference), dentro de una instancia (`:281-287`). Si `contrast` = `policy`, compara todos los pares de políticas. `offline_tree` y `online_tree` son los contrastes B2/B3 (`:288-302`).
- **intervals.csv:** IC t al 95 % sobre las medias por réplica de cada (contrast, case, cap, method, reference). Si `contrast` = `profit`, es la media del beneficio. `replicas` es n (`:187-194, 303-305`).
- **trees.csv:** metadatos del árbol (`campaign/generate_instances.py:109-118`). `scalar_qp_compatible` indica demanda bruta ≥ 0 en todo el intervalo (`src/ato_pricing/scalar_ldr.py:68`).
- **unavailable.csv:** políticas descartadas en validación y su motivo (`consolidate_results.py:231-233`; `campaign/run_instance.py:405-415`).

## 5. Inventario

Lo generan `analisis/00_inventario.py`, `01_fallos_is.py`, `02_validacion_is.py` y `03_anomalias_is.py`.

### Corridas esperadas frente a encontradas

| Elemento | Esperado | Encontrado |
|---|---:|---:|
| Instancias (directorios con `config.json` sellado) | 200 | 200, sin duplicados y con 1 lanzamiento cada una |
| Fase IS completada | 200 | **25**, todas S1 |
| Registros IS (instancia × método) | 2400 | 1507 |
| Validación completada | 200 | 25 |
| Archivos OOS (instancia × límite) | 240 (180×1 + 20 de B3 × 3) | 25, todos con límite 16 |
| Filas OOS (instancia × límite × política) | 2160 | 225 |
| Filas duplicadas en is/oos/trayectorias | 0 | 0 |

### Fallos

- **175 instancias** terminaron con returncode 1, todas por `ValueError: Available inventory must be nonnegative`:
  - 166 en la proyección de SD-LDR-S; no llegaron a ejecutarse IH, MAX-PRICE, S-FREE-QP ni S-FREE-UB;
  - 9 en la de SD-LDR-V-AO; tampoco llegaron a ejecutarse E-LDR-S ni los siguientes.
- La fase IS aborta el proceso, de modo que la validación y la OOS no se ejecutan (`campaign/run_instance.py:458-468`).
- En 173 de 175 casos el valor negativo está en [−9.95e-9, 0); en 2 casos no se reproduce desde el checkpoint (`analisis/c1_original/PASO1_validacion.md`).

### Cobertura IS por método (de 200)

| Método | Instancias |
|---|---:|
| V-FREE, MS-TREE, TS-COMMIT, REL-EVAL, E-LDR-V | 200 |
| SD-LDR-V-AO, E-LDR-S | 191 |
| SD-LDR-S, IH, MAX-PRICE, S-FREE-QP, S-FREE-UB | 25 |

### Instancias completas por celda

| Celda | Completas |
|---|---:|
| S1-U00 | 10/10 |
| S1-U01 | 6/10 |
| S1-U10 | 7/10 |
| S1-U11 | 2/10 |
| Las 16 celdas de S2–S5 | 0/10 cada una |

### Paradas por tiempo y otros estados

| Método | Estado | Instancias |
|---|---|---|
| MS-TREE | `time limit exceeded` | 139/200: S1 40/40, S2 10/10, S3 0/10, S4 51/100, S5 38/40 |
| E-LDR-V (LP) | `time limit exceeded` | 67/200: S4 32, S5 35. **En esas 67, SD-LDR-V-AO queda `exogenous_unavailable`** |
| S-FREE-QP | `time limit exceeded` | 16/25 |
| SD-LDR-S | `budget_exhausted_during_training` | 16/25 |
| SD-LDR-V-AO | `budget_exhausted_during_training` | 3 |
| TS-COMMIT | `feasible_incumbent` | 22 **[S: límite de tiempo con incumbente]** |
| TS-COMMIT | `invalid_incumbent` | 1 (S4-B256-K10-U01-R01) |

- **Exceso sobre 900 s:** 3 registros superan el presupuesto en más de 5 s (MS-TREE +27.0 s y +7.4 s; TS-COMMIT +5.6 s).
- **Memoria:** no hubo terminaciones por memoria. El pico de RSS máximo fue 1.19 GiB y la mediana 0.43 GiB.
- **Inaplicables por diseño:** S-FREE-QP/UB en 9 de 25. Los árboles compatibles con QP son 20 de 200: S1-U00 y S1-U01 (`analisis/c1_original/consolidado/trees.csv`, en coincidencia con `docs/h4_experimental_campaign.md:32`).

## 6. Discrepancias entre paper, código y resultados

### Código frente a código

1. **Inventario negativo, con criterio distinto en dos componentes.** `ScalarRule.evaluate` y `VectorRule.select` exigen inventario ≥ 0 sin tolerancia (`src/ato_pricing/scalar_rule.py:86-88`, `vector_rule.py:166-169`, `data.py:12-15`). El verificador acepta residuos de hasta 1e-7 y los recorta a 0 (`src/ato_pricing/scalar_verify.py:42-43`). `project()` pasa la disponibilidad sin recortar (`campaign/run_instance.py:53-54`). Es la causa de 175/200 fallos. La simulación OOS llama al mismo `select` **[S: puede fallar igual en S2–S5]**.
2. **El IS de SD no puede ser peor que el de E por construcción.** El candidato γ=0 y la proyección heredada de E entran en el conjunto de SD (`campaign/run_instance.py:205-216, 302-308`), y `best_discrete_profit` toma el máximo (`consolidate_results.py:44-45`). En IS, SD − E ≥ 0 es mecánico y no es evidencia.
3. **Calendarios SD inconsistentes con su selector entran en `best_discrete_profit` y en el BKS.** Es una decisión documentada (`docs/h4_experimental_campaign.md:46`). Afecta a 91 de 174 registros SD (`analisis/c1_original/out/03_anomalias_is.json`). En esos casos el valor IS de SD no es el de ejecutar la regla SD.

### Documentación frente a código o resultados

4. **El informe H4 no recoge la ejecución.** Describe las 200 instancias como «pendientes de resolución» (`docs/h4_experimental_campaign.md:3, 64`). La ejecución de producción, con 175 fallos, no está documentada ni versionada (`.gitignore:3`).
5. **Semilla común entre celdas.** «Cada réplica tiene una semilla de entrenamiento independiente de las demás réplicas» (`docs/h4_experimental_campaign.md:34`) es cierto entre réplicas, pero la misma semilla se reutiliza en las 20 celdas para una réplica dada (`campaign/generate_instances.py:136`). Las celdas no son muestras independientes: comparten números aleatorios (A2 comparte incluso el árbol).
6. **Políticas descartadas en silencio.** Una política sin solución verificada se descarta y la OOS continúa con las demás (`campaign/run_instance.py:405-415`). Con 67 instancias sin SD-LDR-V-AO, el conjunto de políticas OOS cambiará entre instancias. Esto choca con «mostrar ese estado» (`docs/evaluation_framework.md:63`) si el análisis no lo trata de forma explícita.
7. **Políticas de la matriz que faltan.** La matriz de políticas incluye MIN-PRICE y LIT-ADAPT (`docs/research_plan.md:96-97`), y MIN-PRICE estaba en H3.5 (`configs/h3_5.json:13-14`). La campaña H4 no incluye ninguna de las dos (`campaign/common.py:13-14`).
8. **El tamaño del estudio cambió.** El tamaño diagnóstico propuesto era R=5 y N=50–100 (`docs/evaluation_framework.md:170`). La campaña usa R=10 y N=100, sin registro en `docs/decisions.md` (O07 sigue abierta en `:55`).

### Paper (manuscrito de Vicente Arce) frente a la campaña

9. **Instancia base distinta.** La tabla 2 del manuscrito (`references/Manuscrito_VicenteArce.pdf`, p. 19) es 5×4, T=8, 128 escenarios binarios, demanda 100 − 1.6p, precios 15–60 de 5 en 5, c=[25,5,20,15,5], ε U[0.7,1.3], δ N(0,2), L U{1,2} y BOM aleatoria. La campaña usa la BOM y los costos del código legado, 50 − 0.8p, precios 5–50, otros ambientes y δ escalada. La divergencia está declarada (`docs/h4_experimental_campaign.md:17`): **la campaña no reproduce los experimentos del paper**.
10. **Ejes experimentales distintos.** El paper varía componentes (4–10), productos (3–8), topologías de árbol y longitud de φ, e incluye búsqueda local. La campaña varía hojas, catálogo, sistema y ambiente, usa siempre la historia completa y no tiene búsqueda local.
11. **Protocolo distinto.** El paper usa 11 instancias, Gurobi 12.0.2, un i5-1235U con 8 GB y evaluación en el árbol. La campaña usa 10 réplicas, CPLEX 22.1.1 con un hilo y 12 procesos concurrentes, y añade validación y OOS causal.
12. **Correspondencia de nombres.** REL-EVAL↔REL-EVAL, AF-EVAL↔E-LDR-V e IH↔IH-V-MANUSCRIPT-v0 (`docs/h3_3_audit_report.md:11-23`). **[S: AF-EVAL ≈ E-LDR-V.]** IH-V-MANUSCRIPT-v0 es una adaptación a la cronología v0, no una reproducción. SD-LDR-*, E-LDR-S y TS-COMMIT no existen en el paper.
13. **Definición de gap distinta.** El «optimality gap» del paper es respecto del MS. En la campaña hay tres gaps (BKS, certificado con min(cota MS, LP) y exacto) con denominadores distintos (`consolidate_results.py:136-155`).

Las comparaciones de desempeño entre lo que afirma el paper y los resultados quedan pospuestas a la etapa de interpretación.

## 7. Preguntas, ordenadas por impacto en las conclusiones

1. **Corrección y relanzamiento** (afecta a 175 de 200 instancias). ¿Aceptas recortar a 0 los residuos dentro de la tolerancia de 1e-7 en `ScalarRule` y `VectorRule` y relanzar la campaña completa en un directorio nuevo? Cualquier cambio de código invalida las firmas de los 1507 registros. La alternativa es analizar solo S1, o solo los 5 métodos con 200 instancias, como evidencia provisional.
2. **Qué paper y qué hipótesis.** ¿Las «afirmaciones del paper» que hay que juzgar son las del manuscrito de Vicente, o las de un manuscrito tuyo que no está en el repositorio? ¿Qué contribución quieres defender: el valor del estado (SD − E), V frente a S, LDR frente a MS-RH o REL-EVAL, u otra?
3. **Métrica principal.** ¿Es el beneficio OOS pareado por réplica (`docs/evaluation_framework.md:131-168`) o el gap IS? En IS, ¿se usa el máximo sobre candidatos (`best_discrete_profit`, que es optimista y da SD ≥ E por construcción) o el candidato elegido por validación (`selected_discrete_profit`)?
4. **Políticas no disponibles.** Cuando una política falta en una instancia (SD-LDR-V-AO en 67 de 200 porque E-LDR-V agota el tiempo, sobre todo en S5), ¿se excluye la instancia de las comparaciones con esa política, se cuenta como fallo del método o se sustituye por la referencia γ=0 (= E)? Lo mismo para los calendarios SD inconsistentes con su selector.
5. **Unidad estadística.** ¿Las celdas se analizan por separado (n=10 réplicas) o se agregan? Comparten semillas por réplica, así que agregarlas no da réplicas independientes. ¿Es aceptable un IC t con n=10?
6. **Tiempos.** ¿La campaña corrió en este i7-1260P, con núcleos P y E heterogéneos y 12 procesos simultáneos? Si es así, los tiempos tienen ruido por la asignación de núcleos y no sirven para comparaciones finas de velocidad. ¿Los tiempos son una afirmación del paper o solo descriptivos (`docs/evaluation_framework.md:214`)?
7. **Presupuestos equiparables.** SD carga el tiempo de E, REL-EVAL el de V-FREE y MS-TREE tiene 900 s propios. ¿Está bien comparar `full_seconds` así, o prefieres el costo incremental?
8. **Alcance.** ¿Se excluyen intencionalmente MIN-PRICE y LIT-ADAPT de H4?
9. **Paneles B2 y B3** (límites online 64 y 128, 20 instancias). ¿Son centrales o secundarios?
