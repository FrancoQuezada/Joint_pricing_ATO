# Validación H3.3.4 de SD-LDR-S

21 de diciembre de 2026 · ATO-Pricing v0.

Se validaron SD-LDR-S-AO-LP, AO-QP y AO-CVX con CPLEX local. Pasaron 50 pruebas, incluidas las 46 anteriores. La exportación de los 13 casos de H2 coincidió con la previa al excluir tiempos de reloj. El caso analítico confirmó que permitir movimientos conjuntos de precio e inventario puede mejorar el bloque operacional. En los dos árboles W, ninguna variante mejoró materialmente su solución inicial E-LDR-S.

## Reproducción

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 tests/fixtures.py > /tmp/ato-pricing-sd-scalar-h2.json
PYTHONPATH=src python3 examples/scalar_ldr.py --config configs/minimal.json > /tmp/ato-pricing-scalar-w2.json
PYTHONPATH=src python3 examples/scalar_ldr.py --config configs/vector_ldr_w.json > /tmp/ato-pricing-scalar-w4.json
PYTHONPATH=src python3 examples/sd_scalar_ldr.py --config configs/minimal.json --reference /tmp/ato-pricing-scalar-w2.json > /tmp/ato-pricing-sd-scalar-w2.json
PYTHONPATH=src python3 examples/sd_scalar_ldr.py --config configs/vector_ldr_w.json --reference /tmp/ato-pricing-scalar-w4.json > /tmp/ato-pricing-sd-scalar-w4.json
```

El ejemplo admite ejecutar las referencias en el mismo comando al omitir `--reference`. Si se carga un resultado anterior, comprueba la igualdad exacta de configuración, historias y probabilidades. Los tiempos se midieron con Python 3.10.12, DOcplex 2.31.254 y CPLEX 22.1.1.0, un hilo y semilla CPLEX 13. El presupuesto SD es de tres vueltas por método e inicio y dos segundos de reloj por subproblema, incluidos los LP de recuperación. El QP exógeno de referencia conserva su presupuesto anterior de 60 s. Una nueva ejecución limitada por reloj puede obtener otra cota o incumbente. [Ejecutable](../examples/sd_scalar_ldr.py) · [Informe de E-LDR-S](h3_3_scalar_ldr_validation_report.md)

## Modelo, alternancia y validación conjunta

La regla mantiene un precio explícito por producto y nodo. Usa los mismos prefijos de shocks y divisores que E-LDR-S, y añade el inventario propio disponible tras las recepciones, dividido por sus escalas congeladas. La física común sigue cobrando compras al ordenar y holding sobre el inventario final. Los términos bilineales del problema conjunto son precio por ventas en el objetivo y gamma por disponibilidad en la regla.

| Variante | Bloque operacional | Actualización de coeficientes |
| --- | --- | --- |
| AO-LP | Fija coeficientes y precios. Los balances mantienen la disponibilidad como expresión endógena y la igualdad de la regla restringe su evolución. Calcula la demanda recortada exacta al precio fijado. | LP con pedidos, ventas e inventarios fijados y con disponibilidad reconstruida. Las ventas positivas imponen la cota de demanda bruta al precio y las ventas cero admiten el recorte. |
| AO-QP | Fija coeficientes. El precio y la disponibilidad pueden cambiar al resolver el QP no convexo con objetivo real. Usa `optimalitytarget=3` y exige demanda bruta no negativa en todo el intervalo. | El mismo LP. Los incumbentes de una resolución limitada se verifican y comparan con el incumbente previo. |
| AO-CVX | Fija coeficientes y resuelve los QP convexos LB y UB con `optimalitytarget=1`. Requiere el mismo dominio de demanda bruta no negativa. Reevalúa ambos candidatos con el ingreso real. | El mismo LP. En el bloque operacional se conserva la solución previa si la mejora real del candidato se encuentra dentro de `1e-7`. |

Los modelos de entrada usan cero enteras, binarias y restricciones cuadráticas. El QP global continuo activa internamente la búsqueda MIQP de CPLEX. Cada cota de un bloque corresponde a su regla fijada. El estado y el gap de un bloque se guardan aunque se retenga el incumbente previo. El comprobador recalcula los balances, disponibilidad y beneficio por trayectoria, reproduce los precios desde las características y los estados reconstruidos, y comprueba la identidad de ventas perdidas cuando corresponde. La tolerancia absoluta de factibilidad y de fijaciones es `1e-7`. Se acepta un retroceso del LP de actualización de hasta `1e-7` por redondeo, aunque se guarda el mayor beneficio observado junto a sus propios coeficientes, precios y operaciones. La vuelta termina por estancamiento si su mejora real no supera `1e-7`. [Entrenamiento](../src/ato_pricing/sd_scalar_ldr.py) · [Modelo escalar compartido](../src/ato_pricing/scalar_ldr.py) · [Comprobador independiente](../src/ato_pricing/scalar_verify.py)

### Inicialización y selección de precios

Se seleccionó como referencia el mayor beneficio real verificado de los resultados E cargados y se reoptimizaron las operaciones a sus precios antes de introducir gamma cero. Las dos recuperaciones adicionales fijan los pedidos, ventas e inventarios de esa referencia. Fijan gamma a −0,05 en un caso y a valores uniformes reproducibles entre −0,05 y 0,05 en el otro, con semilla 317. Los ajustes libres de interceptos y pendientes exógenas buscan precios factibles y maximizan el beneficio con esas operaciones. Los coeficientes de estado son libres en las actualizaciones posteriores. Si la recuperación falla, el inicio se registra y se excluye.

La regla exportada admite evaluar un único estado previo observado y aplicar el selector escalar de precio más cercano. El criterio de empate es el menor precio. La prueba contrafactual del selector mantiene los shocks anteriores fijos. La continuación con precios futuros dependientes de sus estados pertenece al controlador de H3.3.5. [Regla y exportación](../src/ato_pricing/scalar_rule.py) · [Protocolo de evaluación](evaluation_framework.md)

## Pruebas matemáticas y computacionales

- **Submodelo con evolución conjunta.** Con costo unitario 1 y lead time 1, todo el stock vendido en el segundo periodo procede del pedido del primero. La regla fija equivale a precio `8−B`, con demanda `10−p`. Al partir de precio 7 y disponibilidad 1, AO-LP mantiene la disponibilidad en 1 y logra beneficio operacional 6. Con el mismo gamma, AO-QP elige disponibilidad 3,5 y precio 4,5 y logra 12,25, el máximo de `7B−B²` sobre el intervalo factible. LB y UB producen candidatos de disponibilidad 2,5 y beneficio real 11,25. Tras el LP de actualización, los mejores valores de la vuelta son 7, 19,25 y 16,25 respectivamente. La comparación aísla el movimiento permitido por el bloque operacional para esa inicialización.
- **Capacidad representacional.** Con la misma historia y la misma regla exportada, cambiar el inventario disponible de 1 a 4 cambia el latente de 7 a 4 y la selección discreta de 8 a 2. La escala de inventario se fijó en 2 en esta prueba. Alterar gamma o el precio exportado activa el control de coherencia. La observación contemporánea se rechaza como característica.
- **Inclusión, recorte y recuperación.** El caso de precio exógeno con gamma cero reproduce precios, operaciones y beneficio. Los dos QP registran inaplicabilidad en una instancia con recorte activo, donde AO-LP conserva una solución válida. Una recuperación deliberadamente infactible con operaciones fijadas devolvió código 3 y quedó fuera de la alternancia.
- **Límites de tiempo.** Se inyectaron estados 107 y 108 sobre la prueba analítica para comprobar las dos rutas, con incumbente utilizable y sin incumbente. El algoritmo retuvo el candidato verificado que mejoraba el beneficio o la solución anterior, respectivamente. W4 aportó además dos límites de tiempo reales.
- **Regresiones.** Pasaron las 46 pruebas anteriores, las cuatro nuevas y el selector SD con `python3 -S`. Todos los modelos escalares de prueba mantuvieron dominios continuos. El mayor residuo de reproducción de precios observado en los bloques W fue inferior a `2e-10`.

[Pruebas SD-LDR-S](../tests/test_sd_scalar_ldr.py) · [Oráculos H2](baseline_validation_report.md)

## Resultados W

Se reutilizaron los árboles de dos y cuatro periodos, con 4 y 16 hojas y semilla de entrenamiento 202. La menor demanda bruta sobre el intervalo fue 1,455708 en W2 y 0,773191 en W4. Los QP fueron aplicables en ambos. Las cifras de entrenamiento se leen dentro del dominio y objetivo de cada familia.

| Modelo | Clase | Objetivo W2 | Objetivo W4 | Coeficientes W2 / W4 |
| --- | --- | ---: | ---: | ---: |
| MS-TREE | MILP discreto | 27,456735 | 56,235255 | 0 / 0 |
| E-LDR-V | LP relajado vectorial | 27,456735 | 56,602554 | 32 / 160 |
| SD-LDR-V | LP alternados vectoriales | 27,456735 | 56,602554 | 56 / 208 |
| E-LDR-S-QP | QP continuo global | 27,456735 | 58,673999 | 16 / 80 |
| E-LDR-S-AO | LP alternados escalares | 27,456735 | 56,568624 | 16 / 80 |
| SD-LDR-S-AO-LP | LP alternados escalares | 27,456735 | 58,675407 | 28 / 104 |
| SD-LDR-S-AO-QP | QP y LP alternados | 27,456735 | 58,675407 | 28 / 104 |
| SD-LDR-S-AO-CVX | QP convexos y LP alternados | 27,456735 | 58,675407 | 28 / 104 |

En W2, los tres inicios recuperados dieron 27,456735, que coincide con el óptimo E global certificado en el informe anterior. En W4, el incumbente E-QP archivado de 58,673999 pasó a **58,675407 en el LP exógeno de reoptimización previo a SD**. Los tres inicios de SD conservaron ese valor dentro de tolerancia. La diferencia respecto del QP E archivado se obtuvo con los mismos precios exógenos, antes de añadir la dependencia de inventario. En cada horizonte, los nueve recorridos completaron una vuelta y se detuvieron por estancamiento, incluidos dos recorridos QP de W4 con resolución operacional incompleta.

Las cotas archivadas de E-LDR-S fueron 27,456735 para W2 y 63,408744 para W4. En W4, el nuevo beneficio factible exógeno de 58,675407 actualiza la brecha absoluta frente a esa cota a 4,733337. Las cotas superiores convexas para E fueron 33,229206 y 64,442597. Los QP de W4 con gamma negativo y perturbado finalizaron con estado 107, cotas de bloque 59,991413 y 59,237128 y gaps de bloque 2,2429 % y 0,9573 %. Los QP con gamma cero terminaron con código 101 y gap cero. Los LP y los QP convexos de los nueve recorridos por horizonte terminaron en estado 1.

| Bloque SD | Variables / restricciones W2 | Variables / restricciones W4 | Llamada a solver W2 (ms) | Llamada a solver W4 (ms) |
| --- | ---: | ---: | ---: | ---: |
| Operacional LP | 45 / 30 | 225 / 150 | 1,24–2,49 | 1,67–2,35 |
| Operacional QP | 45 / 36 | 225 / 180 | 3,51–5,97 | 4,45–2002,06 |
| Candidato LB o UB | 57 / 36 | 285 / 180 | 1,31–2,52 | 1,67–2,39 |
| Actualización de precios | 73 / 80 | 329 / 416 | 1,13–2,46 | 1,58–2,99 |

El total SD incluidas las dos recuperaciones y las nueve ejecuciones fue aproximadamente 0,254 s en W2 y 4,544 s en W4, aparte de la recuperación operacional inicial de E. Cada JSON conserva el presupuesto y duración de cada bloque, dimensión, estado, cota, gap, motivo de parada y todos los candidatos. 

En W4, fijar los precios con gamma negativo o perturbado vinculó los 15 nodos previos y produjo cambios de disponibilidad del orden del redondeo en los bloques LP. Los candidatos convexos pudieron cambiar la disponibilidad hasta aproximadamente 1,685 unidades. Sus beneficios reales quedaron por debajo del incumbente en los seis candidatos de W4, así que se conservaron los estados iniciales. La ventaja económica del movimiento conjunto apareció en el caso analítico. Los árboles W permiten observar la restricción del bloque LP y muestran también que una mayor libertad de movimiento puede producir candidatos de menor beneficio real.

El piloto acredita el entrenamiento de las cuatro familias y el selector SD local. La evaluación discreta de SD requiere una continuación que mantenga los estados propios y la regla en cada nodo futuro. [Reglas de decisión](decision_rules.md) · [Validación de las referencias vectoriales](h3_3_vector_ldr_validation_report.md)
