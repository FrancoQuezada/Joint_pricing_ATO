# Validación H3.3.1–2 de E-LDR-V y SD-LDR-V

21 de diciembre de 2026 · ATO-Pricing v0 · Base local `9c4e869feaea7a67b1c6d413da825ace4364123c`.

Pasaron las 41 pruebas locales, incluidas las 35 anteriores, y se reprodujeron los 13 óptimos de H2. CPLEX certificó el LP de E-LDR-V, los dos LP condicionales de SD-LDR-V y el LP de reoptimización tras proyectar los precios de E. La alternancia alcanzó la cota de la relajación libre dentro de tolerancia en los dos árboles W ensayados. La garantía general de la alternancia queda abierta.

## Reproducción

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -S -m unittest discover -s tests -p test_vector_rule.py -v
PYTHONPATH=src python3 tests/fixtures.py > /tmp/ato-pricing-vector-h2.json
PYTHONPATH=src python3 examples/vector_ldr.py --config configs/vector_ldr_w.json > /tmp/ato-pricing-vector-w4.json
PYTHONPATH=src python3 examples/vector_ldr.py --config configs/minimal.json > /tmp/ato-pricing-vector-w2.json
```

Entorno local efectivo con CPython 3.10.12, DOcplex 2.31.254 y API y runtime CPLEX 22.1.1.0. Se resolvieron los modelos con 1 hilo, semilla CPLEX 13, límite de 60 s por resolución y tolerancia de factibilidad `1e-8`. CPLEX devolvió estado 1 para los LP y 101 para MS-TREE. Para un LP óptimo se registra el objetivo como cota certificada y gap cero. En esta sesión continuaron las advertencias de pandas sobre versiones de `numexpr` y `bottleneck`. Los JSON incluyen configuración, árbol, coeficientes, pesos, disponibilidad, decisiones y balances, certificados, tiempos y tratamiento de cada bloque. [Ejemplo](../examples/vector_ldr.py) · [Configuración W de cuatro periodos](../configs/vector_ldr_w.json)

## Auditoría del manuscrito y del código

El PDF de Vicente Arce se inspeccionó en las secciones 4.1–4.4 y los algoritmos 1 y 2. Su SHA-256 es `f6e8a8d99a1c7717e96e2db19c2e7eb3d3d2678393f54644bed32ef6a77c18ca`. La revisión estática del legado se fijó al commit `caf8ea9c991e2a98dcf46cfaf782e9dc8965e733`. [Manuscrito](../references/Manuscrito_VicenteArce.pdf) · [Commit de referencia](https://github.com/varce104/ATO_PRICING/tree/caf8ea9c991e2a98dcf46cfaf782e9dc8965e733)

| Aspecto | Manuscrito y código | Implementación |
| --- | --- | --- |
| Pesos, ventas e ingresos | Las ecuaciones (13)–(16) ligan pesos afines a ventas desagregadas y usan demanda bruta. `MS_linear_affine` usa la tabla de demanda total recortada y maximiza ingresos desagregados menos compras y holding. | Se conserva la estructura de ventas e ingresos. El recorte de demanda sigue v0. El simplex se exige en los nodos de entrenamiento según la especificación vigente. Manuscrito y código imponen además identidades globales sobre las sumas de interceptos y pendientes. El modelo vigente deja que incluso la suma de pesos pueda variar fuera del árbol. |
| Historia y disponibilidad | La segunda definición activa de `build_phi` rellena con ceros las posiciones contemporáneas y futuras. `build_phi_inv` usa cero en la raíz y el inventario de cierre anterior escalado en los periodos siguientes. | La historia contiene solo observaciones anteriores. La regla SD usa disponibilidad propia tras recepciones, incluido el stock de la raíz. La escala del inventario permanece fija desde la configuración. |
| AF-EVAL | El algoritmo 1 y `Affine_eval` decodifican con argmax y reoptimizan operaciones con los precios fijados. El exportador del legado aplica `numpy.argmax` al vector de pesos de entrenamiento. | Se reproduce esa lógica para E. Se parte de los coeficientes releídos de JSON. El selector aplica el menor precio dentro de `1e-8` del máximo y registra empates y residuos del simplex. |
| IH del manuscrito | El algoritmo 2 inicializa desde MS-AF, fija un plan de producción para su paso de precio, usa un ingreso ponderado por los pesos, y resuelve compras y ensamblaje con pesos fijos en el paso de operaciones. Termina por estabilización y proyecta los pesos. | La alternancia especificada utiliza el mismo ingreso desagregado y toda la física en ambos bloques. El bloque A fija gamma y el B fija la disponibilidad. El LP de entrenamiento y la verificación recaen sobre estados endógenos compatibles. |
| IH del código público | `Iter_policy` usa un maestro con cortes de costos reducidos y selectores binarios para `lambda_bar`. Alimenta el subproblema ATO con los selectores y actualiza sus features con el inventario observado en la resolución. `Iter_policy_relaxed` también pasa a binarias y conserva cortes. El código aplica parada por gap, estabilidad, tiempo o número de iteraciones según la ruta. Se observó que el índice inicial de precio se calcula por producto en un bucle y luego se reutiliza el último para todos los productos. | Los dos LP alternados son una extensión compatible con el nuevo contrato. Una réplica numérica del IH público exigiría un diagnóstico separado del maestro, del estado y de la cronología heredada. Se auditó esa ruta de forma estática. Los valores del maestro heredado y el gap impreso no forman parte de los certificados de este trabajo. |

Código inspeccionado. [Features](https://github.com/varce104/ATO_PRICING/blob/caf8ea9c991e2a98dcf46cfaf782e9dc8965e733/data/phi_features.py) · [Modelo afín](https://github.com/varce104/ATO_PRICING/blob/caf8ea9c991e2a98dcf46cfaf782e9dc8965e733/sol_approach/affine_funct_app.py) · [AF-EVAL](https://github.com/varce104/ATO_PRICING/blob/caf8ea9c991e2a98dcf46cfaf782e9dc8965e733/sol_approach/price_app_eval.py) · [IH](https://github.com/varce104/ATO_PRICING/blob/caf8ea9c991e2a98dcf46cfaf782e9dc8965e733/sol_approach/iterative_heuristic.py)

## Implementación y decisiones técnicas

- La normalización predeterminada usa divisores unitarios para epsilon, delta, lead time y disponibilidad. La API admite divisores positivos fijos y los guarda en el artefacto junto al catálogo, los coeficientes y las tolerancias. Las características se concatenan por periodo observado, en orden epsilon, delta por producto y lead time por componente. Para el piloto W, los recuentos nominales son 160 coeficientes E y 208 SD. Los coeficientes pueden quedar indeterminados en árboles pequeños. Se conserva el vector devuelto por CPLEX y se emplea directamente en el selector.
- E-LDR-V y SD-LDR-V comparten la física de MS-TREE. Cada bloque SD vuelve a verificar su incumbente, resuelve el LP con una fijación y contrasta esa fijación y el candidato con el comprobador independiente. La tolerancia absoluta de factibilidad y de fijación es `1e-7`. La mejora al final de cada vuelta se mide con tolerancia absoluta `1e-7` y, por defecto, se permiten hasta cinco vueltas. Se conserva el mayor objetivo observado entre soluciones aceptadas. El registro incluye cada candidato y su certificado condicional.
- El comprobador reconstruye llegadas, disponibilidad y beneficio por trayectoria. Usa las masas explícitas y contrasta su propagación, el simplex, el acoplamiento de cada venta con su precio, balances y pesos obtenidos desde el artefacto. Para el LP proyectado se fijan pesos a 0 y 1 con variables continuas, y se reconstruyen los precios discretos elegidos. El ledger relajado conserva ingresos por precio y omite la etiqueta de precio ejecutado.
- El selector SD acepta el estado previo propio para obtener un precio actual. La continuación con precios futuros dependientes de sus estados requiere el controlador de H3.3.5. Las tres trayectorias externas del piloto se usan para un diagnóstico del selector E.

[Código del selector](../src/ato_pricing/vector_rule.py) · [Entrenamiento](../src/ato_pricing/vector_ldr.py) · [Comprobador](../src/ato_pricing/vector_verify.py) · [Especificación](decision_rules.md)

## Pruebas y oráculos

| Caso | Esperado | Observado |
| --- | --- | --- |
| Mezcla fraccionaria | Stock 3 y demandas 4 y 2 a precios 3 y 5. Con pesos `(0,5, 0,5)` se venden 2 y 1 y se obtiene 11. El MILP discreto obtiene 10. Aplicar el empate a precio 3 da 9. | LP E 11, relajación libre 11, MS-TREE 10 y LP proyectado 9. Los LP tuvieron cero enteras y binarias. El selector leyó los coeficientes del artefacto. |
| Recepciones, costos e inclusión E en SD | Una unidad de pipeline recibida en el periodo 1, otra comprada antes de la demanda final, costo de compra 2 y holding total 1. Ingreso 10 y objetivo 7. | El replay reconstruyó disponibilidades `[1, 1, 2]`. Gamma cero reprodujo E. A y B conservaron objetivo 7, con fijaciones verificadas. |
| Llegada incierta y alteración de exportes | Una orden fraccionaria de 1,5 cuesta 3 y genera ingresos esperados 6. Alterar la disponibilidad o coeficientes debe fallar. | Objetivo 3. El comprobador detectó ambos errores con residuo 1. |
| Features, selector e inmutabilidad | Usar los prefijos observados, registrar pesos negativos, desempatar hacia el precio menor y preservar escalas y coeficientes tras la exportación. | Se rechazaron prefijos con información contemporánea. Pesos `(-1,5, 2,5)` dieron precio 5 con residuo 1,5. El artefacto JSON se reconstruyó con los mismos valores. |
| Capacidad de SD | En una prueba contrafactual del selector, la misma historia con disponibilidad 0 o 4 puede inducir distintos precios. | Precios 3 y 5 respectivamente. Los dos estados pertenecen a la prueba del selector. |
| Regresión | Repetir las 35 pruebas previas y los 13 oráculos H2. | Pasaron todas. Una copia temporal del commit base reprodujo los mismos 13 exportes H2 al excluir tiempos de reloj. Las tres pruebas del selector pasaron también con `python3 -S`. |

[Pruebas LP](../tests/test_vector_ldr.py) · [Pruebas del selector](../tests/test_vector_rule.py) · [Referencias H2](baseline_validation_report.md)

## Piloto W

La configuración de cuatro periodos usa tres componentes, dos productos, dos precios por producto y ramificación `[2,2,2,2]`. Hay 15 nodos previos, 30 posteriores y 16 hojas. La semilla de entrenamiento es 202 y la del diagnóstico externo es 404. La configuración de dos periodos reutiliza el W anterior. Dos exportaciones W de cuatro periodos coincidieron al excluir los tiempos de reloj. Los tiempos de la tabla son mediciones de pared de la llamada al solver de una ejecución.

| Modelo | Entrenamiento W T=4 | Entrenamiento W T=2 | Beneficio discreto proyectado T=4 / T=2 | Vars. / restricciones T=4 | Solver T=4 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| MS-TREE, discreto | 56,235255 | 27,456735 | — | 375 / 300 | 26,370 |
| Relajación libre | 56,602554 | 27,456735 | — | 375 / 300 | 3,236 |
| E-LDR-V | 56,602554 | 27,456735 | — | 535 / 360 | 6,411 |
| Reoptimización E tras argmax | — | — | 56,064877 / 27,385658 | 375 / 300 | 2,062 |
| SD-LDR-V, mejor incumbente alternado | 56,602554 | 27,456735 | Pendiente | A 535 / 360 · B 583 / 402 | A 4,554 · B 3,593 |
| IH del código público | Auditoría estática | Auditoría estática | — | — | — |

Todos los LP de la tabla tuvieron cero variables enteras y binarias. A y B fueron óptimos para sus fijaciones y pasaron los chequeos. En T=4 el objetivo de B quedó aproximadamente `7,1e-15` por debajo de A. La alternancia aceptó ambos candidatos dentro de tolerancia, conservó A como mejor solución por el valor numérico del objetivo y se detuvo por estancamiento tras una vuelta. El candidato B presentó una pendiente de inventario máxima en valor absoluto de 0,356633. El mejor incumbente conservó gamma cero. No se observó mejora estricta en el objetivo ni se infirió efecto causal del estado a partir de ese empate. En T=2 también se detuvo por estancamiento tras una vuelta.

Para W T=4 el ledger relajado E dio ingresos 91,635310, compras 33,408093 y holding 1,624663. Tras argmax y reoptimización dio 91,602260, 33,939052 y 1,598331. Los residuos de fijación, probabilidades y pesos reproducidos quedaron dentro de tolerancia y el mayor residuo de conciliación de objetivo de los LP W T=4 fue del orden de `1e-14`. El diagnóstico externo de E registró 15 de 24 selecciones fuera del simplex en T=4, con residuo máximo 2,893815. En T=2 fueron 6 de 12, con máximo 0,132452. Son observaciones de tres trayectorias de diagnóstico por configuración. El argmax se calculó con los pesos originales y el ensayo no registró un beneficio ejecutado fuera del árbol.

El piloto acredita el entrenamiento vectorial, la decodificación y la reoptimización de E con los precios fijados en su árbol. La comparación causal ejecutada con estados endógenos, incluida la continuación de SD, corresponde a H3.3.5. [Protocolo de evaluación](evaluation_framework.md)
