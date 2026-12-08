# Validación H3.2 de las formulaciones two-stage y TS-COMMIT

8 de diciembre de 2026 · ATO-Pricing v0 · Base local `2c366706e76175e10c01f2f0e40d21e2ece02a48`.

**Resultado.** Pasaron las 35 pruebas, incluidas las 27 de H0–H3.1. Se reprodujeron los 13 óptimos de H2. Quedaron validadas las dos formulaciones two-stage y la ejecución causal del plan TS-COMMIT sobre las instancias ensayadas.

## Reproducción local

Ejecutar desde la raíz del proyecto con Python 3.10 y CPLEX accesible desde ese intérprete.

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 tests/fixtures.py > /tmp/ato-pricing-h3_2-h2.json
PYTHONPATH=src python3 examples/ms_rh.py --config configs/minimal.json --paths 3 > /tmp/ato-pricing-h3_2-h31.json
PYTHONPATH=src python3 examples/two_stage.py --config configs/minimal.json --paths 3 > /tmp/ato-pricing-h3_2-w.json
```

El último comando exporta árboles, parámetros, semillas, el plan congelado, metadatos de CPLEX y verificación de los tres modelos de entrenamiento. La sección de ejecución contiene los shocks test por trayectoria, el registro por periodo y los totales por política. Se verifican por separado las relaciones entre objetivos certificados y la consistencia física de las trayectorias externas. [Ejemplo](../examples/two_stage.py) · [Configuración W](../configs/minimal.json)

Para probar el núcleo y el simulador con la biblioteca estándar.

```bash
PYTHONPATH=src python3 -S -m unittest discover -s tests -p test_core.py -v
PYTHONPATH=src python3 -S -m unittest discover -s tests -p test_simulation.py -v
```

Las 13 pruebas de estos dos comandos también pasaron. Python 3.10.12, DOcplex 2.31.254 y API y runtime CPLEX 22.1.1.0. Configuración de resolución con un hilo, semilla CPLEX 13, límite de 60 s por problema, tolerancias de factibilidad e integridad de `1e-8` y límites de gap relativo y absoluto en cero. El comprobador usa factibilidad absoluta `1e-7` y tolerancias de objetivo absoluta `1e-7` y relativa `1e-9`. Persistieron las advertencias informativas de pandas sobre `numexpr` y `bottleneck`. [Entorno auditado](implementation_audit.md)

## Información y formulación

| Modelo | Precios y compras | Ensamblaje e inventarios |
| --- | --- | --- |
| MS-TREE | Una decisión por historia anterior al hazard. | Una decisión por historia posterior al hazard. |
| TS-COMMIT | Una decisión por periodo, fijada para todas las historias al inicio del horizonte. | Una decisión por historia posterior al hazard, con el mismo recourse causal de MS-TREE. |
| TS-CLAIRVOYANT | Una decisión por periodo, fijada para todas las historias al inicio del horizonte. | Una copia por periodo y hoja completa. El objetivo aprovecha el conocimiento anticipado de los shocks futuros durante el ensamblaje. |

Los dos modelos TS comparten el objeto de variable de precio o pedido entre los nodos previos del mismo periodo. Los balances, demanda y costos de las tres formulaciones se construyen en el mismo módulo. En TS-CLAIRVOYANT cada copia de ensamblaje se pondera con la masa de su hoja y usa el inventario precedente de esa misma hoja. El lead time de una compra sigue siendo el observado para ese periodo de emisión en la hoja. Las compras comunes se cargan una vez por periodo porque las masas de los nodos previos suman uno. La variante anticipativa reproduce la estructura informativa de `TS_linear` del legado bajo la física y contabilidad v0. TS-COMMIT combina un plan inicial de lazo abierto con recourse causal multietapa. [Formulaciones CPLEX](../src/ato_pricing/baseline.py) · [Auditoría del legado](implementation_audit.md)

En un mismo árbol, cualquier solución de TS-COMMIT es admisible en MS-TREE porque se pueden repetir sus decisiones previas comunes. También es admisible en TS-CLAIRVOYANT porque sus decisiones posteriores pueden copiarse a cada hoja descendiente y conservar el mismo objetivo ponderado. Por ello, ambos óptimos son mayores o iguales al de TS-COMMIT. Los oráculos de abajo muestran las dos ordenaciones posibles entre MS-TREE y TS-CLAIRVOYANT. La diferencia entre los objetivos de las dos formulaciones TS mide el efecto de permitir anticipación en el ensamblaje con la estructura de compromisos adoptada. El EVPI de todo el sistema requeriría poder adaptar también precios y pedidos con información perfecta. [Modelo base](mathematical_model.md) · [Pruebas](../tests/test_two_stage.py)

## Entrenamiento, ejecución y decisiones técnicas

- La ejecución usa un plan inmutable de precios y pedidos por periodo. El entrenamiento registra la instancia, el árbol efectivo, la semilla usada para generarlo, el incumbente, su objetivo, cota, gap y tiempo. El comprobador reconstruye balances y contabilidad y contrasta compromisos entre nodos del mismo periodo. Un resultado sin incumbente o con verificación fallida se devuelve con estado de diagnóstico y plan vacío.
- Cada trayectoria empieza a partir de la instancia inicial. En la fase previa, TS-COMMIT devuelve la acción del plan para ese periodo sin resolver un modelo. Después del hazard, el controlador común fija el shock observado y todos los precios y pedidos del horizonte económico restante. La única decisión actual que extrae es cuánto ensamblar. La ventana incorpora la disponibilidad ya recibida y vuelve a indexar únicamente los compromisos de recepción pendientes.
- El respaldo posterior vende cero unidades, conserva precios, nuevas compras y fechas de llegada y registra la causa. La ejecución sigue cargando compras y holding. La falta de un plan tras el entrenamiento impide crear la política.
- El ejemplo reutiliza un solo plan TS-COMMIT en las tres trayectorias. Cada política y trayectoria recibe un controlador nuevo. La semilla de planificación se reinicia en ambas políticas. MS-RH también consume muestras al decidir precios y compras, así que las corrientes pueden avanzar de forma diferente y producir árboles de continuación distintos. El panel externo de shocks se comparte íntegramente y se genera con un flujo separado.

[Entrenamiento y política TS-COMMIT](../src/ato_pricing/two_stage.py) · [Controlador de ventanas](../src/ato_pricing/ms_rh.py) · [Comprobador](../src/ato_pricing/verify.py)

## Oráculos y pruebas

Todos los óptimos de esta tabla se certificaron con estado 101, mejor cota igual al objetivo y gap cero.

| Caso | MS-TREE | TS-COMMIT | TS-CLAIRVOYANT | Oráculo y observación |
| --- | ---: | ---: | ---: | --- |
| Ensamblaje anticipativo, adaptación V03 | 5 | 5 | 7 | Un único componente sirve a dos productos, con precios 4 y 10. En el periodo 1 solo tiene demanda el primero. En el periodo 2 el segundo tiene demanda 1 con probabilidad 0,5. Si se vende una fracción `q` al inicio, el valor causal es `4q + 5(1−q)`, máximo 5. Conocer la hoja da `(4+10)/2 = 7`. Las dos copias iniciales de ensamblaje vendieron 1 y 0 en las hojas anticipativas. |
| Adaptación causal de precios | 9 | 8 | 8 | Con dos señales de probabilidad 0,5, en el periodo 2 el precio 2 obtiene 6 en ambas ramas y el precio 4 obtiene 4 o 12. Adaptar el precio da `(6+12)/2 = 9`. El mejor precio común da 8. Se observaron precios 2 y 4 en MS-TREE y precio 4 en ambos nodos de TS-COMMIT. |
| Pedido positivo compartido | 4,5 | 3,5 | 3,5 | El pedido de 2 del periodo 2 cuesta 4. En la rama de masa 0,75 genera un ingreso de 10 y en la rama de masa 0,25 no tiene venta. El compromiso obtiene `0,75×10−4 = 3,5`. El pedido adaptativo se emite únicamente en la primera rama y obtiene `0,75×(10−4) = 4,5`. Se verificó el mismo pedido positivo de 2 en los dos nodos TS-COMMIT y su llegada en el periodo 3. |
| Determinista, inventario y cruces | 23 | 23 | 23 | Una recepción inicial en el periodo 1 y pedidos de 4 y 2 al inicio de los periodos 1 y 2. Llegan 2 en el periodo 3 y 4 en el periodo 4. Ingreso 35, compras 12 y holding 0. La ejecución dio 23 y conservó un compromiso inicial de 3 unidades para el periodo 5. |

Controles adicionales observados.

- En V03 se ejecutó el mismo plan congelado sobre ambas hojas, con el mismo prefijo y asignación del primer periodo. La esperanza de la ejecución causal fue 5, igual al entrenamiento. También se recuperó 3,5 al reproducir las dos hojas del caso de pedido positivo compartido.
- Para probar la fijación de todo el horizonte en ejecución, se dio al controlador un plan con precio 4 en ambos periodos y una compra futura comprometida de 1 unidad sin recepción dentro del horizonte. TS-COMMIT vendió hoy y su beneficio fue 2, incluyendo el costo de esa compra. Con el precio y pedido futuro libres, el controlador reservó el componente para vender a precio 10 y obtuvo 9,9.
- Un fallo de solver inyectado en ambas asignaciones preservó las compras 2 y 1 y los precios 5 y 4. Se recibió el primer pedido en el periodo 2 y el segundo quedó pendiente para el 3. El comprobador reprodujo un beneficio de −10 al conciliar compras y holding.
- Se rechazaron tanto una resolución con estado CPLEX 103 como un incumbente cuyo objetivo había sido alterado. Se confirmó con `PYTHONPATH=src python3 -S examples/two_stage.py --paths 1` que la falta de CPLEX produce un diagnóstico y una exportación sin plan ni trayectorias TS-COMMIT.
- El comprobador marcó un residuo de lazo abierto de 1 al sustituir las decisiones comprometidas por selectores adaptativos. Una copia temporal del commit base reprodujo los tres registros de MS-RH y las 13 fixtures H2, con las mismas decisiones, estados, objetivos y verificaciones, omitiendo los campos de tiempo para la comparación.

[Pruebas H3.2](../tests/test_two_stage.py) · [Validación H3.1](h3_1_simulation_validation_report.md) · [Oráculos H2](baseline_validation_report.md)

## Integración W

La configuración usa tres componentes, dos productos, dos periodos y ramificación `[2,2]`. Semillas de entrenamiento, test y planificación `202, 404, 505`. El plan TS-COMMIT fijó precios `(6,7)` en ambos periodos. Las compras fueron `(2,261390298, 0, 2,261390298)` en el primer periodo y cero en el segundo. Una segunda ejecución reprodujo config, plan, shocks, ledger y certificados al excluir tiempos de reloj. [Configuración y semillas](../configs/minimal.json)

### Entrenamiento en el mismo árbol

| Formulación | Objetivo | Mejor cota | Gap | Variables / restricciones | Total / llamada al solver (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| MS-TREE | 27,4567351362 | 27,4567351362 | 0 | 75 / 60 | 23,041 / 5,413 |
| TS-COMMIT | 27,4567351362 | 27,4567351362 | 0 | 68 / 58 | 381,259 / 6,503 |
| TS-CLAIRVOYANT | 27,5100427154 | 27,5100427154 | 0 | 86 / 76 | 22,306 / 4,318 |

Las tres resoluciones terminaron con estado 101. Los objetivos de MS-TREE y TS-COMMIT difirieron en aproximadamente `7,1e-15`, dentro de la tolerancia de comparación de `1e-7`. Los tiempos totales incluyen construcción y verificación. La primera llamada, TS-COMMIT, también incluye la carga de las interfaces de optimización. Se midió aparte la generación del árbol, 0,825 ms en esta ejecución. El objetivo de TS-CLAIRVOYANT pertenece al modelo con ensamblaje anticipativo.

### Ejecución en tres trayectorias externas compartidas

| Trayectoria | Política | Beneficio | Ingresos | Compras | Holding | Ejecución (ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | MS-RH | 15,909664 | 28,000000 | 11,351759 | 0,738577 | 60,068 |
| 1 | TS-COMMIT | 20,510795 | 27,887293 | 6,784171 | 0,592327 | 28,771 |
| 2 | MS-RH | 15,790220 | 28,000000 | 11,351759 | 0,858022 | 66,157 |
| 2 | TS-COMMIT | 20,510795 | 27,887293 | 6,784171 | 0,592327 | 27,856 |
| 3 | MS-RH | 21,276637 | 33,166662 | 11,351759 | 0,538266 | 66,417 |
| 3 | TS-COMMIT | 18,663551 | 26,000000 | 6,784171 | 0,552278 | 27,762 |

Las 18 resoluciones online fueron óptimas y hubo cero activaciones de respaldo. Se verificó para cada ejecución la identidad del beneficio con ingresos menos compras y holding. Los residuos de objetivo y de ledger de las seis ejecuciones fueron cero. Ambas políticas eligieron los mismos precios en estas tres trayectorias y la demanda recalculada coincidió. Las compras, las ventas y los estados finales variaron. El JSON conserva demanda, ventas y demanda perdida por producto, inventarios, precios y pedidos por periodo, pipeline final y tiempos y estados de cada resolución. [Exportador](../examples/two_stage.py)

## Alcance

La equivalencia de objetivos entre entrenamiento y ejecución TS-COMMIT se verificó con la ley condicional exacta y resoluciones óptimas. Las trayectorias W son un control de integración. Sus beneficios realizados corresponden a políticas que resolvieron sus propios árboles pequeños de continuación. Las desigualdades entre los objetivos en el árbol de entrenamiento se aplican a ese árbol y a esas estructuras de información. El análisis estadístico fuera de muestra, las LDR y los benchmarks de literatura quedan para los siguientes encargos. [Protocolo de evaluación](evaluation_framework.md) · [Plan de investigación](research_plan.md)
