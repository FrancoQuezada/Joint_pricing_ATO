# Validación H3.4.0 de ATO-Pricing

Se recuperaron las identidades globales del manuscrito en E-LDR-V y SD-LDR-V-AO. Se validó la adaptación IH-V-MANUSCRIPT-v0, se eliminó la preferencia por pendientes de estado activas en los empates y se repitió el piloto con los mismos paneles y controladores. Los 13 óptimos de H2 se reprodujeron y se verificaron las 78 ejecuciones de los dos paneles, incluidos los diagnósticos. [Auditoría del manuscrito y del legado](h3_3_audit_report.md) · [Resultados W2](../results/h3_4_0/w2.json) · [Resultados W4](../results/h3_4_0/w4.json)

## Qué se recuperó y qué se extendió

| Aspecto | Clasificación | Resultado |
| --- | --- | --- |
| Identidades de interceptos y pendientes exógenas | Corrección de una omisión en H3.3 | Sumas 1 y 0 en los coeficientes de cada fila de precios, con no negatividad sobre entrenamiento. |
| Pendientes de disponibilidad | Extensión de las identidades | Suma de cada pendiente gamma igual a cero. Ambos bloques de SD-LDR-V-AO la imponen o comprueban si gamma está fijado. |
| Algoritmo 2 | Reproducción del objetivo y la secuencia de LP, adaptados al modelo v0 | IH-V-MANUSCRIPT-v0 mantiene ventas fijas y omite demanda en pricing. Conserva la disponibilidad tras recepciones, historias completas y demanda recortada v0 en operaciones. |
| Criterio de selección | Cambio de convención | Candidatos factibles verificados y mejor objetivo dentro de familia. Dentro de `1e-7`, preferencia por la referencia con gamma cero y luego orden lexicográfico del identificador. Se conservó la opción histórica para reproducir los informes previos. |
| Rango, normalización, certificados | Extensiones diagnósticas | Se distingue la no negatividad de la suma unitaria, y un certificado por cota externa de los certificados de bloques. |
| IH-V-LEGACY | Comparación estática | El maestro binario y las garantías condicionales de sus cortes figuran en la auditoría. |

Se mantuvieron la cronología v0, los costos, la generación de shocks y las características. Los insumos comprimidos son los archivos previos exactos, comprobados por SHA-256, árbol y configuración. Las reglas escalares se seleccionaron de esos archivos y se verificaron de nuevo. La selección empleó únicamente el árbol de entrenamiento. Antes de simular, se comprobó que las trayectorias y semillas de planificación coinciden con H3.3.5. [Reglas](decision_rules.md) · [Decisiones](decisions.md) · [Informe original del piloto](h3_3_causal_ldr_validation_report.md)

## Normalización y capacidad representacional

En cada fila de \(K\) precios se sustituyen los interceptos por \(\alpha_k-(\sum_l\alpha_l-1)/K\). Se restan a cada pendiente beta y gamma sus respectivas medias sobre precios. La fila resultante satisface las tres identidades por construcción. Para cualquier vector de características y estado \(z\), el desplazamiento del peso es común e igual a \(-(\sum_l\lambda_l(z)-1)/K\). Las diferencias entre pesos y el argmax se conservan en aritmética exacta, y los pesos de entrenamiento se conservan donde ya sumaban uno. Una traslación común puede dejar un peso negativo.

| Caso | Regla archivada | Suma violada antes → después | Peso negativo antes → después | Cambios de selector al normalizar / al comparar con la nueva política |
| --- | --- | ---: | ---: | ---: |
| W2 | E-LDR-V | 6 → 0 | 2 → 5 | 0 / 5 |
| W2 | SD-LDR-V | 6 → 0 | 1 → 0 | 0 / 5 |
| W4 | E-LDR-V | 12 → 0 | 7 → 8 | 0 / 7 |
| W4 | SD-LDR-V | 12 → 0 | 9 → 10 | 0 / 9 |

