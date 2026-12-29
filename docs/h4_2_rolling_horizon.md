# H4.2 — Posdecisión causal por subárbol

H4.2 conserva la predecisión de horizonte fijo de H4.1 y sustituye su reoptimización completa posdecisión por un LP con los precios prefijados. Se revisaron los cambios `4f9d63c`, `a6a8780` y `85c1040`. H4.1 permanece disponible como comparador, y H4 c2 conserva sus resultados oficiales. [H4.1](h4_1_rolling_horizon.md) · [Manifiesto H4 c2](../analisis/c2_relanzada/MANIFIESTO.md)

## Información y condicionamiento

En cada periodo se construye el mismo árbol predecisión de H etapas y B hojas para las políticas. Se conservan las compras, precios, ventas y stocks de todo el plan verificado. Solo se ejecutan precio y compra de la raíz. El proceso de simulación revela el shock actual y registra la llegada real del pedido. Cada política conserva su estado y su pipeline. El presupuesto acumulado predecisión es 900 s, con 1800 s como alternativa. El redondeo y las dos resoluciones de REL-EVAL comparten ese reloj. Se utiliza un hilo CPLEX.

Se selecciona el hijo inmediato de la raíz que minimiza

\[
d^2(\hat\xi,\xi_m) =
w_\varepsilon \left(\frac{\hat\varepsilon-\varepsilon_m}{\sigma_\varepsilon}\right)^2
+ \frac{w_\delta}{J}\sum_j
 \left(\frac{\hat\delta_j-\delta_{jm}}{\sigma_{\delta_j}}\right)^2
+ \frac{w_L}{I}\sum_i
 \left(\frac{\hat L_i-L_{im}}{\sigma_{L_i}}\right)^2.
\]

Los pesos iniciales son 1, 1 y 1 y se pueden configurar. Para la uniforme \(\sigma_\varepsilon=(b-a)/\sqrt{12}\), para los shocks normales se usa su desviación teórica y para cada lead time su desviación calculada con sus masas. Una coordenada de varianza cero aporta cero. Los divisores J e I conservan la dimensión original del bloque. En un empate exacto se usa el primer hijo en el orden de construcción del árbol. La distancia usa solo shocks de raíz y excluye estados, precios, datos futuros y trayectorias de test.

Se reemplaza el shock de raíz elegido por el realizado. Su probabilidad se vuelve 1. Para cada descendiente se conservan el shock y la probabilidad condicional original. Su masa incondicional en el árbol recortado equivale a la masa original dividida por la masa del hijo elegido. Dos mapas relacionan los identificadores predecisión y posdecisión renumerados con los originales. Se registran el nodo elegido, su distancia, ambas cantidades de hojas y ambos hashes. El proceso IID justifica reutilizar el muestreo futuro de la rama. El controlador exige IID porque la distribución futura de un proceso temporalmente dependiente podría cambiar al sustituir el shock. [Implementación](../src/ato_pricing/rh_subtree.py)

## LP y controles de ejecución

El modelo reutiliza el constructor de balances v0 con variables continuas de compra, venta e inventario. A cada variable de venta se le asigna la cota de demanda correspondiente al precio fijado y al shock de ese nodo. El ingreso es el precio constante por la venta. Se mantienen los costos de compra y holding y el valor terminal cero. El stock de apertura ya incluye las recepciones anteriores hechas en el periodo. Se desplaza el pipeline previo de predecisión y se fija la orden actual. Su llegada se deriva del shock de raíz reemplazado. Así se conserva la orden una sola vez.

Para MS y REL-EVAL, los pedidos futuros son adaptativos por nodo predecisión. Para TS, se usa una variable común de pedido por periodo. Sus precios por periodo también están fijados por el plan TS original. El ensamblaje se decide por nodo posdecisión para los tres métodos. Se eliminan los selectores y las ventas desagregadas del LP. El verificador independiente reconstruye pesos uno-cero a partir de los precios fijados para pasar los balances por el mismo replay MS o TS. CPLEX registra tipo LP, cero binarias y enteras y objetivo y restricciones lineales. [Modelo v0](mathematical_model.md) · [Verificación](../src/ato_pricing/verify.py)

