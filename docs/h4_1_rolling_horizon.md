# H4.1 — Corrección y validación del Rolling Horizon

**Presupuesto vigente:** 900 s de reloj por fase para MS-RH, TS-RH y REL-EVAL-RH. El nivel ampliado es 1800 s por fase para los tres. Los resultados archivados de 2 y 10 s corresponden al diagnóstico histórico de la versión `h41-fixed-rh-v1`.

## Auditoría de c2

Se inspeccionó el código local en `986af3e` y la campaña oficial c2, producida con `e471a64fc2724d6b955f2f20906d61c9b4755dad`. Sobre las celdas c2 al límite online de 16 hojas, El reporte oficial encuentra 18 celdas favorables a TS-COMMIT, una favorable a MS-RH y una inconclusa. El contraste mediano reportado MS-RH menos TS-COMMIT es −14,5 %. TS-COMMIT está disponible para 199/200 instancias. La restante, S4-B256-K10-U01-R01, figura como incumbente inválido en `unavailable.csv`. Estas cifras describen el protocolo decreciente. [Reporte general oficial, §4](../analisis/c2_relanzada/REPORTE_GENERAL.md#4-fuera-de-la-muestra-oos-límite-online-16-100-trayectorias-por-réplica) · [Disponibilidad](../analisis/c2_relanzada/consolidado/unavailable.csv)

1. `ms_rh._window` usaba el horizonte económico restante. Al pasar del primer al último periodo de S4, la ventana bajaba de 8 a 1.
2. El muestreo usaba el sufijo de la ramificación original. Para S4 con 16 hojas originales, antes del hazard las hojas por periodo eran `[16,8,4,2,1,1,1,1]`. Condicionar la primera rama producía `[8,4,2,1,1,1,1,1]` después del hazard. En el periodo 5, incluso la predecisión se basaba en una sola trayectoria.
3. TS-COMMIT calculaba precios y pedidos sobre el árbol IS, por ejemplo 256 hojas y hasta 900 s en la configuración de referencia. Los precios y compras se congelaban en todas las trayectorias OOS. Su plan online resolvía ensamblaje causal con esos compromisos. MS-RH usaba el árbol online y un límite de 2 s por llamada en la c2 principal. La diferencia combina formulación, compromiso, horizonte, árbol y esfuerzo de cálculo.
4. REL-EVAL-RH de c2 tenía un presupuesto conjunto para sus LP y también heredaba el horizonte restante. En MS-RH el límite recaía en CPLEX por llamada. La construcción y el chequeo quedan dentro del reloj de fase de H4.1.

Se preservan la cronología decisión–hazard–decisión y la separación de estados por política. El hallazgo c2 motiva una comparación controlada entre MS-RH y TS-RH. Los registros IS y OOS oficiales se conservan como evidencia c2. [Controlador c2](../src/ato_pricing/ms_rh.py) · [Compromiso causal](../src/ato_pricing/two_stage.py) · [Manifiesto oficial](../analisis/c2_relanzada/MANIFIESTO.md)

## Especificación

Para cada periodo realizado \(t=1,\ldots,N\) se resuelve sobre \(t,\ldots,t+H-1\). Se ejecuta solo el periodo \(t\), con \(W=1\). Si \(A_t\) es el stock de apertura más las recepciones ya hechas en \(t\), la ventana se inicializa con \(A_t\). Cada recepción pendiente de fecha absoluta \(s>t\) pasa al índice local \(s-t+1\). En la posdecisión se usa el mismo stock de apertura y pipeline previo al nuevo pedido. Se fija el pedido actual y el balance del modelo incorpora su llegada en el índice local \(1+L_t\). Así el pedido actual se contabiliza una sola vez. [Modelo v0](mathematical_model.md) · [Estructura de información](information_structure.md)

La predecisión usa el historial \(\xi_{1:t-1}\), inventario y disponibilidades anunciadas. Tras ejecutar \((p_t,x_t)\), se revela \(\xi_t\), se calcula la demanda inducida \(\max(0,\varepsilon_t(a_j-b_jp_{tj})+\delta_{tj})\) y se anuncia la recepción de \(x_t\). Se resuelve la posdecisión con un único shock de raíz conocido. Solo se ejecuta \(y_t\). Sus ventas consumen \(\mathrm{BOM}\,y_t\). La compra se cobra en \(t\), el holding sobre el stock de cierre y el ingreso por ventas se realiza en \(t\).

- **MS-RH** resuelve el MILP v0. Precio y compra se adaptan por nodo predecisión y ensamblaje por nodo posdecisión.
- **TS-RH** impone \((p_{n},x_{n})=(p_{n'},x_{n'})\) para cada par de nodos predecisión en una misma etapa. El ensamblaje sigue adaptándose por nodo posdecisión. Al llegar a la próxima ventana se recomputan todos los precios y pedidos de esa ventana. TS-COMMIT en c2 congela su plan offline a lo largo de toda la trayectoria.
- **REL-EVAL-RH** resuelve el LP relajado de MS, elige el argmax de pesos con el desempate vigente al menor precio y resuelve el LP operacional con esos precios. La posdecisión fija también el pedido actual. Con \(H=1\), la etapa posdecisión necesita solo el LP operacional: la única selección de precios ya está fijada.

Para el mismo estado, árbol y compromisos de raíz, toda solución TS es una solución MS con el mismo objetivo. Si ambos máximos están certificados, \(Z^{MS,*}\ge Z^{TS,*}\). La relajación certificada acota \(Z^{MS,*}\) por arriba y el LP proyectado verificado aporta un beneficio factible por debajo. Los incumbentes bajo un límite de tiempo se reportan con sus cotas y gaps. La inclusión de conjuntos corresponde a una ventana con insumos comunes. Los estados de los métodos divergen en simulación y el beneficio realizado se compara empíricamente.

### Árboles

Se asignan los factores primos de \(B\), de mayor a menor, a la etapa incierta con menor factor de ramificación acumulado. El desempate favorece las etapas iniciales. Se pueden proporcionar dos vectores explícitos. En predecisión el vector tiene longitud \(H\) y producto \(B\). En posdecisión se antepone 1 y se distribuye \(B\) entre las \(H-1\) etapas futuras. Si \(H=1\), la posdecisión tiene una hoja. El muestreo agrega historias iguales conforme a v0 y rechaza una configuración que produzca menos de \(B\) hojas efectivas. El piloto usa las leyes IID continuas de H4 para los shocks de demanda.

| H | B | Predecisión | Posdecisión |
|---:|---:|---|---|
| 4 | 64 | 4,4,2,2 | 1,4,4,4 |
| 4 | 256 | 4,4,4,4 | 1,8,8,4 |
| 8 | 64 | 2,2,2,2,2,2,1,1 | 1,2,2,2,2,2,2,1 |
| 8 | 256 | 2,2,2,2,2,2,2,2 | 1,4,2,2,2,2,2,2 |

Para H=8 y B=64, las dos últimas etapas predecisión tienen un solo hijo por nodo. En posdecisión la primera etapa es conocida y la última tiene un solo hijo por nodo. El presupuesto de hojas controla el total, mientras que la ramificación determina dónde se representa la incertidumbre. Una etapa con un hijo puede seguir propagando historias distintas de etapas previas.

La semilla realizada se indexa por sistema, ambiente, réplica y trayectoria. La raíz de planificación proviene de otro flujo y se indexa además por periodo y fase. Para una misma historia observada y ramificación, los tres métodos producen el mismo árbol exógeno, incluyendo probabilidades. Los estados se procesan por separado y nunca intervienen en el muestreo. El hash incluye historias, eventos y probabilidades del árbol. El registro conserva semillas, ramas, nodos y hojas efectivos por etapa. [Implementación](../src/ato_pricing/rh_fixed.py)

### Presupuesto y respaldo

El reloj por fase empieza antes del árbol. Incluye árbol, construcción, CPLEX, redondeo, extracción y verificación independiente. Se consulta el saldo justo antes de cada llamada. Se reserva hasta el menor valor entre 1 s y el 10 % del presupuesto para extracción y verificación. En la versión vigente, la relajación inicial de REL-EVAL debe ceder el control al quedar el 10 % del presupuesto de fase, además de la reserva de verificación. Esto deja como mínimo 90 s o 180 s al final del reloj para redondeo y reoptimización, sujeto al tiempo efectivo de devolución de CPLEX y de la verificación. Si la relajación termina antes, todo el saldo queda disponible para el LP operacional. El diagnóstico histórico asignaba la primera mitad de la fase a la relajación. Cada llamada usa un hilo.

El tiempo límite de CPLEX es cooperativo. Python puede terminar una construcción o verificación después del plazo. Se registra el exceso y se descarta la acción tardía. Si falta un incumbente verificado dentro del presupuesto, en predecisión se aplica el menor precio del catálogo y pedido cero. En posdecisión se mantiene el precio y pedido ejecutados y se asignan cero ventas. Cada fase registra el motivo, sus intentos, tiempos de árbol, construcción, solver, redondeo y verificación. Los certificados conservan el estado nativo, incumbente, cota, gap y nodos B&B según el solver.

### Condiciones terminales

Con H fijo, hasta \(H-1\) etapas de las últimas ventanas son hipotéticas. Las políticas pueden valorar una recepción posterior a N y emitir su pedido antes de N. El costo de esa compra se realiza, mientras que las ventas futuras quedan fuera del beneficio realizado. El stock al final de N y los pedidos en tránsito se reportan con sus fechas efectivas. Los pedidos posteriores a N que solo forman parte de un plan hipotético permanecen fuera del ledger. Se usa el objetivo v0 con valor terminal cero en cada ventana y sin ajuste de salvamento al fin de la simulación.

El piloto compara N=12 y N=30 con H=4 sobre el mismo prefijo, y H=4 frente a H=8 con N=30. El primer contraste verifica que N no determina el árbol al acercarse al corte. El segundo mide la sensibilidad al horizonte de anticipación y a la distribución de la ramificación que resulta al mantener B fijo. Para una interpretación económica conviene separar las últimas \(L_{\max}\) etapas, que ya pueden comprar para después de N, y reportar inventario y tránsito terminal. [Simulador](../src/ato_pricing/simulation.py) · [Replay](../src/ato_pricing/verify.py)

## Validación del presupuesto vigente

Pasaron 114 pruebas. El lanzador se probó con una instancia reducida de dos periodos y cuatro hojas, tanto con los 900 s de la configuración por defecto como con `--phase-seconds 1800`. Se verificaron ambas fases de cada método sin respaldos. En la primera fase, CPLEX recibió aproximadamente 899 s o 1799 s para los MILP. Para el segundo LP de REL-EVAL-RH recibió aproximadamente el mismo saldo porque la relajación del caso reducido terminó pronto. Los límites de la primera relajación fueron aproximadamente 809 s y 1619 s. Estos valores incluyen el descuento del tiempo ya utilizado y la reserva de verificación. [Pruebas](../tests/test_h41_fixed_rh.py) · [Comandos](../rh_h41/README.md)

## Validación histórica del protocolo de horizonte fijo

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 tests/fixtures.py > /tmp/ato-h41-h2.json
```

Pasaron 113 pruebas, incluidas las ocho específicas de H4.1. Los 13 casos analíticos H2 devolvieron sus óptimos y pasaron el replay. Se usaron CPLEX API y runtime 22.1.1.0, DOcplex 2.31.254 y Python 3.10.12.

| Propiedad | Evidencia |
|---|---|
| Horizonte, hojas y hashes | H y B se mantienen hasta la última ventana en pruebas y piloto. Con H=1 la fase posdecisión tiene una hoja. Los hashes coinciden entre los métodos para cada fase con B común, incluso cuando cambia el stock. |
| Causalidad | Tres trayectorias con prefijos comunes mantienen las decisiones pre al variar el shock actual y mantienen decisiones pre y post al variar shocks futuros. El ensamblaje reacciona al shock actual observado. |
| Inclusión TS en MS | Se fijaron en MS todas las variables del plan óptimo TS, incluyendo asignación por precio e inventario. CPLEX recuperó el valor TS en predecisión y posdecisión. Se comprobó el orden de óptimos sobre los mismos insumos. |
| REL-EVAL | Se comprobaron \(Z_{\mathrm{proyectado}}\le Z^{MS,*}\le Z_{LP}^*\), la igualdad entre objetivo y replay, y la conservación del precio y pedido ejecutados tras revelar el shock. |
| Balances y cierre | El comprobador independiente recupera la trayectoria realizada. Una prueba verifica llegadas en \(\tau+L\), desplazamiento del pipeline, demanda, ventas perdidas, inventario, compras y beneficio calculado a mano. También comprueba la conservación de órdenes con llegada posterior a N. Un segundo fixture verifica que, con óptimos certificados, acortar N conserva todas las decisiones y resultados del prefijo común. |
| Plazo y respaldo | Se verificó el límite transmitido a cada LP de REL-EVAL y el uso de un hilo. Se probaron falta de saldo, un reporte de timeout con incumbente, otro sin incumbente y los respaldos causales. |

### Piloto histórico de 2 s por fase

Se eligieron cinco celdas y un presupuesto común de 2 s por fase. La comparación A usa árboles iguales. La B da 256 hojas a REL-EVAL-RH y conserva 64 para MS-RH y TS-RH con igual presupuesto. El diagnóstico terminal usa el mismo proceso, raíces de semillas, catálogo y estado inicial de S1 que la comparación A. Se probaron N=12 y N=30 con H=4, y H=4 frente a H=8 con N=30. En todas las celdas se usa K=10.

| Celda | H | N | B | Réplicas × trayectorias |
|---|---:|---:|---|---:|
| A · S1 U00 | 4 | 30 | 64 | 3 × 2 |
| A · S4 U11 | 8 | 30 | 64 | 1 × 1 |
| B · S1 U00 | 4 | 30 | 64 en MS/TS, 256 en REL | 3 × 1 |
| Terminal · S1 U00 | 4 | 12 | 64 | 1 × 1 |
| Terminal · S1 U00 | 8 | 30 | 64 | 1 × 1 |

El piloto completó 12 trayectorias exógenas y 36 ejecuciones verificadas, con 2.052 fases registradas. El replay de los archivos serializados recuperó los 36 beneficios y comprobó 439 comparaciones entre un LP relajado certificado y una proyección verificada. Se registraron 262 respaldos y 10 excesos del reloj. La corrida tardó 793 s con cuatro trabajadores. Un relanzamiento de la celda terminal corta recuperó su archivo firmado.

La unidad de inferencia es la réplica. El resumen calcula diferencias sobre trayectorias compartidas y después sus medias por réplica. Se muestran intervalos t al 95 % para diagnósticos con al menos dos réplicas. Las celdas con una réplica se describen con su observación. [Configuración del piloto](../configs/h4_1_pilot.json)

### Comparaciones A y B

| Celda | Método | Beneficio medio | Beneficio medio por periodo | Fill rate | Tiempo medio por fase, s | Respaldos |
|---|---|---:|---:|---:|---:|---:|
| A · S1 H4 B64 U00 | MS-RH | 367,44 | 12,25 | 0,969 | 1,83 | 0/360 |
| A · S1 H4 B64 U00 | TS-RH | 366,40 | 12,21 | 0,965 | 1,46 | 0/360 |
| A · S1 H4 B64 U00 | REL-EVAL-RH | 352,60 | 11,75 | 0,939 | 0,61 | 6/360 |
| A · S4 H8 B64 U11 | MS-RH | 2.034,93 | 67,83 | 0,138 | 1,94 | 15/60 |
| A · S4 H8 B64 U11 | TS-RH | 2.005,41 | 66,85 | 0,073 | 1,89 | 1/60 |
| A · S4 H8 B64 U11 | REL-EVAL-RH | −6.975,00 | −232,50 | 0,000 | 1,05 | 59/60 |
| B · S1 H4 B64/256 U00 | MS-RH | 363,13 | 12,10 | 0,963 | 1,83 | 0/180 |
| B · S1 H4 B64/256 U00 | TS-RH | 362,79 | 12,09 | 0,959 | 1,43 | 0/180 |
| B · S1 H4 B64/256 U00 | REL-EVAL-RH | −35,80 | −1,19 | 0,000 | 0,98 | 180/180 |

En S1 A, MS menos TS dio 1,04 por trayectoria con intervalo t de 95 % [−0,27, 2,35]. MS-RH ejecutó incumbentes verificados bajo límite en las 360 fases. TS-RH certificó 224 óptimos y ejecutó incumbentes verificados en las otras 136 fases. En S4 A, el presupuesto estresó incluso los árboles de 64 hojas. El beneficio observado de REL-EVAL-RH incluye el holding del inventario y los respaldos explícitos. El tiempo medio menor de REL-EVAL-RH en esa celda incluye fases que agotaron su saldo antes de completar la relajación.

En B, REL-EVAL-RH con B=256 agotó el saldo para la relajación en sus 180 fases o llegó al límite de esa llamada sin incumbente. En las mismas tres trayectorias, pasar de B64 a B256 dio una diferencia media de −374,14 por trayectoria para REL-EVAL-RH. Esto identifica un límite operativo bajo el reloj de 2 s y el reparto de tiempo vigente. La prueba de 10 s de apertura permite distinguir ese resultado de la calidad alcanzable cuando los LP tienen tiempo de completarse.

Los árboles pierden ramificación en algunas etapas según el diseño, mientras que los horizontes, las hojas y la información disponible permanecen constantes conforme a cada configuración. La evidencia por fase está firmada en los [archivos de trayectoria](../rh_h41/results/raw/), y el [resumen](../rh_h41/results/summary.json) incluye costos, inventario, tránsito, tiempos, motivos de respaldo y todos los contrastes pareados.

### Diagnóstico histórico de una ventana más exigente

La prueba archivada se ejecutó en `a6a8780` sobre la predecisión de apertura S4-U11 con H=8, B=256 y la misma muestra exógena para todos los métodos y ambos presupuestos de diagnóstico. Cada fila es una fase. El script vigente evalúa la misma ventana con los niveles de 900 y 1800 s.

| Presupuesto | Método | Tiempo total, s | Resultado | Objetivo verificado |
|---:|---|---:|---|---:|
| 2 | MS-RH | 2,95 | Respaldo por exceso de tiempo antes del solver | — |
| 2 | TS-RH | 1,99 | Incumbente con límite de tiempo | −147,66 |
| 2 | REL-EVAL-RH | 1,78 | Respaldo por saldo insuficiente para resolver la relajación | — |
| 10 | MS-RH | 9,24 | Incumbente con gap nativo de 0,38 % | 5.055,79 |
| 10 | TS-RH | 9,34 | Incumbente con gap nativo de 0,89 % | 4.459,35 |
| 10 | REL-EVAL-RH | 5,02 | Relajación y proyección certificadas | 4.996,95 |

A 10 s, el óptimo LP libre fue 5.107,37 y la mejor cota de CPLEX para el MILP MS fue 5.074,86. Se verifica la consistencia de las cotas y de los beneficios alcanzables en esta ventana. Los MILP permanecen sujetos a sus gaps. El costo de construir sucesivamente los dos LP de REL-EVAL fue aproximadamente 3,71 s de los 5,02 s. Por tanto, aumentar B requiere medir la construcción y la verificación además de la velocidad de cada LP. [Registro completo del diagnóstico](../rh_h41/results/probe.json)

### Sensibilidad terminal

Las tres políticas usaron los mismos hashes de árbol en las 24 fases del prefijo de 12 periodos, tanto al ejecutar N=12 como al ejecutar N=30 con H=4. En t=12, la ventana corta terminó en el periodo hipotético 15. REL-EVAL-RH reprodujo exactamente su ledger de ese prefijo. MS-RH y TS-RH conservaron la información exógena y devolvieron algunos incumbentes diferentes con el reloj de 2 s. En el fixture con óptimos certificados también coincidieron las decisiones y el ledger del prefijo para los tres métodos.

La tabla usa la primera trayectoria de la primera réplica de S1-U00. Cada celda presenta beneficio por periodo, stock terminal y tránsito terminal. Las cantidades de componentes se suman para esta descripción. Los archivos preservan el detalle por componente y fecha.

| Ventana y simulación | MS-RH | TS-RH | REL-EVAL-RH |
|---|---|---|---|
| H4 · N12 | 10,89 · 8,26 · 10,97 | 10,64 · 8,46 · 12,44 | 10,98 · 7,87 · 11,21 |
| H4 · N30 | 12,42 · 6,49 · 15,33 | 12,32 · 6,66 · 15,51 | 10,52 · 26,77 · 9,24 |
| H8 · N30 | 11,21 · 9,50 · 14,62 | 6,43 · 9,13 · 14,07 | 11,17 · 9,61 · 14,62 |

Al cerrar H4-N30, el costo de compra ya cobrado por unidades en tránsito fue 26,44 en MS-RH, 26,64 en TS-RH y 16,89 en REL-EVAL-RH. Estos montos forman parte de los costos realizados. La longitud N cambia el punto de evaluación y la distribución de los shocks incluidos. Las diferencias entre horizontes H=4 y H=8 también reflejan la redistribución de ramas y el desempeño computacional bajo el mismo reloj. La celda terminal es diagnóstica y tiene una sola trayectoria.

## Esfuerzo y diseño propuesto para producción

La configuración vigente A conserva S1/S4, U00/U11, H=4/8 y B=64/256, con N=30 y W=1. Se usa 900 s como condición base. El contraste con 1800 s se presenta como un nivel adicional de presupuesto. Los tiempos observados con 2 y 10 s caracterizan el diagnóstico histórico y sus respaldos.

La grilla provisional completa con ambos niveles contiene 32 celdas. Cada celda implica \(3\text{ métodos}\times3\text{ réplicas}\times10\text{ trayectorias}\times30\text{ periodos}\times2\text{ fases}=5.400\) fases. Si todas las fases consumieran su presupuesto, la grilla necesitaría 64.800 horas-proceso, unas 5.400 horas de reloj con 12 procesos ocupados. Es un cálculo nominal. El tiempo real depende de los óptimos tempranos, el costo de construcción y verificación, los excesos del reloj y la capacidad del equipo. Las pruebas breves con los nuevos parámetros verifican su transmisión a CPLEX y no estiman tiempos de producción.

Para el diseño científico se proponen diez réplicas independientes en la condición base, diez trayectorias comunes por réplica y un contraste primario MS-RH menos TS-RH sobre el beneficio medio por periodo. Refinar el tamaño de muestra según la varianza entre réplicas y la diferencia económica de interés. Incluir fill rate, costos, gaps, respaldos, inventario y tránsito terminal. Si las 288.000 fases de este factorial A a 900 s agotaran su plazo, sumarían 72.000 horas-proceso, unas 6.000 horas de reloj con 12 procesos. Conviene estimar la duración real primero con las ventanas S4 del piloto vigente y usar 1800 s para medir sensibilidad al esfuerzo en celdas predefinidas.

Para B, usar el mismo reloj y las mismas semillas. Predefinir cuatro celdas representativas que crucen U00/U11 para S1-H4 y S4-H8. Comparar REL-EVAL-RH con B=256 frente a MS-RH y TS-RH con B=64, y acompañar la comparación con el contraste propio REL-EVAL-RH B256 menos B64. Con semillas y configuración comunes, estas observaciones se pueden recuperar del factorial A y presentar en tablas B independientes. Medir también las etapas sin ramificación y las consecuencias de un mayor árbol en tiempo de construcción, respaldo y beneficio. Los contrastes terminales pueden repetirse con N=30 y N=60 sobre prefijos comunes y reportar por separado los últimos \(L_{\max}\) periodos. Mantener el valor terminal cero en el diseño principal.

La producción queda pendiente de autorización. El piloto no cambia los resultados, los modelos ni los procedimientos LDR de c2.
