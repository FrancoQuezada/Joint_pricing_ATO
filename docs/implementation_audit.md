# Auditoría de implementación H0–H2

8 de diciembre de 2026 · Especificación v0 de ATO-Pricing.

## Destino y fuentes

| Evidencia | Resultado |
| --- | --- |
| Destino | `/home/franco/Documentos/GitHub/ATO_Pricing_Cplex` contenía el paquete documental. `git status` devolvió código 128 porque la carpeta carecía de metadatos Git. Se eligió añadir un núcleo separado en esa carpeta sin inicializar otro repositorio. Las 13 entradas de `MANIFEST.sha256` conservaron sus sumas. |
| Referencia pública | `varce104/ATO_PRICING`, rama `main`, commit `caf8ea9c991e2a98dcf46cfaf782e9dc8965e733` del 26 de octubre de 2026. Inspección en un clon temporal de solo lectura para el proyecto. Los seis blobs de la auditoría preliminar coinciden con este commit. |
| Legado local | `../ATO_PRICING`, rama `main`, commit `a366fcc1b5c07e179f12cbfc46a5e48b15204619` del 3 de diciembre de 2026. Árbol limpio antes y después de la auditoría. Su código relevante tiene diferencias respecto de la referencia pública. |
| Manuscrito | PDF de 35 páginas, SHA-256 `f6e8a8d99a1c7717e96e2db19c2e7eb3d3d2678393f54644bed32ef6a77c18ca`. Se contrastaron las pp. 6–14, incluidas las ecs. (1)–(16), y se revisó visualmente la figura 2. |
| README adjunto | Referencia histórica de dependencias y organización. Por ejemplo, el ejemplo de ramificación usa una lista de longitud `T-1` y la estructura descrita difiere del inventario de archivos del commit público. |