El LP operacional tiene un límite de seguridad común y configurable, inicialmente 900 s. Se registra por separado la selección y construcción del subárbol, la construcción del LP, CPLEX, la verificación y el tiempo total de la iteración. Solo se ejecuta la venta de la raíz. Si falta una solución o no supera el replay dentro del plazo, el respaldo toma las ventas del hijo original elegido, las recorta por demanda realizada y las reduce proporcionalmente hasta satisfacer la BOM con el stock real. Se verifica la venta resultante. Si falta el plan de predecisión se ejecuta venta cero y se registra su causa. En la siguiente iteración se vuelve a resolver la predecisión.

### Consistencia con un shock exactamente igual

Con los mismos compromisos de raíz, la restricción del plan original al subárbol es físicamente factible. En MS, una mejora condicional bajo los mismos precios se podría trasladar de vuelta a esa rama del problema original. Las otras ramas conservan sus decisiones. Por tanto, si el MILP original es óptimo, coincide el valor condicional óptimo. El mismo argumento se aplica al LP operacional final de REL-EVAL después de fijar el calendario proyectado.

TS requiere matizar la propiedad. El pedido original de cada periodo se comparte entre las ramas de raíz, mientras la nueva compra TS solo se comparte dentro de la rama retenida. Por tanto, el mejor valor condicionado es al menos el valor del plan TS restringido, y la desigualdad puede ser estricta. El caso analítico con una rama de demanda alta y otra de demanda cero prueba ambos casos. El pedido previo común óptimo es cero. En la rama de demanda alta, el LP puede pedir seis unidades y obtener un valor condicional de 24. En la rama de demanda cero ambos valores son cero. El resultado depende del cambio de compromisos, aunque coincida el shock de raíz. Se conserva la prueba H4.1 de dominancia MS frente a TS sobre el mismo árbol de predecisión.