Cada comparación evalúa ambas reglas sobre los mismos estados y prefijos archivados, con 12 observaciones producto-periodo en W2 y 24 en W4. El mayor cambio de peso en entrenamiento fue menor que `8e-16` y el mayor cambio de diferencias pareadas fuera de muestra fue menor que `2e-15`. Las cuatro reglas archivadas fallaron al menos una identidad y sus transformaciones pasaron la verificación. Las cuatro repeticiones histórico/normalizado conservaron el beneficio de cada trayectoria. Al reentrenar pueden cambiar los coeficientes de soluciones con igual objetivo. La comparación SD incluye también el cambio de selección a gamma cero. [Diagnóstico de normalización](../results/h3_4_0/normalization.csv)

| Periodo | Nodos × columnas | Rango SVD / pivotes | Núcleo | Condición | Tolerancia SVD |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 × 1 | 1 / 1 | 0 | 1,000 | 2,22e−16 |
| 2 | 2 × 7 | 2 / 2 | 5 | 6,618 | 6,70e−15 |
| 3 | 4 × 13 | 4 / 4 | 9 | 19,241 | 2,30e−14 |
| 4 | 8 × 19 | 8 / 8 | 11 | 48,088 | 5,47e−14 |

W2 usa las dos primeras filas. La tolerancia es \(\max(m,d)\epsilon_{\text{máquina}}\sigma_{\max}\). Una eliminación por pivotes reproduce los rangos de la SVD. El número de condición usa la razón de valores singulares extremos sobre la dimensión rectangular menor cuando la matriz tiene rango máximo. En deficiencia de rango se exporta sin valor. El CSV conserva todos los valores singulares. [Rangos y singularidades](../results/h3_4_0/rank.csv)

### Demostración sobre el árbol

Para una matriz \(\Phi\in\mathbb{R}^{m\times d}\) de rango fila completo existe una inversa derecha. Para cualquier tabla \(q\in\mathbb{R}^m\) de precios escalares admisibles, el sistema \(\Phi b=q\) tiene solución. Para pesos, resolver el mismo sistema para las primeras \(K-1\) columnas de una tabla del simplex. Definir el último vector de coeficientes como \(e_0-\sum_{k<K}b_k\), con \(e_0\) el vector unitario del intercepto. Puesto que \(\Phi e_0=\mathbf{1}\), la columna final coincide con la requerida y se satisfacen las identidades globales. La operación no cambia pedidos, ventas, inventario ni demanda de la tabla representada.

Por ello E-LDR-V puede representar cualquier solución de pesos libres del árbol. SD-LDR-V contiene a E mediante gamma cero y toda solución SD pertenece al dominio de esa relajación. En S, cualquier tabla de precios de SD puede reproducirse con E, conservando operaciones y beneficio porque ambos usan el mismo dominio continuo y la misma física. Así los óptimos E y SD coinciden dentro de cada representación en estos árboles. Una cota válida del QP exógeno acota SD escalar bajo esas condiciones. La demanda bruta mínima del intervalo fue 1,455708 en W2 y 0,773191 en W4, lo que valida el dominio afín de demanda usado por el QP archivado. El resultado depende del rango fila completo y de coeficientes libres. El diagnóstico se refiere al árbol de entrenamiento.

Con \(d\) columnas incluido el intercepto, cada producto tiene \(Kd\) coeficientes vectoriales nominales, \((K-1)d\) libres después de las identidades y \((K-1)\operatorname{rango}(\Phi)\) dimensiones de peso sobre el árbol. S tiene \(d\) coeficientes y \(\operatorname{rango}(\Phi)\) dimensiones en un intervalo no degenerado. El diagnóstico SD usa las matrices de estado fijo del ajuste seleccionado. Al tener rango fila completo ya en la matriz exógena, agregar columnas de disponibilidad tampoco eleva la dimensión efectiva. Para \(K=2\) ambas representaciones tienen \(d\) parámetros independientes. El precio afín

\[
p(z)=(p_L+p_H)/2+c(\lambda_H(z)-\lambda_L(z))
\]

