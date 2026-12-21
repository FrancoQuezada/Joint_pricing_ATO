# Validación H3.3.5 de las cuatro LDR causales

21 de diciembre de 2026 · ATO-Pricing v0 · CPLEX 22.1.1.0, DOcplex 2.31.254 y Python 3.10.12.

Se integraron E-LDR-V, SD-LDR-V, E-LDR-S y SD-LDR-S con el simulador causal. Pasaron 56 pruebas, incluidas las 50 previas, y se reprodujeron los 13 óptimos de H2. El comprobador independiente aprobó las 48 ejecuciones del piloto W2/W4, incluidas las variantes diagnósticas. SD-LDR-S encontró tres ciclos con RH-ITER y ejecutó las acciones del último plan factible, con el precio de la regla congelada. [Controlador](../src/ato_pricing/ldr_rh.py) · [Pruebas](../tests/test_ldr_rh.py) · [Oráculos H2](baseline_validation_report.md)

## Contrato y verificación

- El simulador recibe los pedidos en `τ+L` y calcula la disponibilidad antes de decidir. La regla recibe el inventario propio disponible y los shocks anteriores. Antes de la revelación se fija el precio y se optimiza el pedido. Después de la revelación, el árbol condiciona el evento de la raíz al shock observado y fija tanto precio como pedido al optimizar el ensamblaje. Cada ventana usa todo el horizonte económico restante. Los nodos evalúan los coeficientes del periodo absoluto sobre el prefijo observado concatenado con su historia de planificación.
- E-LDR-V aplica argmax y E-LDR-S elige el precio de catálogo más próximo. Los empates usan el menor precio dentro de las tolerancias congeladas de los selectores. Se fijan todos los precios antes de resolver el LP. El objetivo aplica la demanda recortada a cada precio fijado y cobra compras al ordenar y mantenimiento al cierre. Los LP E y RH-ITER tuvieron cero variables enteras y binarias.
- RH-ITER inicializa los precios futuros usando la disponibilidad real actual como estimación común. El primer LP obtiene un plan operacional factible de referencia cuando hay un incumbente verificable. A partir de cada plan, el comprobador reconstruye disponibilidades y se vuelve a aplicar el selector a todos los nodos futuros. La consistencia exige igualdad exacta de las etiquetas de precio en cada nodo, con las tolerancias propias de cada selector para los empates. Si el vector de precios inducido ya se usó y difiere del actual, se registra un ciclo. El precio raíz se mantiene fijo durante todo el procedimiento.
- RH-ITER usa hasta cuatro LP por decisión. Cada resolución tiene hasta dos segundos de CPLEX, acotados por el saldo al iniciar el intento de un presupuesto de seis segundos de reloj por decisión LDR. La construcción y la comprobación pueden añadir una latencia después de iniciar el último intento. Se usó un hilo, semilla CPLEX 13, tolerancia de factibilidad de CPLEX `1e-8` y tolerancia de verificación y fijaciones `1e-7`. Un incumbente que pasa los chequeos puede suministrar una acción aunque el solver termine por límite. Ante inconsistencia, ciclo, límite o fallo se conserva la última acción del plan fijo verificado. Si falta un plan utilizable, se pide cero en predecisión o se ensambla cero en posdecisión. Los pedidos irrevocables siguen en el pipeline y se facturan una vez.
- RH-REL vectorial permite pesos futuros afines en la disponibilidad endógena dentro del simplex del LP. RH-REL escalar usa un QP continuo con objetivo precio por ventas, restricciones lineales y `optimalitytarget=3`. Exige demanda bruta futura no negativa en todo el intervalo de precios. En ambos casos la raíz sigue discreta y la demanda raíz se recorta según v0. Si la continuación es inaplicable o CPLEX no devuelve un incumbente verificado, se intenta RH-ITER dentro del mismo presupuesto. En el último periodo se usa el LP de precio fijo.
- El comprobador de ejecución reproduce el libro físico y contable desde shocks y acciones, y recalcula el precio LDR con el inventario previo reconstruido. El residuo máximo entre las 48 ejecuciones fue `1,78e-15`. Las pruebas cubren cambios en shocks contemporáneos y futuros, coeficientes congelados, historias absolutas, estados distintos con shocks comunes, gamma cero, ciclos, agotamiento del presupuesto, la conservación de un pedido ante un fallo simulado y el rechazo de un precio que no corresponde a la regla. [Información](information_structure.md) · [Reglas](decision_rules.md) · [Evaluación](evaluation_framework.md)

## Entrenamiento y panel

Se reutilizaron los ajustes de los árboles W de 4 y 16 hojas generados con semilla de entrenamiento 202. Cada archivo se contrastó con la configuración completa y el árbol regenerado. Cada candidato considerado se verifica con sus decisiones, estados y objetivo de entrenamiento. Se eligió el mayor objetivo verificable de cada familia y, para SD, se prefirió el primer candidato con pendiente de inventario activa entre los empatados dentro de `1e-7`. Así se ejercitó una dependencia de estado sin requerir una mejora de entrenamiento. La semilla de validación 303 quedó reservada, pues este piloto eligió por entrenamiento. Se congelaron coeficientes, escalas y selectores antes de generar los paneles.