## Reproducción y alcance del piloto

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 tests/fixtures.py > /tmp/ato-h42-h2.json
python3 rh_h42/run_pilot.py --workers 6
python3 rh_h42/run_pilot.py --workers 6 --thirty-periods
```

El piloto usa S4, H=8, W=1, ramas binarias, 256 hojas predecisión y 128 hojas en el subárbol. Ejecuta las aperturas U00 y U11, ambas con LP y ensamblaje directo, y las compara con reoptimización H4.1 en U00. Por método y ambiente se comparte exactamente la predecisión en la apertura comparada. Después se ejecuta una trayectoria de 30 periodos en cada ambiente con el LP nuevo. Se comparten shocks realizados y exógenos de planificación; cada método evoluciona con su propio estado. El piloto usa un gap MIP de parada del 1 % para las llamadas MILP en todas las alternativas. Los objetivos certificados de las pruebas analíticas se obtuvieron con gap cero. [Configuración del piloto](../configs/h4_2_pilot.json)

## Validación con CPLEX

Pasaron 120 pruebas, incluidas seis de H4.2, y los 13 óptimos analíticos H2 pasaron el replay. Se usaron Python 3.10.12, DOcplex 2.31.254 y API y runtime CPLEX 22.1.1.0.

- **Árbol y causalidad.** Se comprobó el horizonte fijo hasta la última iteración, la conservación de la masa y las hojas descendientes, el empate por orden original, las coordenadas deterministas y la identidad de árbol y subárbol entre métodos. Cambiar shocks futuros mantiene las decisiones de los prefijos comunes.
- **Correspondencia y recourse.** Se seleccionó una rama cuyos nodos cambian de identificador al recortar y se verificó la transferencia de precios. Un caso cambia la llegada real de la orden de raíz del periodo local 3 al 2. El segundo periodo recibe 2,5 unidades, que incluyen 0,5 del pipeline previo. Se comprobaron demanda, recepción y objetivo reconstituidos. CPLEX confirmó LP lineal con cero variables enteras y binarias.
- **Óptimos y respaldos.** Con shocks coincidentes se comprobaron las igualdades de MS y REL-EVAL y el contraejemplo TS. Se forzó falta de saldo en el LP y en la predecisión. El respaldo produjo ventas verificadas con el shock y el inventario reales. La suite mantuvo la prueba de dominancia matemática H4.1.
- **Replay de apertura.** Se releyeron las 15 trayectorias de un periodo y las 6 posdecisiones LP. Se verificaron 6.144 precios contra los nodos de origen. Se observaron cero respaldos. [Verificación de archivos](../rh_h42/results/opening/validation.json)

## Apertura S4 y comparación con H4.1

Cada fila de U00 compara las tres posdecisiones a partir del mismo precio, pedido y preplan. Las cifras de beneficio son flujos realizados del primer periodo. Cada tiempo de posdecisión incluye sus verificaciones. En el ensamblaje directo incluye la selección, construcción del subárbol y ajuste de factibilidad.

| Método | Beneficio directo | Beneficio LP subárbol | Beneficio H4.1 | Tiempo directo, s | Tiempo LP subárbol, s | Tiempo H4.1, s |
|---|---:|---:|---:|---:|---:|---:|
| MS-RH | 367,73 | 863,39 | 382,78 | 0,041 | 0,313 | 2,068 |
| TS-RH | 474,29 | 670,39 | 616,26 | 0,083 | 0,297 | 4,194 |
| REL-EVAL-RH | 368,87 | 861,88 | 749,65 | 0,044 | 0,245 | 3,628 |

En esa apertura, los tres LP sumaron 0,86 s de posdecisión frente a 9,89 s en H4.1, una reducción observada del 91 %. En U11, el LP subárbol produjo respectivamente 673,76, 822,61 y 673,76 frente a 106,26, 255,11 y 106,26 con ensamblaje directo, con tiempos LP de 0,35, 0,25 y 0,23 s. El contraste con H4.1 corresponde a un único shock U00. Las diferencias de beneficio son diagnósticas. La reoptimización completa H4.1 usa su propio árbol posdecisión de 256 hojas, mientras H4.2 reutiliza una rama de 128 hojas de la predecisión común. [Resumen de apertura](../rh_h42/results/opening/summary.json)

## Piloto de 30 periodos

| Ambiente | Método | Beneficio total | Beneficio por periodo | Fill rate | Predecisión total, s | Posdecisión total, s |
|---|---|---:|---:|---:|---:|---:|
| U00 | MS-RH | 12.228,17 | 407,61 | 0,354 | 167,1 | 19,1 |
| U00 | TS-RH | 12.211,55 | 407,05 | 0,318 | 275,0 | 16,6 |
| U00 | REL-EVAL-RH | 12.257,11 | 408,57 | 0,524 | 237,0 | 16,8 |
| U11 | MS-RH | 10.864,61 | 362,15 | 0,359 | 183,4 | 19,4 |
| U11 | TS-RH | 10.862,47 | 362,08 | 0,332 | 271,7 | 16,4 |
| U11 | REL-EVAL-RH | 10.735,67 | 357,86 | 0,446 | 236,4 | 16,0 |

Se ejecutaron seis trayectorias de método y se resolvieron 180 LP posdecisión, todos verificados y sin respaldo. Al releer los archivos se comprobaron 92.160 precios contra sus nodos originales. Se conservaron las 256 hojas predecisión y las 128 posdecisión en las 30 ventanas, con igualdad de hashes y nodo seleccionado entre métodos para cada ambiente y periodo. El resumen y las trazas incluyen ingresos, compras, holding, ventas, estado final y pipeline, motivos de respaldo y datos nativos de CPLEX. Las diferencias pareadas MS menos TS fueron 16,62 en U00 y 2,14 en U11. Hay una trayectoria realizada por ambiente. [Resumen de 30 periodos](../rh_h42/results/thirty_periods/summary.json) · [Trazas comprimidas](../rh_h42/results/thirty_periods/traces.json.gz)

## Estimación de esfuerzo

El piloto de 30 periodos tardó 297 s de reloj con seis trabajadores. Acumuló 1.475 s de tiempo de fase entre las seis corridas, de los que 104 s correspondieron a la posdecisión. Como referencia, una campaña de S4 que mantuviera este diseño con 100 trayectorias por ambiente y los tres métodos requeriría unas 41 horas-proceso si reprodujera los tiempos del piloto. Con 12 procesos de un hilo, la proyección ideal sería unas 3,4 horas de reloj. Es una extrapolación de dos realizaciones con gap MIP del 1 %. Debe actualizarse con más trayectorias y con los gaps y presupuestos que se definan para la campaña.

Para dimensionar el peor régimen nominal, 100 trayectorias por ambiente, 30 periodos, dos ambientes y tres métodos generan 18.000 iteraciones. Si cada una agotara 900 s de predecisión y 900 s en el LP, serían 9.000 horas-proceso o 750 horas a ocupación plena de 12 procesos, antes de contabilizar el condicionamiento y los posibles excesos. La campaña de producción queda pendiente de autorización.

Las soluciones completas de apertura se conservan en los archivos firmados del repositorio. Los planes completos de 30 periodos se guardan en la salida local del piloto. Las trazas entregadas preservan los ledgers realizados, la correspondencia de nodos, los precios fijados, las fases y certificados. [Reproducción](../rh_h42/README.md)