Fuentes de esta revisión. [Manuscrito](../references/Manuscrito_VicenteArce.pdf) · [README adjunto](../references/README_legacy_attached.md) · [Commit público](https://github.com/varce104/ATO_PRICING/tree/caf8ea9c991e2a98dcf46cfaf782e9dc8965e733) · [Auditoría preliminar](sources_and_audit.md)

Las instancias V01–V11 se construyeron a partir de los oráculos del plan. El ejemplo usa parámetros explícitos propios y una BOM de tres componentes y dos productos con un componente común. Su procedencia es la configuración del ejemplo. [Plan de validación](validation_plan.md) · [Fixtures](../tests/fixtures.py) · [Configuración del ejemplo](../configs/minimal.json)

## Correspondencia con el manuscrito

| Fuente | Implementación y clasificación |
| --- | --- |
| Sec. 3.1, figura 2 y ecs. (5)–(7) | Compras y precios comparten un nodo previo con historia hasta $t-1$. Ensamblaje y ventas usan el nodo posterior con historia hasta $t$. Los nodos sustituyen las igualdades por hoja de la formulación original. Es un cambio de representación si las particiones informativas coinciden. |
| Secs. 3.1–3.2 y ec. (4) | La condición acumulada $\tau+L\le t$ del PDF se expresa mediante la recepción puntual $\tau+L=t$ y un balance recursivo. La suma de los balances cancela inventarios intermedios y recupera la ec. (4) con pipeline inicial vacío. Ambos balances permiten cruces de órdenes. |
| Ecs. (1), (12) | Ingresos por ventas, compras al emitir y holding al cierre incluso en $T$. La masa de un nodo es la suma de las masas de sus hojas descendientes, por lo que reagrupar las contribuciones por nodo conserva el objetivo. La contabilidad v0 explicita el valor terminal cero. |
| Ecs. (2), (3), (10)–(11) | Con precio único binario, la demanda tabulada acota la venta del precio elegido y fuerza a cero las otras ventas. Cuando la expresión bruta es no negativa, el recorte es inactivo y se recupera la cota del PDF. V08 confirma la diferencia cuando la expresión bruta es −2. Las grillas y parámetros por producto generalizan la grilla común del PDF. |
| Ecs. (8)–(9) | Pedidos, ventas desagregadas, ensamblaje e inventarios continuos no negativos. Solo la selección de precio tiene dominio binario. |
| Figura 2, lead times y observación | La cronología de demanda respalda DHD. El momento exacto del anuncio de $L$ y la observación completa de los shocks se explicitan como convenciones v0. La señal de $L$ se observa incluso con pedido cero. El inventario para una eventual decisión basada en estado será la disponibilidad previa a ventas. |
| Ec. (4), condiciones iniciales | $I_0$ mide stock físico antes de las llegadas de $t=1$. Los pedidos iniciales pagados se guardan por componente y fecha absoluta, incluso fuera del horizonte. Los balances incorporan una sola vez cada recepción. Es una convención v0 que extiende el caso de la ec. (4). |
| P. 8 y ecs. (13)–(16) | Quedan abiertas la definición de benchmark TS ejecutable y la formulación de LDR. Optimizar conjuntamente coeficientes continuos y estados continuos endógenos puede generar restricciones bilineales. La heurística de estados de iteraciones previas del PDF requiere su propia auditoría. |

La correspondencia económica se prueba con V01–V07 y V09 en el dominio de demanda bruta no negativa. V08 aísla el supuesto v0 de recorte total. [Modelo v0](mathematical_model.md) · [Convenciones](decisions.md) · [Validación observada](baseline_validation_report.md)

## Legado y efecto sobre la migración

| Punto auditado | Evidencia y clasificación |
| --- | --- |
| Primer shock y grupos de decisiones | En ambos commits, `data/generator.py:26–35,55–66,75–86` genera cada shock con los grupos vigentes y multiplica los grupos al terminar el periodo. `MS_linear` fija $x,w$ con los grupos antes de esa multiplicación y fija $y$ con los grupos posteriores (público 86–106, local 89–112). Ante una ramificación inicial efectiva, las decisiones pueden usar una partición un periodo adelantada. Es un error demostrado respecto de DHD. El generador produce un solo shock inicial común incluso con primer factor mayor que uno. |
| Significado de branching | El legado rellena sufijos con 1. Con `S=prod(branching)` y un factor terminal mayor que 1, el último factor separa etiquetas sin un nuevo shock que distinga esas hojas. El nuevo contrato pide $T$ factores de hazard, incluido $t=1$, y combina repeticiones observables. Un factor 1 en una aproximación muestreada representa una sola realización condicional. |
| Recepciones | Ambos `MS_linear` usan $\tau+L\le t$ en un balance acumulado. La fecha es correcta para $L\ge1$. El balance recursivo v0 cambia la representación, usa igualdad de fecha y preserva cruces. El generador heredado permite el valor 0 según las cotas solicitadas y redondea una media muestral si se activa `det` (80, 88–94). La nueva distribución valida $L\ge1$ y configura un caso determinista con un átomo de masa uno. |
| Demanda | `delta_ms` usa `max(0, gauss(...))` (60), una normal rectificada con masa en cero cuando la varianza es positiva. En el commit público `data/demand.py:39–44` aplica además un recorte distinto, sobre la demanda total. El `MS_linear` local (25–27) y el PDF usan demanda bruta. V0 conserva el recorte total de la versión pública y usa delta normal sin rectificación individual en el caso IID. |
| Semillas y probabilidades | En ambos commits `extract_params` pasa la misma semilla de configuración a los tres generadores, que reinician `random`. La versión pública añade parámetros de demanda heterogéneos que, cuando se muestrean, dependen de esa semilla. `data/params.py:30–33,85–88` sobrescribe las semillas de BOM y costos con 6 y 5 en ambas copias. La separación por semilla es relevante para shocks y para parámetros heterogéneos en la copia pública. BOM y costos usan sus semillas fijas. `parametros` genera probabilidades equiprobables. V0 recibe pesos explícitos y registra los roles aleatorios por separado. |
| Pipeline e inventario inicial | El `MS_linear` público admite pipeline por componente y periodo y lo acumula una vez (47–83). Su helper `Rolling_horizon` lo calcula a partir de órdenes previas (196–205). El `MS_linear` local carece de ese parámetro y ambos extractores derivan el inventario inicial de un precio de referencia, aplicando recorte en el commit público. El nuevo $I_0$ y los compromisos de recepción son entradas físicas separadas. |
| Información en rolling horizon | En el commit público, `_window_data_resampled` copia los shocks realizados de demanda y lead time en el primer periodo de la ventana (132–152) antes de resolver por $x,w$ (207–220). Eso da información actual a las decisiones previas bajo DHD. Su efecto en campañas históricas queda abierto. |
| TS y features | El `TS_linear` público fija compras y precios por periodo para todas las hojas, con ensamblaje por trayectoria. La descripción de p. 8 del PDF deja también pricing en recourse. En el commit público la segunda definición de `build_phi` (62–98) oculta a la primera y rellena con ceros las posiciones aún no observadas. Son hallazgos de representación y preguntas para H3. |

Código público fijado al commit inspeccionado. [Generador](https://github.com/varce104/ATO_PRICING/blob/caf8ea9c991e2a98dcf46cfaf782e9dc8965e733/data/generator.py) · [MILP y TS](https://github.com/varce104/ATO_PRICING/blob/caf8ea9c991e2a98dcf46cfaf782e9dc8965e733/models/linealization_prop.py) · [Demanda](https://github.com/varce104/ATO_PRICING/blob/caf8ea9c991e2a98dcf46cfaf782e9dc8965e733/data/demand.py) · [Extractor](https://github.com/varce104/ATO_PRICING/blob/caf8ea9c991e2a98dcf46cfaf782e9dc8965e733/data/extract.py) · [Parámetros](https://github.com/varce104/ATO_PRICING/blob/caf8ea9c991e2a98dcf46cfaf782e9dc8965e733/data/params.py) · [Ventanas](https://github.com/varce104/ATO_PRICING/blob/caf8ea9c991e2a98dcf46cfaf782e9dc8965e733/sol_approach/rolling_horizon.py) · [Features](https://github.com/varce104/ATO_PRICING/blob/caf8ea9c991e2a98dcf46cfaf782e9dc8965e733/data/phi_features.py)

### Diagnóstico mínimo del desfase

Se ejecutó únicamente el generador público en un intérprete separado, con $T=S=2$, branching `[2,1]`, un componente y un producto, semilla 6, epsilon uniforme en `[.8,1.2]`, delta normal rectificada con parámetros `(0,1)` y $L$ entero en `[1,3]`. El generador entregó estos triples $(\epsilon,\delta,L)$, redondeados.

| Periodo | Hoja 0 | Hoja 1 |
| --- | --- | --- |
| 1 | (1.117336, 0.499676, 3) | (1.117336, 0.499676, 3) |
| 2 | (1.128782, 0, 1) | (0.994014, 0, 2) |

La regla del MILP heredado deja libres $y_1^0,y_1^1$ entre ambos grupos unitarios y luego deja libres $x_2^0,x_2^1,w_2^0,w_2^1$, aunque las hojas tienen el mismo historial observable hasta $t=1$. Aplicar esa misma partición a los datos analíticos de V03 permitiría vender una unidad en $t=1$ solo si la demanda futura es cero, con valor $(4+10)/2=7$. El MILP causal resolvió V03 con valor 5. El valor 7 es un contrafactual analítico de la partición, y queda pendiente cuantificar el efecto en los resultados históricos. [Generador](https://github.com/varce104/ATO_PRICING/blob/caf8ea9c991e2a98dcf46cfaf782e9dc8965e733/data/generator.py) · [Agrupación del MILP](https://github.com/varce104/ATO_PRICING/blob/caf8ea9c991e2a98dcf46cfaf782e9dc8965e733/models/linealization_prop.py#L86-L106) · [V03](baseline_validation_report.md)

## Entorno comprobado

Se usaron CPython **3.10.12** en Linux x86-64, DOcplex **2.31.254**, API nativa `cplex` **22.1.1.0** y runtime **22.1.1.0**. Los dos paquetes Python ya estaban instalados para el usuario. Studio 22.1.1 estaba en `/opt/ibm/ILOG/CPLEX_Studio2211`, con ejecutable fuera de `PATH`. Se comprobó por separado la importación, la apertura del runtime y que el acceso permitido por la instalación bastaba para resolver un binario con DOcplex (óptimo 1) y un MILP nativo de 1001 binarias (óptimo 1001). El segundo ejercicio supera el límite de 1000 variables documentado para Community Edition. La prueba establece acceso efectivo en esta sesión. [Referencia de la API CPLEX](https://ibmdecisionoptimization.github.io/cplex-python-doc/) · [DOcplex y límite de Community Edition](https://github.com/IBMDecisionOptimization/docplex)

Se intentó crear un entorno aislado antes de encontrar los paquetes preinstalados. El intérprete carecía de `ensurepip`, de modo que se retiró la carpeta temporal y se usó la instalación existente sin reinstalar paquetes. DOcplex emitió advertencias de pandas sobre versiones de `numexpr` y `bottleneck`. Las resoluciones y exportación JSON concluyeron correctamente. Los comandos y los metadatos de resolución están en el informe. [Informe de validación](baseline_validation_report.md)

## Decisiones de implementación

- La configuración estructural usa datos explícitos. Las semillas de instancia, entrenamiento, validación, test y planificación son enteros distintos. El ejemplo consume solo la de entrenamiento. Para cada semilla de muestreo se derivan flujos para epsilon, delta, lead times y distribuciones conjuntas finitas con SHA-256 del identificador de flujo y la semilla. Se utiliza `random.Random` local.
- El árbol exacto admite una ley condicional que recibe únicamente el prefijo observado. Al importar caminos con probabilidades, suma la masa de cada prefijo común y conserva la mezcla de continuaciones. El árbol aproximado IID asigna peso $1/b_t$ a cada extracción por padre y suma los pesos de observaciones repetidas.
- El MILP usa la cota de demanda de cada precio y evento. El verificador consume decisiones exportadas y usa un calendario de recepciones y beneficio acumulado por trayectoria, ponderado por la masa de la hoja. La función de demanda es compartida y sus valores se prueban contra oráculos.
- El certificado de CPLEX se refiere a cada árbol finito bajo v0. Persisten la observabilidad idealizada, la sensibilidad a un árbol pequeño y la necesidad de validar políticas ante trayectorias externas al árbol. El informe de validación delimita la evidencia y el siguiente encargo. [Informe de validación](baseline_validation_report.md)
