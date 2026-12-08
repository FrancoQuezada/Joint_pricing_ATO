# Validación H3.1 del simulador causal y MS-RH

8 de diciembre de 2026 · ATO-Pricing v0 · Base inspeccionada `32b5b8d5cb58446052c0c7052e96f1c4e81dd3ba`.

**Resultado.** Pasaron las 27 pruebas, incluidas las 17 de H0–H2 y 10 nuevas. CPLEX reprodujo los 13 óptimos analíticos de H2. MS-RH recuperó el óptimo de MS-TREE en la instancia determinista y su beneficio esperado en el árbol condicional exacto. Las tres trayectorias de integración W conciliaron con el comprobador independiente.

## Reproducción local

Desde la raíz del proyecto. Los dos primeros comandos usan solo la biblioteca estándar.

```bash
PYTHONPATH=src python3 -S -m unittest discover -s tests -p test_core.py -v
PYTHONPATH=src python3 -S -m unittest discover -s tests -p test_simulation.py -v
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 tests/fixtures.py > /tmp/ato-pricing-h3_1-h2-fixtures.json
PYTHONPATH=src python3 examples/minimal.py --config configs/minimal.json > /tmp/ato-pricing-h3_1-h2-example.json
PYTHONPATH=src python3 examples/ms_rh.py --config configs/minimal.json --paths 3 > /tmp/ato-pricing-h3_1-ms-rh.json
```

El último comando exporta configuración y semillas, primitivas observadas, decisiones ejecutadas, disponibilidad, inventarios, pipeline, demanda, ventas perdidas, contabilidad por periodo, beneficio por trayectoria, informe del comprobador y estado de cada resolución. El JSON distingue el beneficio realizado de los objetivos de las sucesivas ventanas de planificación. [Ejemplo](../examples/ms_rh.py) · [Configuración de la instancia W](../configs/minimal.json)

## Implementación y decisiones técnicas

- La interfaz previa recibe inventario de apertura, recepciones, disponibilidad, pipeline con fechas absolutas e historia hasta el periodo anterior. La interfaz posterior recibe además el shock observado, la demanda, el pipeline actualizado y el precio y pedido irrevocables. Las ventas determinan el inventario de cierre. Cada simulación inicia su propio estado desde la instancia. [Simulador](../src/ato_pricing/simulation.py)
- Antes de cada resolución se construye una ventana de longitud `T−t+1`. La disponibilidad, con las recepciones actuales ya incorporadas, pasa a ser el inventario inicial local. Un compromiso anterior con fecha absoluta `d>t` conserva su vencimiento físico y se representa dentro del MILP como `d−t+1`. La ventana posterior comienza con el pipeline anterior a la orden actual. El pedido actual, fijado en la raíz y asociado al shock observado, entra una sola vez por los balances del MILP. Un vencimiento posterior a `T` permanece en el registro físico. [Política MS-RH](../src/ato_pricing/ms_rh.py) · [MILP base](../src/ato_pricing/baseline.py)
- La ley condicional recibe el prefijo observado anterior a la ventana concatenado con la historia interna del nodo. Los índices y las historias almacenados en el árbol son relativos a la ventana. Después del hazard, el primer nodo posterior queda fijado al shock observado con masa 1 y el generador solo se invoca para la continuación. El constructor soporta una ley exacta y el muestreo IID existente. [Árbol](../src/ato_pricing/tree.py)
- Elegí el menor precio del catálogo como referencia fija del fallback previo. Si falla la optimización previa se emite pedido cero. Si falla la posterior se venden cero unidades y se conservan precio, compra y fecha anunciada. El registro distingue óptimo certificado, incumbente factible, límite sin incumbente, infactibilidad y error del solver. Una acción inválida extraída de un incumbente queda registrada con su causa y activa el respaldo. Los errores en datos o en la construcción del árbol se propagan para su diagnóstico. [Política MS-RH](../src/ato_pricing/ms_rh.py) · [Protocolo de evaluación](evaluation_framework.md)
- Con la tolerancia de ejecución absoluta de `1e-7`, se ajustan residuos pequeños de no negatividad, demanda y disponibilidad. Si el consumo supera levemente algún recurso, se escalan las ventas por el factor común que satisface la disponibilidad. Se rechazan excesos materiales y ajustes de ventas mayores que la tolerancia. Los cambios se guardan por componente y producto como diferencias entre cantidades ejecutadas y propuestas. Los precios se seleccionan del catálogo y los selectores de CPLEX se verifican con tolerancia de integridad `1e-8`. [Simulador](../src/ato_pricing/simulation.py) · [Política MS-RH](../src/ato_pricing/ms_rh.py)
- Tras la simulación, el comprobador reconstruye en un árbol de una sola trayectoria las recepciones, estados y contabilidad a partir de acciones ejecutadas. También contrasta las cantidades del ledger, los vencimientos y los conceptos de beneficio por periodo. Usa tolerancia física `1e-7` por defecto y tolerancias de objetivo absoluta `1e-7` y relativa `1e-9`. [Comprobador independiente](../src/ato_pricing/verify.py)

