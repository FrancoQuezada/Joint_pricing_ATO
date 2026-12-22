# H3.5 · Pipeline experimental con validación independiente

Base auditada `ef758693286c045135770b12e1b9c8d799a0408b`. Se completaron cuatro ajustes en B16-K2 y B81-K5 con CPLEX 22.1.1.0, DOcplex 2.31.254 y Python 3.10.12. La validación produjo 1 040 puntuaciones candidato-trayectoria. Se verificaron 800 simulaciones distintas de validación tras compartir evaluaciones de reglas idénticas. Las 720 ejecuciones primarias de test también pasaron la verificación física y contable independiente. [Configuración del piloto](../configs/h3_5.json) · [Resultados consolidados](../results/h3_5/tables_figures/consolidated.json)

## Etapas y contrato de reproducción

El ejecutable carga la instancia, construye el proceso y muestrea un árbol de entrenamiento para cada semilla. Las nueve políticas usan la misma física, costo, catálogo y cronología en su celda. La configuración admite una instancia base W o datos completos en línea, BOM, costos, demanda, inventarios, pipeline, catálogos y los procesos IID y finito existentes. Los catálogos se pueden generar a partir de sus extremos. Las distribuciones estructurales opcionales generan costos de compra, mantenimiento e inventarios iniciales por componente con una semilla separada. El piloto conserva los datos W4 de H3.4.1.

Se entrenan E-LDR-V, SD-LDR-V-AO, E-LDR-S y SD-LDR-S, además de las referencias de entrenamiento. E-S archiva QP global, los tres inicios de alternancia LP, LB y UB. SD-S archiva recuperaciones, ejecuciones AO-LP, AO-QP y AO-CVX y su referencia gamma cero. SD-V incorpora explícitamente gamma cero y los bloques aceptados. Se archivan también los candidatos sin incumbente utilizable, los bloques rechazados, los límites y la condición de aplicabilidad de un QP. Las firmas incluyen el código de los modelos, sus opciones, el proceso, el árbol y el presupuesto.

El cargador vuelve a reconstruir las decisiones serializadas y a comprobar disponibilidad, pesos, balances, demanda y beneficio antes de declarar elegible un candidato. Las cuatro familias usan sus reglas, características y métodos anteriores. La selección de la referencia escalar inicial para entrenar SD conserva el criterio de beneficio en entrenamiento. Eso es independiente de la selección posterior de la política ejecutable.

### Separación de muestras y congelación

Cada celda usa las semillas de entrenamiento 202 y 203. Las raíces para estructura, validación, test, planificación e inicializaciones son distintas. Los flujos de validación y test se derivan de su raíz, la fase y la réplica. La planificación usa otra raíz, el split, la réplica, el índice de trayectoria, el periodo y la fase previa o posterior al evento. Se comparte el futuro exógeno dentro de cada panel, mientras cada política actualiza su propio estado. Dado que las dos celdas conservan el proceso W4, también comparten los shocks al comparar el mismo índice de réplica. Las dos réplicas son independientes dentro de cada celda.

La selección de cada familia consume exclusivamente el panel de 10 trayectorias de validación. Usa el mayor beneficio medio, con tolerancia absoluta `1e-7`. Dentro del empate se prefiere la referencia gamma cero y luego el menor identificador lexicográfico. Si dos candidatos tienen exactamente el mismo artefacto de regla, catálogo y evaluación, se reutiliza el cómputo y se registran ambos candidatos y sus puntuaciones. Se preservan las trayectorias con ciclos o respaldos factibles.

Antes de generar las 20 trayectorias de test se escribe y vuelve a leer `manifest.json`. Identifica la instancia, árbol, referencias de entrenamiento, candidatos, selección, coeficientes, escalas, catálogo, opciones de solver, controladores, presupuesto, semillas y hashes. El resumen de validación identifica la traza de cada candidato por el hash de su etapa. El test deserializa las políticas congeladas y verifica cada trayectoria. RH-ITER sigue usando su aproximación factible si una continuación resulta inconsistente.

### Presupuesto y archivos

El piloto utilizó un hilo, semilla CPLEX 13, tolerancia de factibilidad `1e-8`, límite de 15 s por resolución global y 2 s por bloque iterativo. Se conservaron los máximos de 5 vueltas vectoriales, 12 vueltas del AO escalar exógeno y 3 vueltas de cada AO escalar SD. La planificación online usa `[2,2,2,2]`, 2 s por resolución, cuatro iteraciones RH-ITER y 6 s por decisión. En ambos árboles B81, MS-TREE conservó incumbentes verificados al alcanzar el límite. Los cuatro QP libres y los cuatro QP exógenos acabaron por tiempo. Los certificados y gaps distinguen objetivos globales, cotas externas, envolventes y óptimos condicionados.

