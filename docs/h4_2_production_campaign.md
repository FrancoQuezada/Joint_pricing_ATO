# Preparación de la campaña de producción H4.2

El diseño parte del controlador validado en `464c225` y del piloto archivado en `6fe2fd2`. Se prepararon las entradas, la ejecución, la recuperación y el análisis. La campaña de producción está pendiente de lanzamiento manual. [Configuración](../configs/h4_2_production.json) · [Manifiesto de casos](../rh_h42/production/data/instances.json) · [Comandos](../rh_h42/production/README.md)

## Diseño y comparabilidad

Se usan S4, cinco componentes, cuatro productos, diez precios por producto, H=8, N=30 y W=1. Se comprobó igualdad exacta de los parámetros físicos, económicos y de las leyes U00 y U11 con los `config.json` de S4 de la fuente oficial c2. La simulación amplía únicamente el horizonte realizado. La política y el modelo son los de H4.2. Se conserva el objetivo v0 con valor terminal cero.

| Celdas | Ambiente | B pre | Raíces de shock | B post | Réplicas por celda |
|---|---|---:|---:|---:|---:|
| C01 / C04 | U00 / U11 | 128 | 2 | 64 | 10 |
| C02 / C05 | U00 / U11 | 256 | 2 | 128 | 10 |
| C03 / C06 | U00 / U11 | 512 | 4 | 128 | 10 |

La ramificación B128 termina en 1, por lo que su última etapa tiene un shock hipotético por historia. B256 es binaria y B512 duplica la ramificación binaria en raíz. Las cantidades de hojas se mantienen por toda la trayectoria incluso si una ventana se extiende más allá de N. El plan completo se conserva en memoria mientras se condiciona la posdecisión. Se archiva el árbol original por instancia y periodo, y el checkpoint conserva la selección, su distancia, el hash condicionado y la correspondencia de nodos.

Se generan 20 paneles realizados, uno por ambiente y réplica. Cada panel se reutiliza por los tres métodos y los tres tamaños de árbol. Las semillas de planificación provienen de un flujo independiente y se comparten por réplica y periodo. Entre tamaños se reutiliza la semilla y el generador IID de H4.2. Esto comparte sorteos iniciales, pero el recorrido cambia con la ramificación y las hojas completas no son necesariamente anidadas. Entre U00 y U11 se transforman los mismos sorteos base según la ley de cada ambiente. Los pares son independientes entre réplicas. Las hojas y hashes comunes se comprueban en ejecución y cada política evoluciona con su propio estado.

Cada fase usa un reloj común de 900 s, con la alternativa de 1800 s. REL-EVAL-RH comparte el reloj predecisión entre ambos LP, el redondeo, la construcción y la verificación. La campaña conserva el umbral relativo de parada MIP del 1 % del piloto. Los estados de tolerancia de MIP quedan como incumbentes con su gap. La columna de óptimo certificado usa el estado nativo de CPLEX. Para REL-EVAL, solo se publica cota superior si el óptimo LP relajado se verificó. Cuando CPLEX carece de certificado de cota para un LP interrumpido, ese dato queda vacío. Con cota superior disponible y proyección verificada se publica el gap de la solución discreta por separado. Con cota igual a cero se conserva la diferencia absoluta. Los nodos B&B corresponden únicamente a resoluciones que usan ese backend.

## Ejecución y recuperación

El lanzador crea hasta 12 procesos de instancia. Cada proceso ejecuta secuencialmente MS-RH, TS-RH y REL-EVAL-RH con un hilo CPLEX y un hilo de las bibliotecas numéricas. No se fija límite artificial de memoria. El monitor consulta RSS vivo y pico RSS acumulado por proceso. La duración de fase se registra por intento y, por separado, se mide la verificación adicional del ledger.

Por cada método y periodo se verifica el ledger con el verificador v0, incluido el pipeline a la apertura, y se comprueba que las resoluciones posdecisión recibidas sean LP puros. Se escribe un checkpoint atómico encadenado al hash del checkpoint anterior. El archivo de árbol común es también atómico y puede verificarse al ejecutar el siguiente método. Las firmas ligan las entradas al código, protocolo y runtime. Cada archivo completo de método se valida contra su último checkpoint. Los bloqueos de campaña e instancia previenen solapes. Al retomar, el simulador inicializa stock, pipeline e historia desde el último periodo verificado y optimiza a partir del siguiente. La contabilidad del prefijo se verifica y se usa una sola vez. Los periodos que carecen de plan predecisión válido se registran con el respaldo correspondiente y ausencia de LP cuando proceda.