El panel de tres trayectorias por horizonte se genera con `indexed_seed(404, "causal-ldr", T)`, separado del diagnóstico anterior. Cada trayectoria comparte shocks entre las ocho políticas. Para la planificación se usa `indexed_seed(505, "trajectory", T, i)`, con `i` empezando en 1, y luego `indexed_seed(semilla_trayectoria, t, fase)`. Las políticas reciben la semilla de planificación y su estado observado. TS-COMMIT resuelve online solo en la fase posterior porque ya comprometió precios y pedidos. La semilla de instancia 101 figura en la configuración.

| Política | Candidato W2 / W4 | Objetivo entrenado W2 / W4 | Entrenamiento W2 / W4 (s) |
| --- | --- | ---: | ---: |
| MS-RH | Sin ajuste previo | — | 0 / 0 |
| TS-COMMIT | Compromiso de catálogo | 27,456735 / 53,723869 | 0,251 / 0,308 |
| E-LDR-V | LP relajado vectorial | 27,456735 / 56,602554 | 0,012 / 0,048 |
| SD-LDR-V | Primer bloque B con gamma activo | 27,456735 / 56,602554 | 0,038 / 0,106 |
| E-LDR-S | AO / precios E con operaciones reoptimizadas | 27,456735 / 58,675407 | 0,468 / 60,597 |
| SD-LDR-S | AO-LP iniciado con E y gamma cero | 27,456735 / 58,675407 | 0,556 / 4,804 |

Los tiempos de entrenamiento contabilizan los ajustes de candidatos considerados. Las familias comparten algunos bloques y las cifras individuales se solapan. Los objetivos de entrenamiento corresponden al árbol y dominio indicados. Cada objetivo de planificación corresponde a su ventana condicional y, para RH-ITER, al vector de precios fijado en ese intento. El beneficio ejecutado suma ingresos, compras y mantenimiento a partir de las acciones efectivamente ejecutadas. [Entrenamiento vectorial](h3_3_vector_ldr_validation_report.md) · [Entrenamiento escalar](h3_3_scalar_ldr_validation_report.md) · [Entrenamiento SD escalar](h3_3_sd_scalar_ldr_validation_report.md)

## Comparación principal

Beneficio y tiempo online medios por trayectoria. La tasa de servicio usa ventas totales sobre demanda total de los tres recorridos. Las resoluciones y eventos son conteos del panel. Para RH-ITER cada LP lanzado con precios fijados cuenta como una iteración, incluida la resolución inicial.

| Caso | Política | Beneficio | Servicio | Online (s) | Resoluciones | Consistencia SD | Ciclos | Respaldos |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| W2 | MS-RH | 21,998662 | 60,77 % | 0,042 | 12 | — | 0 | 0 |
| W2 | TS-COMMIT | 22,288568 | 59,26 % | 0,019 | 6 | — | 0 | 0 |
| W2 | E-LDR-V | 25,312122 | 57,22 % | 0,030 | 12 | — | 0 | 0 |
| W2 | SD-LDR-V | 25,312122 | 57,22 % | 0,040 | 14 | 12/12 | 0 | 0 |
| W2 | E-LDR-S | 25,312122 | 62,15 % | 0,031 | 12 | — | 0 | 0 |
| W2 | SD-LDR-S | 19,523086 | 37,87 % | 0,052 | 19 | 10/12 | 2 | 2 |
| W4 | MS-RH | 41,070715 | 80,49 % | 0,153 | 24 | — | 0 | 0 |
| W4 | TS-COMMIT | 43,903131 | 79,60 % | 0,045 | 12 | — | 0 | 0 |
| W4 | E-LDR-V | 40,656987 | 76,43 % | 0,098 | 24 | — | 0 | 0 |
| W4 | SD-LDR-V | 35,619313 | 70,37 % | 0,095 | 27 | 24/24 | 0 | 0 |
| W4 | E-LDR-S | 40,139204 | 73,93 % | 0,074 | 24 | — | 0 | 0 |
| W4 | SD-LDR-S | 37,547798 | 66,78 % | 0,104 | 28 | 23/24 | 1 | 1 |

Los tres ciclos de SD-LDR-S aparecieron en la primera predecisión, en las trayectorias 2 y 3 de W2 y en la trayectoria 2 de W4. Supusieron el 16,7 % y el 4,2 % de sus decisiones de planificación, respectivamente. Cada LP individual de RH-ITER fue óptimo para sus precios fijados, incluidos los LP que produjeron un ciclo. Se necesitaron 2 y 3 LP adicionales para SD-LDR-V y 7 y 4 para SD-LDR-S respecto de sus E correspondientes. Estos conteos dependen del panel, los coeficientes y los árboles.

