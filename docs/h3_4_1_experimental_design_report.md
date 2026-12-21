# H3.4.1 · Capacidad, complejidad y valor de las reglas LDR

Base de implementación `d30b0e77877cf0bdef57236efb080921b8703d43`. Se conservó W4 y se cruzaron tres tamaños de árbol con tres catálogos. El propósito fue observar cuándo las restricciones afines tienen un costo verificable y cómo cambia su evaluación al incorporar inventario o precios candidatos. [Diseño](../configs/h3_4_1.json) · [Plan de investigación](research_plan.md) · [Decisiones](decisions.md)

## Diseño y alcance de las comparaciones

| Árbol | Ramificación de entrenamiento | Hojas efectivas | Nodos pre / post | Rango exógeno por periodo |
| --- | --- | ---: | ---: | --- |
| B16 | 2, 2, 2, 2 | 16 | 15 / 30 | 1, 2, 4, 8 |
| B81 | 3, 3, 3, 3 | 81 | 40 / 120 | 1, 3, 9, 15 |
| B128 | 4, 4, 4, 2 | 128 | 85 / 212 | 1, 4, 10, 16 |

Cada árbol se generó reiniciando los flujos privados de semilla 202 y muestreando su ramificación. El consumo de esos flujos depende del árbol. Cada rama lleva su probabilidad y el generador consolida observaciones duplicadas. Las hojas efectivas coincidieron con las nominales. Los árboles no son anidados. Todos los métodos de entrenamiento de una celda reciben exactamente el mismo árbol. Las tres celdas del mismo árbol comparten el proceso, la física y el intervalo continuo.

K2 conserva los precios originales. K5 y K10 equiespacian los precios en los mismos extremos, `[4,6]` y `[5,7]`. El programa entrena las reglas escalares una vez por árbol, archiva todos los candidatos y vuelve a verificar sus soluciones continuas después de vincular el catálogo correspondiente. K5 y K10 contabilizan cero nuevas llamadas de entrenamiento escalar. Las proyecciones discretas y las resoluciones online se contabilizan aparte. Los resultados indican tanto el costo medido del ajuste compartido como el tiempo incremental imputado a cada celda.

Las nueve celdas reutilizan los mismos tres shocks de trayectoria de W4 de H3.3.5. El controlador recibe las semillas de planificación indexadas y la historia observable. La ramificación online es `[2,2,2,2]`, con truncamiento al horizonte restante. Cada política procesa demanda e inventario propios. MS-RH reoptimiza con el catálogo de su celda. TS-COMMIT aprende su compromiso en el árbol de entrenamiento. MAX-PRICE y MIN-PRICE fijan precios extremos y usan el mismo LP causal de E para pedidos y ensamblaje. Las SD usan RH-ITER con cuatro iteraciones, 2 s por llamada y 6 s por decisión. Los vínculos a los ledgers completos están en los resultados individuales.

### Presupuesto de entrenamiento

CPython 3.10.12, DOcplex 2.31.254 y runtime CPLEX 22.1.1.0, un hilo, semilla CPLEX 13 y tolerancia de factibilidad `1e-8`. Los ajustes globales tienen hasta 60 s de solver por resolución. Las envolventes QP también tienen 60 s. Cada LP o QP de un método iterativo tiene hasta 2 s. Las cotas siguientes se refieren a tiempo acumulado de solver. El tiempo total medido incluye construcción, verificación y gestión de los bloques.

| Método | Máximo de llamadas iterativas | Presupuesto incremental de solver | Costo completo |
| --- | --- | ---: | --- |
| SD-LDR-V-AO | 5 vueltas × 2 bloques | 20 s | Añade hasta 60 s de E-LDR-V. |
| IH-V-MANUSCRIPT-v0 | 5 vueltas × 2 bloques y proyección final | 22 s | Añade hasta 60 s de E-LDR-V. |
| E-LDR-S-AO | 3 inicios × (1 ajuste + 12 vueltas × 2 bloques) | 150 s | Incluido en la cartera E escalar. |
| E-LDR-S, cartera | E-AO, QP/LB/UB y una reoptimización | 332 s | Se entrena una vez por árbol. |
| SD-LDR-S-AO-LP / AO-QP / AO-CVX | 3 inicios × 3 vueltas × (2 / 2 / 3 bloques) | 36 / 36 / 54 s | Cada variante añade E y hasta 4 s de recuperaciones compartidas. |
| SD-LDR-S, cartera | Las tres variantes y dos recuperaciones | 130 s | Hasta 462 s con la cartera E. |