## Pruebas y resultados

| Control | Esperado | Observado |
| --- | --- | --- |
| A · Causalidad previa | Con igual estado, historia y semilla de planificación, variar el shock actual y el siguiente deja fija la decisión previa del periodo 2. | En ambas trayectorias se eligió precio 6 y pedido 2. La ley de planificación tenía dos átomos. |
| B · Causalidad posterior | Con la misma información revelada en el periodo 2, cambiar solo el shock del periodo 3 deja fija la asignación. | Se vendieron 2 unidades en ambas trayectorias. |
| C · Equivalencia determinista | Las dos formulaciones obtienen beneficio 23 con horizonte económico completo. | MS-TREE y MS-RH dieron 23 dentro de tolerancia. Las ocho optimizaciones de MS-RH fueron óptimas. |
| D · Equivalencia en árbol exacto | Con probabilidades 0,8 y 0,2 en el primer shock, comprar 2 en el periodo 2 solo tras la primera rama. Con probabilidad condicional de venta 0,75, el oráculo esperado es `0.8 × 2 × (0.75 × 5 − 2) = 2.8`. | Probabilidades originales y cuatro hojas reproducidas. MS-TREE y la media ponderada de MS-RH dieron 2,8. |
| E · Asignación no miope, adaptación V03 | Con demanda actual 1 y precio fijado 4, reservar la unidad para una venta futura a 10 con probabilidad 0,5. El delta de la rama baja se fijó en −7 para que la demanda futura sea cero a ambos precios. | Venta actual 0 y objetivo posterior 5, frente al ingreso inmediato 4. |
| F · Inventario y pipeline | En el caso determinista, las órdenes de los periodos 1 y 2 deben llegar en 4 y 3. La recepción inicial del periodo 1 solo se usa una vez y la posterior a T se conserva. | Recepciones `[1,0,2,4]` y ventas correspondientes. Quedaron 3 unidades pendientes para el periodo 5. En el caso sin solver también se agregaron correctamente dos compromisos para el periodo 6. |
| G · Contabilidad | Caso con acciones prefijadas, ingresos 45, compras 14, holding 3,5 y beneficio 27,5. | Ambos cálculos dieron 27,5. El holding final fue 1. Alterar una compra del ledger sin cambiar el beneficio almacenado produjo un residuo contable de 8 y falló la verificación. |
| H · Shocks comunes | Dos políticas reciben los mismos shocks y recalculan sus demandas al precio propio. | Con precios 4 y 6 resultaron demandas 4 y 2. La disponibilidad del segundo periodo fue respectivamente 0 y 3, y los beneficios 16 y 22. |
| I · Historia condicional | Variar una observación anterior a la ventana modifica la ley incluso si el shock actual es el mismo. | Los árboles exacto y muestreado consultaron el prefijo completo para la etapa siguiente, preservaron índices locales y fijaron la primera realización posterior con masa 1. |
| J · Fallback | Etiquetar cada resultado, conservar el pedido irrevocable y completar las dos trayectorias ensayadas. | Se inyectaron un incumbente con límite de tiempo, un límite sin incumbente, una excepción DOcplex y una infactibilidad. Los últimos tres activaron respaldo. Se conservó la compra inicial de 2, su recepción y su costo. El beneficio fue −6 en ambas trayectorias, incluido el holding final. |
| K · Regresión | Conservar las 17 pruebas de H0–H2 y sus 13 oráculos. | Pasaron las 17. Un export del commit base, ejecutado desde una copia temporal, coincidió en los 13 casos con los objetivos, decisiones, verificaciones y metadatos ajenos a tiempo de reloj. El ejemplo de árbol muestreado de H2 mantuvo 27,456735136170835. |
| Acciones inválidas y redondeo | Rechazar precio inválido, cantidades no finitas, dimensiones incorrectas y violaciones materiales. Registrar correcciones pequeñas. | Todos los casos inválidos se rechazaron. El pedido −1e-8 se ejecutó como 0 y un exceso de venta de 2e-8 se ajustó a la cota correspondiente. Ambos cambios quedaron en el ledger. |