El monitor estima el saldo por método y celda usando tiempos de iteración observados. Para grupos aún sin ninguna observación usa la extrapolación central del piloto. La consolidación emite el estado de las 180 ejecuciones y, para cada ejecución completa compatible, el ledger, los intentos de solución y los indicadores de trayectoria y periodo. Al finalizar, el lanzador consolida resultados disponibles. El comando de consolidación también puede ejecutarse por separado.

## Análisis

El indicador principal es el beneficio medio por periodo de la trayectoria de 30 periodos. Se informan también beneficio acumulado, servicio, ventas perdidas, inventario, compras, precios y pipeline terminal. El diagnóstico de inicialización y cierre compara los cinco primeros y últimos periodos. Para incertidumbre, métodos y tamaños de árbol, se calculan diferencias trayectoria por trayectoria y un intervalo t pareado al 95 % sobre esas diferencias. Los porcentajes de beneficio y los contrastes de escenarios usan la base absoluta de la condición de referencia. El ahorro relativo de REL-EVAL se calcula como `100 × (tiempo MS − tiempo REL) / tiempo MS`. Un denominador cero deja el porcentaje vacío. Se publica el número de pares y se deja el intervalo vacío cuando hay menos de dos. Los beneficios se comparan sobre simulación realizada. Los objetivos de planificación y gaps permanecen en su contexto de estado, árbol y formulación.

La salida contiene CSV y JSON de trayectorias, periodos, resoluciones, estado, resúmenes y contrastes, doce familias de figuras y un reporte Markdown y PDF. La carpeta de producción está separada de H4 c1, H4 c2, H4.1 y los pilotos H4.2. Los resultados históricos se consultan únicamente para validar la parametrización y estimar duración.

## Estimación de duración

El piloto de 30 periodos proporciona los tiempos observados en B256 pre y B128 post. Cada celda del estudio ajusta por separado la predecisión y la posdecisión. Se usa una escala base \(a\) y el multiplicador \((B/256)^\alpha\) para predecisión o \((B_{post}/128)^\beta\) para posdecisión. Los exponentes pre para MILP y para REL-EVAL, respectivamente, son 0,80 y 0,70 en el escenario optimista, 1,15 y 1,00 en el central y 1,80 y 1,35 en el conservador. La escala base es 0,80, 1,00 y 1,45 y el exponente post es 0,85, 1,00 y 1,35, respectivamente. Para un tamaño por debajo de la referencia se refleja el exponente respecto al central, de modo que el caso conservador también sea más lento que el optimista para árboles pequeños. Son supuestos de extrapolación, particularmente inciertos para B512. Los tiempos ideales con 12 procesos excluyen desequilibrios de carga, escritura y variación por contención.

| Escenario | Horas-proceso | Horas de reloj ideales, 12 procesos |
|---|---:|---:|
| Optimista | 9,93 | 0,83 |
| Central | 14,47 | 1,21 |
| Conservador | 27,84 | 2,32 |
| Nominal, 900 s por fase | 2.700 | 225 |
| Nominal, 1800 s por fase | 5.400 | 450 |

El nominal carga las dos fases de las 5.400 iteraciones y no incluye excesos del reloj ni escritura. El [desglose CSV](../rh_h42/production/duration_estimate.csv) contiene los tiempos observados y los extrapolados por método, B, ambiente y fase. Los archivos de resultados de producción se generarán tras el lanzamiento manual.

## Validación de infraestructura

- Se ejecutaron 124 pruebas y los 13 casos analíticos H2 con CPLEX. Los 13 alcanzaron sus óptimos y se verificaron por replay.
- Se generaron y enumeraron en seco los dos niveles de presupuesto. El nivel base contiene 60 instancias, 180 ejecuciones y 5.400 iteraciones previstas. El manifiesto base deja todas las ejecuciones pendientes.
- El smoke de 900 s utilizó doce instancias reducidas, 36 ejecuciones y 108 iteraciones, con semillas separadas. Se observaron doce trabajadores simultáneos. Cubrió todos los tamaños relativos de ramificación, hashes comunes y LP posdecisión sin enteras ni binarias. Un segundo smoke verificó nueve iteraciones con el presupuesto alternativo de 1800 s y el límite transmitido a CPLEX.
- Se forzó una interrupción después del primer checkpoint, se relanzó con el mismo lanzador y se verificó el prefijo y el pipeline. Una prueba rechaza corrupción del marcador de terminación y otra protege el bloqueo de instancia.
- En la raíz de smoke se produjeron CSV, JSON, 12 figuras PNG y PDF y reportes Markdown y PDF. [Evidencia técnica](../rh_h42/production/validation.json)