Se mantuvieron las inicializaciones anteriores y la regla de selección de H3.4.0. El candidato gamma cero está disponible y prevalece en empates dentro de `1e-7`. El panel se abre después de seleccionar los ajustes. Los estados de parada, tiempos de construcción y de solver, ticks, llamadas, dimensiones, incumbentes y cotas de cada llamada quedan identificados. El valor condicionado de una llamada se conserva en una columna distinta del certificado conjunto.

## Rango y dimensionalidad

Las matrices incluyen el intercepto y tienen 1, 7, 13 y 19 columnas exógenas. B16 tiene rango fila completo. B81 lo pierde en el cuarto periodo, con rango 15/27. B128 lo pierde en los periodos 3 y 4, con rango 10/16 y 16/64, respectivamente. Se corroboró la SVD mediante eliminación por pivotes. El CSV registra singularidades, tolerancia, nulidad, condición y proporción rango/nodos. Una matriz deficiente registra la condición como indefinida.

Para cada estado operacional usado se evalúa `Psi=[Phi,B]`. Se reporta cuánto aumenta su rango, la dimensión representable adicional y el residuo de proyectar cada columna de inventario sobre el espacio exógeno. El fichero de candidatos conserva los diagnósticos de resoluciones intermedias verificadas. Añadir una dimensión a esa matriz describe las tablas alcanzables con ese inventario fijado. El inventario depende de las decisiones, por lo que este cálculo no certifica el conjunto global de reglas SD. Tampoco una deficiencia de rango implica por sí sola una pérdida económica.

| Familia | K2 nominal / libre | K5 nominal / libre | K10 nominal / libre |
| --- | ---: | ---: | ---: |
| E-LDR-V | 160 / 80 | 400 / 320 | 800 / 720 |
| SD-LDR-V-AO | 208 / 104 | 520 / 416 | 1 040 / 936 |
| E-LDR-S | 80 / 80 | 80 / 80 | 80 / 80 |
| SD-LDR-S | 104 / 104 | 104 / 104 | 104 / 104 |

La dimensión efectiva de cada tabla sobre el árbol se calcula por etapa. Se suma el rango para S y el rango por los grados de libertad (K-1) para V, en ambos casos por producto. La igualdad de parámetros libres con K2 se pierde al ampliar la grilla. Las dimensiones de LP/QP reflejan también variables de operación y restricciones de demanda. [Rangos de ajustes seleccionados](../results/h3_4_1/ranks.csv) · [Rangos de candidatos](../results/h3_4_1/candidate_ranks.csv) · [Dimensiones por método](../results/h3_4_1/training.csv)

## Certificados y pérdida por restringir la regla

V-LIBRE optimiza pesos por nodo y acota E-LDR-V y SD-LDR-V-AO. Se calcula la pérdida exacta V cuando la relajación libre y E quedan certificados. La proporción recuperada usa el mejor incumbente SD verificado y se omite si la pérdida de E es cero. Ese cociente mide la mejora encontrada por AO con este presupuesto.

La referencia escalar tiene un precio por producto y nodo, el intervalo de W4, las restricciones físicas de las LDR escalares y la misma formulación continua de demanda. Se resolvieron el QP libre y la envolvente convexa superior por ventas perdidas donde la demanda bruta es no negativa en todo el intervalo. El beneficio real de un incumbente verificado de cualquier método escalar es una cota inferior admisible del problema libre. Las cotas superiores de referencia vienen del QP global libre o de la envolvente superior. Para E se admite además su propia cota, y solo B16 permite transferir una cota específica de E a SD. El rango fila completo prueba que la pérdida de representación escalar en B16 es exactamente cero, aunque las distintas resoluciones puedan producir incumbentes distintos por el tiempo disponible.