La prueba de causalidad con pedido único necesitó holding positivo. Con holding cero, comprar en el primer o segundo periodo para cubrir el tercero daba el mismo valor, lo que invalidaba una aserción sobre el periodo exacto del pedido. Se usó holding 0,2 únicamente en esa fixture. Los fallos de J fueron inyecciones controladas sobre resoluciones locales para comprobar el protocolo sin depender de la temporización de la máquina. [Pruebas con CPLEX](../tests/test_ms_rh.py) · [Pruebas sin solver](../tests/test_simulation.py) · [Oráculos de H2](baseline_validation_report.md)

Se ejecutó además `PYTHONPATH=src python3 -S examples/ms_rh.py --paths 1` para comprobar una ausencia efectiva del paquete CPLEX. Las cuatro decisiones activaron respaldo con el error de entorno registrado. El comprobador reprodujo el beneficio de −2,2, correspondiente al holding acumulado con pedidos y ventas en cero.

## Integración W sobre trayectorias externas

Se usó la instancia existente de tres componentes y dos productos con un componente común. El horizonte es de dos periodos y el branching de planificación es `[2,2]`. El panel se generó con semilla de test 404. Cada ejecución de MS-RH comenzó con un nuevo flujo privado de semilla de planificación 505. Los tres shocks iniciales realizados quedaron fuera del soporte del árbol previo de la primera ventana. Una segunda ejecución reprodujo shocks, acciones, estados, beneficios y metadatos de resolución ajenos a tiempo de reloj. [Configuración](../configs/minimal.json)

| Trayectoria | Beneficio realizado | Beneficio reconstruido | Respaldo | CPLEX pre/post de los periodos 1 y 2, tiempo de pared (ms) |
| --- | ---: | ---: | ---: | --- |
| 1 | 15,9096642355 | 15,9096642355 | 0 | 6,488 / 3,270 / 3,644 / 1,390 |
| 2 | 15,7902198743 | 15,7902198743 | 0 | 4,858 / 2,588 / 3,265 / 2,722 |
| 3 | 21,2766374672 | 21,2766374672 | 0 | 5,504 / 5,736 / 5,224 / 2,729 |

Las 12 resoluciones tuvieron incumbente, estado 101 y gap cero. Los residuos de objetivo y de ledger de las tres trayectorias fueron cero en la exportación. Las tres conservaron pedidos para el periodo 3. Se usaron CPython 3.10.12, DOcplex 2.31.254 y API y runtime CPLEX 22.1.1.0, con 1 hilo, semilla CPLEX 13, límite de 60 s por resolución, tolerancias de factibilidad e integridad de `1e-8` y gaps relativo y absoluto fijados a 0. Se observaron las advertencias de pandas sobre versiones de `numexpr` y `bottleneck` ya registradas en H2. [Entorno de H2](implementation_audit.md)

## Límites

La equivalencia con MS-TREE se verificó con la misma ley condicional exacta y resoluciones óptimas. En el modo muestreado, cada resolución usa su propio árbol condicionado y sus certificados pertenecen a esas ventanas. Las tres trayectorias W comprueban integración y contabilidad. Quedan pendientes el piloto estadístico, la caracterización del efecto de los empates fuera de las fixtures y el comportamiento con límites de tiempo de producción. TS-COMMIT, las LDR y los benchmarks de literatura corresponden a los siguientes encargos. [Plan de investigación](research_plan.md) · [Protocolo de evaluación](evaluation_framework.md)