reproduce el umbral del selector binario al discretizar. El empate exacto elige el menor precio. Para pesos del simplex se puede usar \(c=(p_H-p_L)/2\) y el precio queda dentro del intervalo de entrenamiento. La tolerancia de empate vectorial puede producir diferencias cerca del umbral. La representación escalar de un selector no iguala el ingreso continuo \(py\) con el ingreso vectorial desagregado.

## Complejidad matemática y observada

| Formulación o método | Clase y objetivo | Restricciones y garantía |
| --- | --- | --- |
| MS-TREE, TS-COMMIT | MILP de beneficio lineal | Física y precio one-hot. TS comparte compromisos por periodo. Óptimo certificado en ambos árboles. |
| MS-RH | MILP por ventana de beneficio lineal | Física y precio one-hot, con las decisiones en curso fijadas tras el evento. Certificados de ventana. |
| Relajación libre, E-LDR-V | LP de beneficio desagregado | Física y simplex en nodos. E añade los vínculos afines y las identidades globales. Óptimo LP. |
| SD-LDR-V-AO | Problema conjunto bilineal. Dos bloques LP de beneficio desagregado | Bloque A fija gamma y B fija disponibilidad. Cada bloque conserva demanda y balances. Cota externa para los dos árboles W. |
| IH-V-MANUSCRIPT-v0 | Pricing y operaciones LP | El primer LP maximiza ingreso ponderado con ventas fijas. El segundo aplica la demanda y maximiza beneficio neto con pesos fijos. Certificados de los LP condicionados. |
| E-LDR-S-QP | QP global continuo | Restricciones lineales y objetivo bilineal en precio y venta. Óptimo global W2 e incumbente con cota en W4. |
| E-LDR-S y SD-LDR-S | Selección entre QP, envolventes QP convexas y LP alternados archivados | Reproducción de precios continuos y de la física. Los bloques SD fijan parte del producto gamma por inventario. Cota de E aplicable a SD en W2/W4. |
| Controladores LDR | LP de precios fijados, con LP o QP de diagnóstico RH-REL | Cero enteras y binarias de entrada. Certificados de cada planificación, con consistencia o respaldo para RH-ITER. |

| Método | Coeficientes nominales/libres W2 · W4 | Variables/restricciones del ajuste seleccionado W2 · W4 | Soluciones W2 · W4 |
| --- | --- | --- | --- |
| MS-TREE | 0/0 · 0/0 | 75/60 · 375/300 | 1 · 1 |
| Relajación libre | 0/0 · 0/0 | 75/60 · 375/300 | 1 · 1 |
| TS-COMMIT | 0/0 · 0/0 | 68/58 · 298/278 | 1 · 1 |
| E-LDR-V | 32/16 · 160/80 | 107/88 · 535/440 | 1 · 1 |
| SD-LDR-V-AO | 56/28 · 208/104 | 107/88 · 535/440 | 3 · 3 |
| IH-V-MANUSCRIPT-v0 | 56/28 · 208/104 | 75/60 · 375/300 | 4 · 4 |
| E-LDR-S | 16/16 · 80/80 | 39/18 · 195/90 | 17 · 17 |
| SD-LDR-S | 28/28 · 104/104 | 39/18 · 195/90 | 25 · 25 |
| E-LDR-S-QP | 16/16 · 80/80 | 61/36 · 305/180 | 1 · 1 |

La dimensión representable vectorial y escalar con dos precios fue 6 en W2 y 30 en W4, sumando productos y etapas, con 3 y 15 nodos previos respectivamente. MS-TREE tuvo 12 y 60 binarias, TS-COMMIT 8 y 16. Los demás ajustes de entrenamiento de la tabla fueron continuos. El QP global usa internamente el motor MIQP de CPLEX. Las dimensiones de AO en la tabla corresponden al ajuste inicial seleccionado. Su bloque B llegó a 131 variables y 106 restricciones en W2 y a 583 y 506 en W4. El LP de pricing de IH tuvo 68/40 y 268/164. AO e IH hicieron una vuelta por árbol. El conteo escalar agrega 10 pasos E y 9 vueltas SD de los recorridos archivados, con tiempos que incluyen su selección y bloques compartidos. Las tablas diferencian tiempo de llamada, tiempo acumulado de solver y duración del método completo. Los LP ordinarios de proyección se exportan como etapa posterior. [Complejidad y certificados](../results/h3_4_0/training.csv) · [Resoluciones individuales](../results/h3_4_0/subproblems.csv)