Para maximización se calcula la pérdida afín a partir de cotas `L,U` como
`[max(0,L_libre−U_LDR), U_libre−L_LDR]`. La diferencia entre los incumbentes del QP libre y E figura en otra columna. Los valores objetivos de IH son los del LP condicionado a los últimos pesos. Las cotas de ese LP tienen ese mismo alcance. Las envolventes escalares se reportan con el beneficio real verificado y el objetivo subrogado por separado. [Pérdida e intervalos](../results/h3_4_1/restriction_cost.csv) · [Cotas y dimensiones](../results/h3_4_1/training.csv) · [Llamadas de solver](../results/h3_4_1/subproblems.csv)

## Resultados de entrenamiento

| Celda | Pérdida exacta E-V | Mejora del incumbente SD-V | Fracción recuperada | Mejora del incumbente SD-S |
| --- | ---: | ---: | ---: | ---: |
| B16-K2 | 0 | 0 | — | 0 |
| B16-K5 | 0 | 0 | — | 0 |
| B16-K10 | 0 | 0 | — | 0 |
| B81-K2 | 0,189819 | 0,070866 | 37,33 % | 0,002460 |
| B81-K5 | 0,290268 | 0,092048 | 31,71 % | 0,002460 |
| B81-K10 | 0,289311 | 0,084063 | 29,06 % | 0,002460 |
| B128-K2 | 0,628519 | 0,006789 | 1,08 % | 0,010068 |
| B128-K5 | 0,819306 | 0,102738 | 12,54 % | 0,010068 |
| B128-K10 | 0,821474 | 0 | 0 % | 0,010068 |

En las nueve celdas, E-LDR-V y la relajación libre se resolvieron a optimalidad. Los seis costos positivos de B81/B128 acreditan una restricción económica en el dominio vectorial. En las operaciones de E-V, SD-V, E-S, SD-S y MS-TREE, las tres columnas de disponibilidad elevaron el rango de 15 a 18 en el periodo 4 de B81 y de 10 a 13 y de 16 a 19 en los dos últimos periodos de B128. Los rangos ampliados quedaron por debajo del número de nodos. B16 ya tenía rango fila completo.

SD-LDR-V-AO quedó certificado por la cota libre en B16. En B128-K10 su primer bloque agotó los 2 s y quedó seleccionado gamma cero. Esta celda mide el resultado bajo el presupuesto fijado. Las variantes escalares solo mejoraron el incumbente E de B81 y B128 mediante AO-QP. Los incrementos de la tabla son del método encontrado, con los mismos valores continuos en K2/K5/K10 por diseño.

| Árbol | Incumbente QP libre | Mejor cota libre | Incumbente E-S | Cota E-S | Incumbente SD-S | Cota SD-S |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| B16 | 58,707241 | 62,858933 | 58,675467 | 62,858933 | 58,675467 | 62,858933 |
| B81 | 55,871898 | 61,390306 | 55,650757 | 61,390306 | 55,653217 | 61,390306 |
| B128 | 57,121113 | 63,554259 | 56,475430 | 63,315461 | 56,485499 | 63,554259 |

Los seis QP globales libres y exógenos llegaron al límite de tiempo. Las envolventes QP convexas terminaron óptimas para sus respectivos objetivos. La demanda bruta mínima fue 0,773191, 0,615243 y 0,088454, respectivamente, de modo que se pudo usar el modelo de ventas perdidas en los tres árboles. Los intervalos de pérdida para E-S en B81 y B128 contienen cero y tienen extremos superiores 5,739550 y 7,078829. Queda abierta una certificación de pérdida estrictamente positiva en esos árboles para el dominio escalar. La cota exógena 63,315461 de B128 se aplica a E. La cota usada para SD fue 63,554259, procedente del problema libre.

