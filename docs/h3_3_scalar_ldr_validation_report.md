# Validación H3.3.3 de E-LDR-S

21 de diciembre de 2026 · ATO-Pricing v0.

Se validaron E-LDR-S-QP, E-LDR-S-AO, E-LDR-S-LB y E-LDR-S-UB con CPLEX local. Pasaron 46 pruebas, incluidas las 41 previas, y se reprodujeron los 13 óptimos de H2. Se conservó el trabajo vectorial que ya estaba en el checkout.

## Reproducción

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 tests/fixtures.py > /tmp/ato-pricing-scalar-h2.json
PYTHONPATH=src python3 examples/scalar_ldr.py --config configs/minimal.json > /tmp/ato-pricing-scalar-w2.json
PYTHONPATH=src python3 examples/scalar_ldr.py --config configs/vector_ldr_w.json > /tmp/ato-pricing-scalar-w4.json
```

Entorno efectivo con CPython 3.10.12, DOcplex 2.31.254 y CPLEX API y runtime 22.1.1.0. Se usaron un hilo, semilla CPLEX 13, límite de 60 s por resolución, tolerancia de factibilidad `1e-8` y gaps relativo y absoluto configurados en cero para la búsqueda global. El replay tiene tolerancias absolutas de factibilidad y objetivo de `1e-7` y tolerancia relativa de objetivo de `1e-9`. Persistieron las advertencias informativas de pandas sobre versiones de `numexpr` y `bottleneck`. Los tiempos registrados corresponden a esta máquina. [Ejemplo](../examples/scalar_ldr.py) · [Pruebas](../tests/test_scalar_ldr.py)

## Implementación y garantías

- Cada precio previo es una variable continua acotada por los extremos de su catálogo. Un intercepto y una pendiente por característica, producto y periodo generan sus valores en todos los nodos previos correspondientes. Las características reutilizan `FeatureScales` de E-LDR-V, con la historia observada completa y divisores unitarios en los experimentos. Pedido, ventas, inventario, recepciones y cargos usan la física compartida de MS-TREE. [Regla y decodificación](../src/ato_pricing/scalar_rule.py) · [Modelo compartido](../src/ato_pricing/baseline.py)
- La elegibilidad del QP global y de los QP convexos se comprueba analíticamente evaluando la demanda bruta al precio máximo en cada par producto y nodo. Su pendiente es negativa, por lo que este extremo da el mínimo. Una demanda bruta negativa hace inaplicable la formulación al intervalo completo. Se registra el nodo, producto, precio y valor mínimo. [Modelos escalares](../src/ato_pricing/scalar_ldr.py)
- El QP global maximiza ingresos `p × y` con `optimalitytarget=3`. En el runtime local, CPLEX cambia internamente al backend MIQP para la búsqueda global. El código 101 se interpreta junto con ese backend y con el objetivo global solicitado. El modelo de entrada tiene cero variables enteras y binarias y cero restricciones cuadráticas. Los QP convexos usan `optimalitytarget=1` y devolvieron código 1. Para un LP o QP convexo óptimo el informe registra el propio objetivo como cota certificada por el estado óptimo. Para el QP global se conservan la mejor cota y el gap de búsqueda devueltos por CPLEX. [Optimización QP en CPLEX 22.1.1](https://www.ibm.com/docs/en/icos/22.1.1?topic=qp-optimizing-qps)
- En AO, el bloque operacional usa el recorte exacto. El bloque de precios conserva pedidos, inventarios y ventas. Impone la restricción de demanda bruta para cada venta exportada estrictamente positiva. Una venta cero omite esa restricción. La identidad de las decisiones fijadas y el beneficio se vuelven a verificar tras cada bloque. Se aceptan candidatos factibles con retroceso de hasta `1e-7` y se conserva el mayor beneficio observado. Por defecto se ejecutan hasta 12 vueltas por inicio, con parada si la mejora en una vuelta completa es como máximo `1e-7`. Las tres reglas constantes iniciales son precio mínimo, punto medio del intervalo y máximo. La selección usa el beneficio en el árbol de entrenamiento. [Alternancia](../src/ato_pricing/scalar_ldr.py)
- Los QP convexos usan la identidad `p × y = A × p − B × p² − p × u`. El comprobador reconstruye `u`, ambas desigualdades puntuales, los ingresos reales `p × y` y el objetivo ponderado de la aproximación. El beneficio real de una solución factible puede mejorar la cota inferior. El valor objetivo de UB se reporta como cota superior. [Comprobador escalar](../src/ato_pricing/scalar_verify.py) · [Especificación matemática](decision_rules.md)
- El selector evalúa la regla exportada, satura en los extremos y resuelve un empate en el punto medio con el precio menor. El LP posterior usa los precios proyectados con compras y ventas adaptativas. Se registran precio latente, precio elegido, distancia y diferencia firmada de beneficio respecto de la solución continua. [Selector](../src/ato_pricing/scalar_rule.py)

## Casos analíticos

| Caso | Esperado | Observado |
| --- | --- | --- |
| A · Precio interior | Con demanda `100−2p` y stock suficiente, precio 25, ventas 50 y beneficio 1250. | QP global, LB y UB dieron los valores esperados dentro de tolerancia. Las tres soluciones reales dieron 1250. |
| B · Stock 30 | Precio 35, ventas 30 y beneficio 1050. El QP-UB maximiza la aproximación en precio 30, con valor 1100 y beneficio real 900. | QP global 1050, LB aproximado 1049,999998 y UB aproximado 1099,999998. Los beneficios reales de LB y UB fueron aproximadamente 1050 y 900, respectivamente. AO alcanzó 1050 desde el mínimo y el punto medio, y 800 desde el máximo. Los bloques aceptados conservaron factibilidad y beneficio dentro de tolerancia. |
| C · Recorte | Para `a=5`, `b=1` y catálogo `{2,8}`, la demanda bruta al máximo es −3. A ese precio la demanda efectiva es cero. | QP, LB y UB rechazaron el intervalo antes de construir el problema. El LP operacional desde precio 8 vendió cero. La alternancia dio 6 desde precio 2 y el comprobador usó demanda recortada. |
| D · Proyección | Proyectar precios 2, 25, 30 y 51 sobre `{10,40}` da 10, 10, 40 y 40. | Las cuatro selecciones coincidieron. En A, proyectar el precio latente 25 de LB a 10 dio beneficio discreto 800. Se reprodujo el mismo selector tras serializar coeficientes y escalas. |
| Regresiones | Preservar 41 pruebas y 13 oráculos H2. | Pasaron todas las pruebas anteriores. Las cinco pruebas nuevas abarcan también causalidad de las características y detección de alteraciones en las ventas perdidas exportadas. |

[Casos E-LDR-S](../tests/test_scalar_ldr.py) · [Oráculos H2](baseline_validation_report.md)

## Experimento W con los árboles originales

Se reutilizaron las configuraciones W de dos y cuatro periodos, los árboles con ramificación binaria y la semilla de entrenamiento 202. Dentro de cada ejecución, el ejemplo contrastó la igualdad exacta del árbol escalar con el vectorial. La mínima demanda bruta fue **1,455708** en W2 y **0,773191** en W4. Los QP fueron aplicables a ambas instancias y C probó el rechazo de dominio.

### Referencias discretas y vectoriales

Los objetivos de los LP vectoriales representan ingresos con ventas desagregadas y pesos. Los objetivos escalares de la tabla siguiente representan ingresos a un precio continuo por nodo o una aproximación de esos ingresos. El óptimo discreto pertenece a su propio catálogo.

| Modelo | Entrenamiento W2 | Entrenamiento W4 | Proyección W2 / W4 | Coeficientes W2 / W4 | Vars. / restricciones W2 y W4 | Solver W2 / W4 (ms) |
| --- | ---: | ---: | ---: | ---: | --- | ---: |
| MS-TREE · MILP | 27,456735 | 56,235255 | — | 0 / 0 | 75/60 · 375/300 | 2,61 / 22,14 |
| Relajación vectorial libre · LP | 27,456735 | 56,602554 | — | 0 / 0 | 75/60 · 375/300 | 0,66 / 1,67 |
| E-LDR-V · LP | 27,456735 | 56,602554 | 27,385658 / 56,064877 | 32 / 160 | 107/72 · 535/360 | 0,70 / 2,57 |
| SD-LDR-V · LP alternados | 27,456735 | 56,602554 | Pendiente | 56 / 208 | 131/78 · 535/360, para los bloques que produjeron el mejor valor | 1,67 / 6,91 |

MS-TREE usó 12 binarias en W2 y 60 en W4. Las otras referencias usaron cero enteras y binarias. SD-LDR-V completó una vuelta en ambos casos. Su tiempo de solver suma inicialización y bloques. [Validación vectorial](h3_3_vector_ldr_validation_report.md)

### Entrenamiento escalar y proyección

| Instancia | Método | Objetivo entrenado | Beneficio real continuo | Beneficio proyectado | Vars. / restricciones | Tiempo de llamada (ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| W2 | QP global | 27,456735 | 27,456735 | 27,456735 | 61 / 36 | 12,60 |
| W2 | AO · LP alternados | 27,456735 | 27,456735 | 27,456735 | 39 / 18 | 1,20 |
| W2 | LB · QP convexo | 27,456735 | 27,456735 | 27,456735 | 73 / 36 | 1,54 |
| W2 | UB · QP convexo | 33,229206 | 25,666833 | 27,456735 | 73 / 36 | 1,62 |
| W4 | QP global | 58,673999 | 58,673999 | 55,487872 | 305 / 180 | 60 036,42 |
| W4 | AO · LP alternados | 56,568624 | 56,568624 | 54,541220 | 195 / 90 | 1,58 |
| W4 | LB · QP convexo | 58,611376 | 58,635564 | 55,126453 | 365 / 180 | 2,49 |
| W4 | UB · QP convexo | 64,442597 | 57,446813 | 55,231415 | 365 / 180 | 2,36 |

Todas las filas escalares tienen cero variables enteras y binarias. Los recuentos nominales de la regla son 16 en W2 y 80 en W4. En AO, dimensiones y tiempo de llamada corresponden al bloque que entregó el mejor incumbente. Cada bloque tiene su propio registro en JSON. La proyección de UB en W2 elevó el beneficio real de 25,666833 a 27,456735.

### Inicializaciones AO y cotas

| Instancia | Inicio | Beneficio inicial | Mejor beneficio | Vueltas | Tiempo total (ms) |
| --- | --- | ---: | ---: | ---: | ---: |
| W2 | Mínimo | 17,900000 | 25,503318 | 2 | 52,71 |
| W2 | Punto medio | 22,650000 | 26,393918 | 2 | 42,93 |
| W2 | Máximo | 27,456735 | 27,456735 | 1 | 28,72 |
| W4 | Mínimo | 42,900167 | 51,252047 | 2 | 96,07 |
| W4 | Punto medio | 53,575121 | 56,568624 | 2 | 86,45 |
| W4 | Máximo | 55,135540 | 55,135540 | 1 | 47,21 |

Todas las vueltas terminaron por estancamiento. La certificación de un bloque LP se refiere a sus decisiones fijadas. Los casos A y B y W2 confirmaron el orden entre LB, el óptimo global y UB dentro de tolerancia.

En W4, CPLEX devolvió estado 107 con un incumbente verificado de **58,673999**, mejor cota **63,408744** y gap relativo **8,0696 %**. El intervalo observado para el óptimo continuo queda entre esas cifras, con brecha absoluta **4,734745**. La cota convexa superior fue **64,442597**, a **5,768598** del mejor beneficio factible. En W2, CPLEX devolvió estado 101 y cerró el gap en **27,456735**. La cota convexa superior de W2 quedó a **5,772471** del óptimo certificado.

## Alcance

La operación con precios proyectados se evaluó dentro de los árboles configurados. Quedan para hitos posteriores la regla escalar con estado, el controlador integrado y la evaluación estadística fuera de muestra. [Plan de investigación](research_plan.md) · [Protocolo de evaluación](evaluation_framework.md)