## Calidad de las soluciones

| Método | Dominio | Incumbente W2 · W4 | Cota superior del problema W2 · W4 | Beneficio proyectado W2 · W4 |
| --- | --- | --- | --- | --- |
| MS-TREE | Discreto adaptativo | 27,456735 · 56,235255 | 27,456735 · 56,235255 | — |
| TS-COMMIT | Discreto con compromisos | 27,456735 · 53,723869 | 27,456735 · 53,723869 | — |
| Relajación libre | Pesos libres | 27,456735 · 56,602554 | 27,456735 · 56,602554 | — |
| E-LDR-V | Pesos afines | 27,456735 · 56,602554 | 27,456735 · 56,602554 | 27,385658 · 56,064877 |
| SD-LDR-V-AO | Pesos afines con estado | 27,456735 · 56,602554 | 27,456735 · 56,602554 | 27,385658 · 56,064877 |
| IH-V-MANUSCRIPT-v0 | Operaciones con pesos fijados | 27,456735 · 55,135540 | 27,456735 · 55,135540, condicionadas al LP | 27,456735 · 55,135540 |
| E-LDR-S-QP | Precio continuo | 27,456735 · 58,673999 | 27,456735 · 63,408744 | 27,456735 · 55,487872 |
| E-LDR-S | Precio continuo | 27,456735 · 58,675407 | 27,456735 · 63,408744 | 27,456735 · 55,487872 |
| SD-LDR-S | Precio continuo con estado | 27,456735 · 58,675407 | 27,456735 · 63,408744 | 27,456735 · 55,487872 |

SD-LDR-V-AO alcanzó la cota externa en los dos árboles. Eso certifica el objetivo conjunto relajado para W2 y W4. No se deduce ese certificado de la alternancia. SD-LDR-S alcanza la cota exógena en W2. En W4 conserva una brecha absoluta de 4,733337 y relativa del 8,067 % sobre el incumbente. El LP exógeno archivado de reoptimización supera ligeramente el incumbente original del QP W4; se reutilizaron ambos registros. El pricing de IH dio 34,628947 y 99,735094 de ingreso ponderado. En W4 el beneficio operacional bajó 1,467014 frente a su inicio E, lo que provocó la parada prevista. El último calendario se volvió a optimizar tras proyectar. Los objetivos de planificación online se registran con sus ventanas y quedan separados de estos valores de entrenamiento y proyección.

## Valor económico y planificación online

Cada valor es una media de tres trayectorias. La tasa divide ventas agregadas por demanda agregada. Las frecuencias y los tiempos completos figuran en el CSV. Los estados de las políticas evolucionaron por separado.

| Política | Beneficio W2 · W4 | Servicio W2 · W4 | Resoluciones online W2 · W4 | Consistencia SD W2 · W4 |
| --- | --- | --- | --- | --- |
| MS-RH | 21,998662 · 41,070715 | 60,77 % · 80,49 % | 12 · 24 | — |
| TS-COMMIT | 22,288568 · 43,903131 | 59,26 % · 79,60 % | 6 · 12 | — |
| E-LDR-V | 20,697542 · 38,752037 | 34,84 % · 70,80 % | 12 · 24 | — |
| IH-V-MANUSCRIPT-v0 | 25,312122 · 42,490675 | 62,15 % · 78,54 % | 12 · 24 | 12/12 · 24/24 |
| SD-LDR-V-AO | 20,697542 · 38,752037 | 34,84 % · 70,80 % | 12 · 24 | 12/12 · 24/24 |
| E-LDR-S | 25,312122 · 40,139204 | 62,15 % · 73,93 % | 12 · 24 | — |
| SD-LDR-S | 25,312122 · 40,139204 | 62,15 % · 73,93 % | 12 · 24 | 12/12 · 24/24 |