B16-K2 recuperó los objetivos previos de MS-TREE, relajación vectorial libre, TS-COMMIT, E-LDR-V, SD-LDR-V-AO e IH. El QP exógeno escalar limitado por reloj produjo otro incumbente. Tras reoptimizar a sus precios, se obtuvo 58,675467 frente a 58,675407 previo. El panel, las características y los controladores coincidieron. [Resultados B16-K2](../results/h3_4_1/B16-K2.json)

### Complejidad y límites observados

En B128, el LP E-LDR-V pasó de 2 663 variables y 2 498 restricciones con K2 a 8 055 y 7 250 con K10. El método consumió aproximadamente 0,35 y 3,25 s completos en esas dos celdas. La mayor llamada observada de SD-LDR-V-AO en K10 coincide con su bloque A incompleto. Su máximo observado refleja que el bloque B no se lanzó. La cartera E escalar de B128 tomó aproximadamente 62,2 s y la cartera SD añadió 19,2 s. El costo fijo del QP global domina esa cartera. El crecimiento más lento en coeficientes de S al variar K explica la reutilización, pero el tamaño del LP vectorial y el QP global limitado representan costos y garantías diferentes.

El MILP MS-TREE llegó a 60 s en B81-K10 y en las tres celdas B128. Se conservaron los cuatro incumbentes verificados, con brechas relativas sobre el incumbente de 0,031 %, 0,198 %, 0,090 % y 0,101 %, respectivamente. TS-COMMIT certificó sus nueve ajustes. En V y S los modelos de entrenamiento usan cero variables binarias de entrada. El QP global continuo activa internamente el motor MIQP de CPLEX.

## Valor económico y contraste IH con MAX-PRICE

| Celda | SD-V − E-V ejecutado | SD-S − E-S ejecutado | IH − MAX ejecutado | Precios IH = MAX en ejecución |
| --- | ---: | ---: | ---: | ---: |
| B16-K2 | 0 | 0 | 0 | 24/24 |
| B16-K5 | 0 | 0 | 0 | 24/24 |
| B16-K10 | 0 | 0 | −5,602 | 18/24 |
| B81-K2 | −0,148 | −0,549 | 0 | 24/24 |
| B81-K5 | +0,788 | −5,212 | −0,027 | 24/24 |
| B81-K10 | +1,658 | −5,869 | −2,072 | 19/24 |
| B128-K2 | +4,601 | +9,448 | 0 | 24/24 |
| B128-K5 | −3,454 | +8,346 | −1,893 | 20/24 |
| B128-K10 | 0 | +8,113 | −5,230 | 12/24 |

En el árbol de entrenamiento, el último calendario proyectado de IH eligió los precios máximos en las nueve celdas. Sobre el panel, IH reprodujo precio, pedido, ensamblaje y beneficio de MAX en B16-K2, B16-K5, B81-K2 y B128-K2. En B81-K5 los precios ejecutados coincidieron, pero los pedidos coincidieron en 6/12 periodos y el ensamblaje en 9/12. RH-ITER usa precios futuros planificados para decidir las operaciones. La igualdad de las decisiones actuales de precio no impone igualdad de la continuación. En este panel IH nunca superó el beneficio medio de MAX.

RH-ITER registró 194, 201 y 213 decisiones consistentes sobre 216 para SD-V, SD-S e IH. Detectó 16, 9 y 3 ciclos y aplicó 22, 15 y 3 respaldos, respectivamente. Se conservó cada trayectoria y se comprobó el precio aplicado, la física y el ledger, también cuando el controlador usó una continuación inconsistente. Estas son comparaciones pareadas de tres trayectorias por celda. La selección por validación, las inferencias estadísticas y el estudio de escalabilidad quedan para fases posteriores. [Métricas operacionales](../results/h3_4_1/operations.csv) · [Diferencias por trayectoria](../results/h3_4_1/paired.csv) · [Coincidencias IH–MAX](../results/h3_4_1/ih_vs_max.csv)

## Reproducción y archivos