En las predecisiones reales, E-LDR-V y SD-LDR-V dieron pesos fuera del simplex en 6/12 y 6/12 selecciones de producto en W2, y en 14/24 y 17/24 en W4. E-LDR-S y SD-LDR-S dieron latentes fuera del intervalo en 6/12 selecciones cada una en W2 y en 12/24 cada una en W4. En todas ellas el precio aplicado perteneció al catálogo.

| Diferencia de beneficio | W2 por trayectoria | Media W2 | W4 por trayectoria | Media W4 |
| --- | --- | ---: | --- | ---: |
| SD-LDR-V − E-LDR-V | 0 / 0 / 0 | 0 | −1,693 / −15,016 / +1,595 | −5,038 |
| SD-LDR-S − E-LDR-S | −7,102 / −6,247 / −4,018 | −5,789 | −8,382 / +13,376 / −12,768 | −2,591 |
| E-LDR-S − E-LDR-V | 0 / 0 / 0 | 0 | −1,192 / −15,666 / +15,304 | −0,518 |
| SD-LDR-S − SD-LDR-V | −7,102 / −6,247 / −4,018 | −5,789 | −7,881 / +12,726 / +0,941 | +1,928 |

Las diferencias describen estas tres trayectorias por instancia. El estudio estadístico de H4 sigue pendiente.

## Diagnóstico RH-REL

| Caso | Regla | Beneficio medio | Online medio (s) | Resoluciones | Continuaciones relajadas usadas | Respaldos |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| W2 | SD-LDR-V | 25,085475 | 0,044 | 15 | 4/6 | 2 |
| W2 | SD-LDR-S | 25,746698 | 0,130 | 13 | 5/6 | 1 |
| W4 | SD-LDR-V | 35,619313 | 0,182 | 45 | 0/18 | 18 |
| W4 | SD-LDR-S | 37,547798 | 0,170 | 45 | 1/18 | 17 |

La fracción cuenta ventanas con futuro. Los intentos relajados que activaron respaldo devolvieron infactibilidad en este panel. En W4 los 18 respaldos vectoriales reproducen RH-ITER. El QP escalar usado en una ventana de W4 dio el mismo beneficio ejecutado que RH-ITER en ese panel. CPLEX empleó su motor MIQP internamente para el QP global, con cero variables enteras de entrada. Los resultados incluyen estados, incumbentes, cotas y gaps cuando están disponibles.

## Reproducción

Desde la raíz del repositorio, con el intérprete que tiene CPLEX y DOcplex accesibles.

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 tests/fixtures.py > /tmp/ato-pricing-causal-ldr-h2.json

for t in 2 4; do
  config=configs/minimal.json
  if [ "$t" = 4 ]; then config=configs/vector_ldr_w.json; fi
  PYTHONPATH=src python3 examples/vector_ldr.py --config "$config" > "/tmp/ato-pricing-vector-w$t.json"
  PYTHONPATH=src python3 examples/scalar_ldr.py --config "$config" > "/tmp/ato-pricing-scalar-w$t.json"
  PYTHONPATH=src python3 examples/sd_scalar_ldr.py --config "$config" \
    --reference "/tmp/ato-pricing-scalar-w$t.json" > "/tmp/ato-pricing-sd-scalar-w$t.json"
  PYTHONPATH=src python3 examples/causal_ldr.py --config "$config" \
    --vector-archive "/tmp/ato-pricing-vector-w$t.json" \
    --scalar-archive "/tmp/ato-pricing-scalar-w$t.json" \
    --sd-archive "/tmp/ato-pricing-sd-scalar-w$t.json" > "/tmp/ato-pricing-causal-ldr-w$t.json"
done
```

El ejemplo admite entrenar e inmediatamente evaluar al omitir los tres archivos y permite omitir RH-REL con `--skip-rel`. Se comprobó también la ejecución desde cero de ambos horizontes. En W4, el reentrenamiento con límite de reloj produjo otro incumbente escalar, con valor de 58,638314 tras reoptimizar operaciones, y cambió las diferencias pareadas. Con los mismos ajustes archivados se reprodujeron las decisiones, los beneficios y los estados del solver al excluir tiempos de reloj.

Los JSON incluyen los SHA-256 de los archivos usados, los certificados de los ajustes seleccionados, las reglas congeladas, los shocks, los precios y estados por periodo, ingresos, compras, mantenimiento, demanda, ventas, ventas perdidas, inventario medio y final, pipeline y verificaciones. La exportación de los 13 óptimos de H2 coincidió con H3.3.4 al omitir los tiempos de reloj. [Ejemplo](../examples/causal_ldr.py) · [Resultados W2](../results/h3_3_causal_ldr_w2.json) · [Resultados W4](../results/h3_3_causal_ldr_w4.json)