Ambos SD eligieron la referencia gamma cero y reprodujeron sus E respectivos. Las dos referencias MS-RH y TS-COMMIT reprodujeron el beneficio de H3.3.5. La comparación principal tuvo cero ciclos y cero respaldos. Las reglas V corregidas tuvieron cero violaciones de suma. E-LDR-V y SD-LDR-V-AO tuvieron 1/12 y 7/24 observaciones con pesos negativos en W2 y W4. Ambas S tuvieron latentes fuera del intervalo en 6/12 y 12/24, respectivamente. RH-REL figura como diagnóstico separado. Activó 1 y 5 respaldos en W2 y 18 en cada variante W4. [Ingresos, compras, mantenimiento y métricas online](../results/h3_4_0/operations.csv)

| Diferencia de beneficio | Trayectorias W2 | Media W2 | Trayectorias W4 | Media W4 |
| --- | --- | ---: | --- | ---: |
| SD-LDR-V-AO − E-LDR-V | 0 / 0 / 0 | 0 | 0 / 0 / 0 | 0 |
| SD-LDR-S − E-LDR-S | 0 / 0 / 0 | 0 | 0 / 0 / 0 | 0 |
| E-LDR-S − E-LDR-V | +7,102 / +0,616 / +6,126 | +4,615 | +9,091 / −18,646 / +13,716 | +1,387 |
| SD-LDR-S − SD-LDR-V-AO | +7,102 / +0,616 / +6,126 | +4,615 | +9,091 / −18,646 / +13,716 | +1,387 |
| IH-V-MANUSCRIPT-v0 − SD-LDR-V-AO | +7,102 / +0,616 / +6,126 | +4,615 | +9,324 / −5,054 / +6,946 | +3,739 |

Las diferencias describen el panel. El estudio estadístico, la selección por validación y la escalabilidad quedan abiertos. [Todas las diferencias pareadas](../results/h3_4_0/paired.csv)

| Figura | PDF | PNG |
| --- | --- | --- |
| Beneficio causal frente a tiempo online | [PDF](../results/h3_4_0/profit_online.pdf) | [PNG](../results/h3_4_0/profit_online.png) |
| Calidad del incumbente frente a costo de entrenamiento por dominio | [PDF](../results/h3_4_0/quality_training.pdf) | [PNG](../results/h3_4_0/quality_training.png) |

## Reproducción y regresiones

CPython 3.10.12, DOcplex 2.31.254, CPLEX 22.1.1.0, NumPy 1.24.4 y Matplotlib 3.10.8. Se conservó un hilo CPLEX, semilla 13, tolerancia de factibilidad `1e-8`, hasta 60 s por resolución vectorial de entrenamiento y 2 s por resolución online. RH-ITER conservó cuatro iteraciones y el presupuesto de 6 s por decisión. Los tiempos de reloj varían entre repeticiones. La selección y las cotas escalares del informe se reproducen con los ajustes archivados, sin volver a resolver el QP limitado por reloj.

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 tests/fixtures.py > /tmp/ato-pricing-h340-h2.json
for t in 2 4; do
  PYTHONPATH=src python3 examples/h340_audit.py --horizon "$t" > "results/h3_4_0/w$t.json"
done
PYTHONPATH=src python3 examples/h340_figures.py
```

Las 56 pruebas anteriores y las siete nuevas pasaron. Las pruebas nuevas cubren identidades globales e inventario fijado, normalización y argmax, no negatividad fuera de muestra, selección y recuperación gamma cero, rango completo y deficiente, equivalencia de selectores binarios, el contraejemplo del algoritmo 2, certificados por cota externa y causalidad de las nuevas reglas. Al excluir tiempos de reloj, los 13 casos de H2 coinciden con la exportación anterior y la repetición de W2/W4 coincide con los resultados entregados. Los paneles confirmaron precios de catálogo y contabilidad independiente. Se preservaron los JSON originales. [Pruebas](../tests/test_h340.py) · [Ejemplo](../examples/h340_audit.py) · [Generador de tablas y figuras](../examples/h340_figures.py)