Pasaron las 63 pruebas anteriores y ocho nuevas. Los 13 casos analíticos H2 reprodujeron objetivos, decisiones, cotas y balances. Las 243 ejecuciones de la matriz pasaron la verificación independiente del ledger. La repetición de B16 con el ajuste escalar archivado reprodujo las decisiones, beneficios, diferencias pareadas y estados de solver de los tres catálogos al omitir tiempos. [Pruebas](../tests/test_h341.py)

Desde la raíz del repositorio:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 tests/fixtures.py > /tmp/ato-h341-h2.json
PYTHONPATH=src python3 -u examples/h341_experiment.py --resume
PYTHONPATH=src python3 examples/h341_figures.py
```

`--tree B16`, `--tree B81` o `--tree B128` permite ejecutar cada etapa. `--results` permite repetir en otro directorio. Un ajuste escalar archivado se reutiliza solo si coinciden árbol, instancia, opciones y presupuesto. Los QP y MILP limitados por reloj pueden devolver otro incumbente o cota en una repetición desde cero. Para revisar los mismos ajustes, usar los archivos comprimidos entregados.

| Árbol | K2 | K5 | K10 | Candidatos escalares compartidos |
| --- | --- | --- | --- | --- |
| B16 | [JSON](../results/h3_4_1/B16-K2.json) | [JSON](../results/h3_4_1/B16-K5.json) | [JSON](../results/h3_4_1/B16-K10.json) | [JSON comprimido](../results/h3_4_1/scalar-B16.json.gz) |
| B81 | [JSON](../results/h3_4_1/B81-K2.json) | [JSON](../results/h3_4_1/B81-K5.json) | [JSON](../results/h3_4_1/B81-K10.json) | [JSON comprimido](../results/h3_4_1/scalar-B81.json.gz) |
| B128 | [JSON](../results/h3_4_1/B128-K2.json) | [JSON](../results/h3_4_1/B128-K5.json) | [JSON](../results/h3_4_1/B128-K10.json) | [JSON comprimido](../results/h3_4_1/scalar-B128.json.gz) |

Cada celda conserva además un `*-candidates.json.gz` con las resoluciones vectoriales, las referencias discretas y el árbol completo. CSV disponibles para [entrenamiento](../results/h3_4_1/training.csv), [resoluciones](../results/h3_4_1/subproblems.csv), [operación](../results/h3_4_1/operations.csv), [diferencias pareadas](../results/h3_4_1/paired.csv), [IH frente a MAX](../results/h3_4_1/ih_vs_max.csv) y [costo de restricción](../results/h3_4_1/restriction_cost.csv).

| Figura | Vector | Ráster |
| --- | --- | --- |
| 1. Capacidad representacional | [PDF](../results/h3_4_1/01_capacity.pdf) | [PNG](../results/h3_4_1/01_capacity.png) |
| 2. Dimensionalidad | [PDF](../results/h3_4_1/02_dimensions.pdf) | [PNG](../results/h3_4_1/02_dimensions.png) |
| 3. Tamaño de problemas | [PDF](../results/h3_4_1/03_problem_sizes.pdf) | [PNG](../results/h3_4_1/03_problem_sizes.png) |
| 4. Calidad vectorial | [PDF](../results/h3_4_1/04_vector_quality.pdf) | [PNG](../results/h3_4_1/04_vector_quality.png) |
| 5. Calidad escalar | [PDF](../results/h3_4_1/05_scalar_quality.pdf) | [PNG](../results/h3_4_1/05_scalar_quality.png) |
| 6. Complejidad computacional | [PDF](../results/h3_4_1/06_runtime.pdf) | [PNG](../results/h3_4_1/06_runtime.png) |
| 7. Valor del inventario | [PDF](../results/h3_4_1/07_inventory_value.pdf) | [PNG](../results/h3_4_1/07_inventory_value.png) |
| 8. Compromiso calidad–tiempo | [PDF](../results/h3_4_1/08_quality_time.pdf) | [PNG](../results/h3_4_1/08_quality_time.png) |
| 9. Políticas ejecutadas | [PDF](../results/h3_4_1/09_execution.pdf) | [PNG](../results/h3_4_1/09_execution.png) |