La firma del entrenamiento escalar usa los extremos del catálogo y conserva la identidad del problema continuo. Se comprobó la importación de E-LDR-S y las dos referencias escalares desde B16-K2 a B16-K5 sin nuevas llamadas continuas. Las proyecciones y la evaluación sí dependen del catálogo. La tabla de costos separa el costo incremental del bloque, el costo completo con su referencia y los costos únicos compartidos. Se distingue el tiempo medido de solver, construcción, verificación de candidatos al reconstruir el ajuste y verificación más gestión en los otros tramos. [Costos de entrenamiento](../results/h3_5/tables_figures/training_costs.csv) · [Tiempos de las etapas](../results/h3_5/tables_figures/stage_timing.csv) · [Llamadas al solver](../results/h3_5/tables_figures/solver_calls.csv)

Se reanuda por familia de entrenamiento, referencia, candidato de validación o política de test completados. Una etapa interrumpida se repite desde su entrada archivada. Los archivos se escriben de forma atómica y los objetos existentes se comprueban por firma y hash. El artefacto de test conserva los ledgers, precios realizados, demanda inducida, costos y verificación. El ejecutable de reporte reconstruye tablas y figuras leyendo esos objetos y los manifiestos. La interfaz opcional de fábricas usa el protocolo causal pre/post de las políticas existentes.

## Resultados del piloto

| Celda / semilla | SD-LDR-V-AO seleccionado | E-LDR-S seleccionado | SD-LDR-S seleccionado | Candidatos / reglas distintas |
| --- | --- | --- | --- | ---: |
| B16-K2 / 202 | Bloque B-1 | AO / máximo | Recuperación negativa | 22 / 14 |
| B16-K2 / 203 | Gamma cero | AO / máximo | AO-CVX / inicio negativo | 22 / 15 |
| B81-K5 / 202 | Bloque B-3 | QP | AO-LP / inicio perturbado | 30 / 25 |
| B81-K5 / 203 | Bloque A-3 | AO / máximo | Recuperación perturbada | 30 / 26 |

Cada ajuste tuvo un único candidato E-LDR-V. Los cambios de elección por validación son observables en los registros. Por ejemplo, en B16-K2/202 se seleccionó el candidato E-S con objetivo de entrenamiento 55,135540 y beneficio medio de validación 50,620440. El mejor incumbente de entrenamiento de la familia fue 58,670358. Los dos valores de entrenamiento son comparables dentro del dominio continuo. El beneficio causal de validación responde a otra pregunta. Los CSV conservan el seleccionado y el mejor incumbente, el alcance de sus cotas, la brecha, el beneficio de proyectar un calendario fijo y la pérdida frente a la referencia libre. Solo se transfiere una cota específica de E a SD cuando el certificado de rango y dominio lo permite. [Validación](../results/h3_5/tables_figures/validation.csv) · [Entrenamiento y cotas](../results/h3_5/tables_figures/training.csv)

| Política | Beneficio medio B16-K2 | Beneficio medio B81-K5 |
| --- | ---: | ---: |
| E-LDR-V | 45,281 | 48,249 |
| SD-LDR-V-AO | 45,956 | 47,716 |
| E-LDR-S | 46,487 | 47,169 |
| SD-LDR-S | 44,086 | 46,053 |
| MS-RH | 49,258 | 51,069 |
| TS-COMMIT | 48,065 | 53,350 |
| MAX-PRICE | 47,955 | 47,955 |
| MIN-PRICE | 34,994 | 34,994 |
| IH-V-MANUSCRIPT-v0 | 47,955 | 47,324 |

Cada tabla de contraste usa los mismos shocks por trayectoria. Para inferencia sobre el procedimiento, la unidad es la media de cada ajuste, con `R=2` por celda. El error estándar y el intervalo t de 95 % se calculan entre esas medias. La desviación dentro de cada bloque y los cuantiles descriptivos de los 40 beneficios ejecutados por política aparecen por separado. La dispersión de las medias de ajuste incluye el ruido de sus respectivos paneles. Con dos ajustes, el intervalo carece de precisión para conclusiones económicas generales. [Estadísticos](../results/h3_5/tables_figures/statistics.csv) · [Contrastes por bloque](../results/h3_5/tables_figures/paired.csv) · [Diferencias por trayectoria](../results/h3_5/tables_figures/pair_paths.csv)

