# H3.6 · Validación de REL-EVAL y REL-EVAL-RH

Base local `0e4d2a5f04846aa25313b2146149b5237743806a`. Se implementó REL-EVAL sobre el modelo multietapa v0 y se validó REL-EVAL-RH como adaptación causal. Se usaron CPLEX 22.1.1.0, DOcplex 2.31.254 y Python 3.10.12.

## Correspondencia con Vicente Arce

La sección 4.2, página 14, define REL-EVAL como el algoritmo 1 aplicado a los pesos de la relajación multietapa libre, en lugar de los pesos de una regla afín. Se conservan el argmax y la reoptimización posterior. `Relaxed_eval` en el legado resuelve `MS_linear` con selectores continuos, aplica `numpy.argmax` en el orden del catálogo por escenario y fija los selectores del modelo que devuelve para su evaluación. Se revisó el blob `0250c947c6e5e424b6782abe158628d648459e3b` del commit `caf8ea9c991e2a98dcf46cfaf782e9dc8965e733`. [Manuscrito, §4.2](../references/Manuscrito_VicenteArce.pdf#page=14) · [Código original](https://github.com/varce104/ATO_PRICING/blob/caf8ea9c991e2a98dcf46cfaf782e9dc8965e733/sol_approach/price_app_eval.py#L55)

La versión CPLEX reutiliza el constructor de la relajación libre de v0. Proyecta por producto y nodo predecisión, lo que comparte un precio entre las ramas con la misma historia observable. Aplica la tolerancia de empate existente de `1e-8` con preferencia por el menor precio. Fija las cotas de los selectores continuos a 0 y 1 y vuelve a resolver el modelo de compras, ventas, ensamblaje e inventarios. El segundo LP recalcula las operaciones bajo demanda al precio proyectado. Los dos LP contienen cero variables binarias y enteras y la formulación no usa coeficientes LDR. El comprobador reproduce en forma independiente las llegadas, los balances, el objetivo y la información disponible. Además verifica que el calendario devuelto coincida con los precios fijados. [Implementación](../src/ato_pricing/rel_eval.py) · [LP de relajación libre](../src/ato_pricing/vector_ldr.py)

## Resultados sobre árbol

Se usaron las instancias W2 y W4, ramificación binaria y semilla de entrenamiento 202. Los dos LP de cada caso terminaron óptimos, al igual que el MILP de referencia, dentro de los límites configurados de 60 s por resolución. El gap absoluto de REL-EVAL usa el óptimo verificado de la relajación libre como cota superior. El gap relativo divide por el máximo entre 1 y el valor absoluto del beneficio factible. Una relajación sin óptimo certificado puede suministrar pesos de un incumbente verificado. En ese caso el resultado mantiene los objetivos observados y deja la cota y la pérdida certificada sin valor.

| Instancia | REL-EVAL discreto | MS-TREE | Relajación libre y cota superior | Pérdida contra la cota | Gap relativo |
| --- | ---: | ---: | ---: | ---: | ---: |
| W2 | 27,385658 | 27,456735 | 27,456735 | 0,071077 | 0,260 % |
| W4 | 56,064877 | 56,235255 | 56,602554 | 0,537677 | 0,959 % |

Se verificó `Z_REL-EVAL ≤ Z_MS-TREE ≤ Z_relajación_libre` en ambos árboles, con tolerancia absoluta `1e-7`. La distancia de REL-EVAL al óptimo discreto fue 0,071077 en W2 y 0,170378 en W4. En el caso analítico de empate, la relajación elige pesos `(0,5, 0,5)` y obtiene 11. El argmax elige el precio 3 y el segundo LP obtiene 9, frente al óptimo discreto 10.

| Instancia | Variables / restricciones por LP | Tiempo de solver de la relajación | Tiempo de solver a precios fijados | Tiempo total REL-EVAL |
| --- | ---: | ---: | ---: | ---: |
| W2 | 75 / 60 | 0,0007 s | 0,0005 s | 0,244 s |
| W4 | 375 / 300 | 0,0021 s | 0,0010 s | 0,294 s |

El tiempo total incluye la carga inicial de las bibliotecas, construcción, verificación y proyección. Los JSON conservan los estados CPLEX, incumbentes, cotas, balances y tiempos de cada LP. [W2](../results/h3_6/rel_eval_w2.json) · [W4](../results/h3_6/rel_eval_w4.json)

## Adaptación causal

Antes del evento, REL-EVAL-RH genera el árbol del horizonte restante a partir del estado propio, la historia observada y la semilla indexada de planificación. Ejecuta solamente el precio y pedido de la raíz del LP a precios fijados. Después del evento reconstruye el árbol condicionando la raíz al shock observado. Fija el precio y pedido irrevocables en ambos LP, aplica el redondeo a los nodos futuros y ejecuta el ensamblaje de la raíz. La posdecisión terminal resuelve solo el LP operativo, pues ya no hay precios futuros.

Si se obtiene un precio proyectado pero no un pedido verificable, se conserva ese precio con pedido cero. Si tampoco hay precio proyectado, se usa el menor del catálogo y pedido cero. En posdecisión, un fallo conserva precio y pedido y ejecuta ensamblaje cero. Los pedidos siguen llegando conforme a lo anunciado. Los intentos, las causas de respaldo y los tiempos se guardan por separado. El presupuesto online del piloto fue 2 s por LP y 6 s por decisión. La planificación y generación de ventanas son las mismas que usa MS-RH.

| Instancia | Política | Beneficio medio ejecutado | LP o MILP en las tres trayectorias | Tiempo online medio | Respaldos |
| --- | --- | ---: | ---: | ---: | ---: |
| W2 | REL-EVAL-RH | 33,004858 | 21 | 0,061 s | 0 |
| W2 | MS-RH | 33,330788 | 12 | 0,039 s | 0 |
| W4 | REL-EVAL-RH | 47,034923 | 45 | 0,171 s | 0 |
| W4 | MS-RH | 47,911829 | 24 | 0,153 s | 0 |

Las 12 trayectorias primarias pasaron la verificación independiente. Cada política compartió el panel de tres shocks por horizonte con la otra política y generó su propia demanda, compras, ventas y estados. Una repetición desde los manifiestos reprodujo las 12 trayectorias. Los beneficios de este panel verifican la integración. [Manifiesto W2](../results/h3_6/runs/W2-s202-e770db698f6e1d4f/manifest.json) · [Test W2](../results/h3_6/runs/W2-s202-e770db698f6e1d4f/test.json.gz) · [Manifiesto W4](../results/h3_6/runs/W4-s202-ecf42afbd8cea772/manifest.json) · [Test W4](../results/h3_6/runs/W4-s202-ecf42afbd8cea772/test.json.gz)

## Reproducción y regresiones

REL-EVAL-RH se habilita añadiendo su nombre a `policies` en una configuración de H3.5. Su manifiesto carece de ajuste de coeficientes y de selección mediante validación. Los dos LP se contabilizan online. La configuración predeterminada de H3.5 conserva sus nueve políticas. Los archivos históricos se preservaron. El código de evaluación extendido tiene una huella diferente y genera nuevos identificadores de evaluación.

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 tests/fixtures.py > /tmp/ato-h36-h2.json
mkdir -p results/h3_6
PYTHONPATH=src python3 examples/rel_eval.py --config configs/minimal.json > results/h3_6/rel_eval_w2.json
PYTHONPATH=src python3 examples/rel_eval.py --config configs/vector_ldr_w.json > results/h3_6/rel_eval_w4.json
PYTHONPATH=src python3 examples/h35_pipeline.py --config configs/h3_6.json --results results/h3_6 --resume
PYTHONPATH=src python3 examples/h35_pipeline.py --config configs/h3_6.json --results results/h3_6 --evaluate-only --replay-name verified-replay
```

Pasaron las 81 pruebas previas y ocho nuevas, y se reprodujeron los 13 óptimos de H2. Las nuevas pruebas cubren argmax por nodo, empate, reoptimización, cero enteras, orden de cotas, adaptación al shock observado, compromisos irrevocables, respaldo ante error de solver y reproducción desde un manifiesto del pipeline en W2 y W4. [Pruebas](../tests/test_rel_eval.py) · [Configuración de integración](../configs/h3_6.json)