En test, SD-V registró 46 ciclos y 64 respaldos, SD-S 14 ciclos y 30 respaldos, e IH 10 ciclos y 10 respaldos. Se conservaron todas esas trayectorias. La contabilidad verificada conserva ingresos, compras, mantenimiento y las llegadas en su fecha. Los CSV por trayectoria y periodo registran además demanda, ventas, ventas perdidas, inventarios, pipeline y precios. Los detalles de cada resolución antes y después del evento están en los artefactos de test. [Bloques de test](../results/h3_5/tables_figures/test_blocks.csv) · [Trayectorias](../results/h3_5/tables_figures/trajectories.csv) · [Ledger por periodo](../results/h3_5/tables_figures/periods.csv)

## Pruebas y ejecución

Pasaron las 71 pruebas anteriores y 10 nuevas. Los 13 casos analíticos H2 conservaron sus objetivos y balances. Una repetición de test de B16-K2/202 desde su manifiesto congelado reprodujo las 180 trayectorias, incluidas decisiones y balances, sin entrenar ni volver a seleccionar candidatos. Se comprobó también la reanudación de las cuatro réplicas sin repetir sus etapas completadas. [Pruebas](../tests/test_h35.py)

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 tests/fixtures.py > /tmp/ato-h35-h2.json
PYTHONPATH=src python3 -u examples/h35_pipeline.py --resume
PYTHONPATH=src python3 examples/h35_reporting.py
```

- Un ajuste y familia: `PYTHONPATH=src python3 examples/h35_pipeline.py --case B16-K2 --seed 202 --family E-LDR-S`.
- Solo entrenamiento: añadir `--train-only`. Para importar etapas compatibles de otro directorio, añadir `--reuse-from results/h3_5 --results /tmp/ato-h35-alternativo`.
- Repetir test desde las políticas congeladas: `PYTHONPATH=src python3 examples/h35_pipeline.py --case B16-K2 --seed 202 --evaluate-only --replay-name verified-replay`. Otro nombre conserva una repetición separada.
- Regenerar resultados tabulares y figuras leyendo únicamente los archivos: `PYTHONPATH=src python3 examples/h35_reporting.py --results results/h3_5`.

| Figura | Vector | Ráster |
| --- | --- | --- |
| 1. Beneficio medio | [PDF](../results/h3_5/tables_figures/01_mean_profit.pdf) | [PNG](../results/h3_5/tables_figures/01_mean_profit.png) |
| 2. Distribución de beneficios | [PDF](../results/h3_5/tables_figures/02_profit_distribution.pdf) | [PNG](../results/h3_5/tables_figures/02_profit_distribution.png) |
| 3. Diferencias pareadas | [PDF](../results/h3_5/tables_figures/03_paired_differences.pdf) | [PNG](../results/h3_5/tables_figures/03_paired_differences.png) |
| 4. Tiempo de entrenamiento | [PDF](../results/h3_5/tables_figures/04_training_time.pdf) | [PNG](../results/h3_5/tables_figures/04_training_time.png) |
| 5. Tiempo medio online | [PDF](../results/h3_5/tables_figures/05_online_time.pdf) | [PNG](../results/h3_5/tables_figures/05_online_time.png) |
| 6. Beneficio y tiempo online | [PDF](../results/h3_5/tables_figures/06_profit_time.pdf) | [PNG](../results/h3_5/tables_figures/06_profit_time.png) |
| 7. Calidad y costo de entrenamiento | [PDF](../results/h3_5/tables_figures/07_incumbent_training_cost.pdf) | [PNG](../results/h3_5/tables_figures/07_incumbent_training_cost.png) |
| 8. Incumbentes, cotas y gaps | [PDF](../results/h3_5/tables_figures/08_incumbents_bounds_gaps.pdf) | [PNG](../results/h3_5/tables_figures/08_incumbents_bounds_gaps.png) |
| 9. Dimensión de las reglas | [PDF](../results/h3_5/tables_figures/09_rule_dimensions.pdf) | [PNG](../results/h3_5/tables_figures/09_rule_dimensions.png) |
| 10. Entrenamiento, validación y test | [PDF](../results/h3_5/tables_figures/10_stage_performance.pdf) | [PNG](../results/h3_5/tables_figures/10_stage_performance.png) |

H3.5 deja la infraestructura lista para el estudio H4. La memoria limitada, la agregación y la regularización quedan postergadas. [Plan actualizado](research_plan.md) · [Decisiones](decisions.md)
