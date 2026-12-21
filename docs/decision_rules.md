# Reglas de decisión para precios — especificación H3.3

**Proyecto:** ATO-Pricing. **Versión:** 2.0, 21 de diciembre de 2026.

**Estado:** especificación acordada de las cuatro familias; implementación y evidencia LDR pendientes. El trabajo de Vicente Arce constituye la base de la contribución científica del proyecto, que se busca consolidar, validar y eventualmente extender. No es un benchmark externo. La novedad frente a la literatura y las ventajas computacionales se establecerán con evidencia, no por comparación con Vicente.

## 1. Diseño factorial

| | Vectorial (V, original) | Escalar (S, extensión) |
|---|---|---|
| Exógena (E) | E-LDR-V | E-LDR-S |
| Exógena + inventario (SD) | SD-LDR-V | SD-LDR-S |

El objetivo es eliminar las variables binarias de selección de precio del entrenamiento LDR, no solamente restringir sus decisiones. No imponer argmax mediante indicadores binarios, ni discretizar los coeficientes de estado para facilitar la resolución. Una reproducción diagnóstica de un método legado que sí use binarias se identifica aparte.

Las LDR parametrizan únicamente precios. Compras y ensamblaje siguen siendo adaptativos. La comparación principal ejecuta el mismo catálogo discreto en las cuatro familias y las referencias MS/TS; un estudio adicional puede admitir precios continuos y debe identificarse como cambio de dominio.

## 2. Información y características comunes

Sea n un nodo predecisión de periodo t, m un hijo post-hazard, \(\pi_n,\pi_m\) sus probabilidades. La información y la física son las de [information_structure.md](information_structure.md) y [mathematical_model.md](mathematical_model.md).

\[
\phi_n=\Phi_t(\xi_1,\ldots,\xi_{t-1}),\qquad \xi_\tau=(\varepsilon_\tau,\delta_\tau,L_\tau).
\]

Inicialmente usar historia completa admisible, todas las delta por producto y L por componente, sin columnas futuras. Intercepto único por salida, producto y periodo. Escalas fijas, documentadas y congeladas, compartidas entre familias; las características de raíz pueden ser vacías. La historia de una ventana rolling horizon incluye el prefijo observado y usa periodos absolutos. No introducir identificadores de escenarios ni shocks contemporáneos.

\[
B_{in}=I_{i,\mathrm{prev}(n)}+R_{in}.
\]

B es inventario disponible propio tras recepciones y antes de precio/pedido y ventas. L≥1; las recepciones actuales provienen de pedidos anteriores anunciados. No usar inventario final actual ni estados de otra política. La física sigue incluyendo pipeline por fecha de llegada. Su incorporación explícita en las reglas, memoria limitada, agregación y estado sin historia se posponen. La observación completa de las primitivas, incluso lead times potenciales con pedido cero, es una convención v0.

Con J productos, I componentes y T periodos, una salida escalar con historia completa tiene \(J[T+(1+J+I)T(T-1)/2]\) parámetros nominales; la salida vectorial multiplica por K si todos tienen K precios. Las restricciones del simplex y dependencias lineales pueden reducir grados de libertad. No equiparar parámetros nominales con tamaño total o tiempo de solución.

## 3. Reglas vectoriales: consolidación del legado

Sea \(P_{jk}\) el precio candidato k. En E-LDR-V:

\[
\lambda_{jnk}=\alpha_{jtk}+\beta_{jtk}^{\top}\phi_n .
\]

En SD-LDR-V:

\[
\lambda_{jnk}=\alpha_{jtk}+\beta_{jtk}^{\top}\phi_n+\gamma_{jtk}^{\top}B_n.
\]

Los coeficientes son comunes a los nodos del mismo producto y periodo. Desde H3.4.0 se imponen las identidades globales de (14)–(15) del manuscrito y su extensión a inventario:

\[
\sum_k\alpha_{jtk}=1,\qquad
\sum_k\beta_{jtkq}=0,\qquad
\sum_k\gamma_{jtki}=0\quad\text{(SD)}.
\]

Estas identidades dan suma unitaria para cualquier historia y estado. En el árbol de entrenamiento se exige además no negatividad y se mantiene el acoplamiento con demanda:

\[
\lambda_{jnk}\ge0,\quad\sum_k\lambda_{jnk}=1,\quad
0\le \bar y_{jmk}\le D_{jm}(P_{jk})\lambda_{jnk},\quad
y_{jm}=\sum_k\bar y_{jmk}.
\]

Ingresos \(\sum_kP_{jk}\bar y_{jmk}\) y costos físicos v0. E-LDR-V es un LP; SD-LDR-V contiene productos bilineales entre coeficientes y estados. Los pesos son variables relajadas, no probabilidades de precios ejecutados. El objetivo relajado no es el beneficio discreto de la regla.

Para ejecutar, calcular pesos con características propias y seleccionar argmax con desempate al menor precio dentro de tolerancia. Se registran por separado el residuo de suma y las violaciones de no negatividad. La no negatividad puede fallar fuera del árbol incluso con las identidades globales. Los artefactos históricos se pueden leer y diagnosticar con la misma API. La transformación opcional que resta a cada peso el mismo exceso de suma dividido por el tamaño del catálogo conserva sus diferencias y argmax. Se aplica solo en diagnósticos explícitos. El beneficio del árbol al fijar un calendario SD proyectado pertenece a ese calendario. La ejecución SD recalcula el precio sobre cada estado propio.

### 3.1. Resolución de SD-LDR-V

Auditar manuscrito, AF-EVAL e IH del código legado (incluidos posibles cambios de master y uso de binarias). Identificar diferencias de demanda, información, estado, función objetivo y garantías. No llamar reproducción exacta a una modificación. Si la reproducción necesita un maestro binario, queda como diagnóstico separado, no método principal sin binarias.

**SD-LDR-V-AO** usa dos LP alternados con las identidades del simplex. El bloque A comprueba también las sumas de los gamma fijados:

- A: fijar gamma; optimizar alpha, beta, lambda, pedidos, ventas e inventarios. Los productos gamma B son lineales.
- B: fijar B en todos los nodos a los valores del incumbente; optimizar alpha, beta, gamma, lambda y operaciones compatibles con esos B. Los productos gamma B son lineales.

Inicializar desde E-LDR-V (gamma=0). Mantener todas las restricciones originales. Cada cambio de bloque debe preservar el incumbente factible; si se resuelven los LP correctamente, el objetivo relajado no decrece. Guardar coeficientes y trayectoria de la mejor solución, comprobar residuos bilineales y evaluar fuera del solver. La alternancia puede estancarse, especialmente con gamma=0, características colineales o B fijados; no certifica optimalidad global ni mejora estricta. Registrar empates, inicializaciones y parada; posibles reinicios se seleccionan sin usar test.

**IH-V-MANUSCRIPT-v0** adapta el algoritmo 2. Su LP de pricing pondera ventas fijas con los precios y pesos y su LP de operaciones aplica demanda con los pesos fijados. La característica de inventario se toma de la disponibilidad de la vuelta anterior. **IH-V-LEGACY** usa un maestro con cortes y selectores y se conserva como referencia estática. [Reconstrucción y contraste](h3_3_audit_report.md)

## 4. Reglas escalares: extensión metodológica

\[
p^E_{jn}=\alpha_{jt}+\beta_{jt}^{\top}\phi_n,\quad
p^{SD}_{jn}=\alpha_{jt}+\beta_{jt}^{\top}\phi_n+\gamma_{jt}^{\top}B_n.
\]

En entrenamiento continuo: \(p_j^{min}\le p_{jn}\le p_j^{max}\).
Demanda \(D_{jm}(p)=\max(0,A_{jm}-b_{jm}p)\), con \(A_{jm}=\varepsilon_m a_j+\delta_{jm}\), \(b_{jm}=\varepsilon_m b_j>0\). Ventas \(0\le y_{jm}\le D_{jm}(p_{jn})\). Ingresos reales de ese modelo continuo \(p_{jn}y_{jm}\); no usar una combinación ponderada de precios discretos. Mantener p como variable explícita para evitar términos trilineales al sustituir la regla SD.

En evaluación discreta, proyectar al precio más cercano (saturación en extremos, empate al menor precio); registrar precio latente y distancia de proyección. Para evaluación continua, una saturación fuera de cotas modifica la regla afín y debe documentarse. No usar el óptimo MILP discreto como cota para entrenamiento continuo.

### 4.1. E-LDR-S

Si la demanda bruta es no negativa en todo el intervalo de cada nodo, todas las restricciones son lineales y el objetivo cuadrático no convexo. CPLEX 22.1.1 admite QP no convexo con restricciones lineales y optimalitytarget=3; verificar en entorno local y reportar el certificado real. No extrapolar a restricciones cuadráticas no convexas.

Alternancia LP: con precios fijos, operaciones LP (incluido recorte exacto). Con operaciones fijas, precios y coeficientes LP; para cada venta fijada positiva imponer \(p\le(A-\bar y)/b\), mientras una venta cero no exige esa restricción por el recorte. Ambos bloques conservan el incumbente. No afirmar optimalidad global.

### 4.2. SD-LDR-S

Productos \(p y\) en objetivo y \(\gamma B\) en la regla: QCQP no convexo general bajo demanda bruta no negativa. Con precios y coeficientes fijados, el problema operacional es LP con la regla imponiendo restricciones sobre B; con operaciones fijadas, el problema de precios es LP. La primera alternativa puede restringir en exceso los estados. Con solo coeficientes fijados, p y B pueden variar juntos y se obtiene QP no convexo (si no hay recorte activo). Explorar calidad y tiempo, no prometer que CPLEX admite el QCQP general.

### 4.3. Cotas convexas a partir de ventas perdidas

En regiones de demanda bruta no negativa, \(u=A-bp-y\ge0\). Por tanto:

\[
py=Ap-bp^2-pu,\quad
Ap-bp^2-Uu\le py\le Ap-bp^2-\ell u
\]

para \(\ell\le p\le U\). E-LDR-S permite QP convexos de cota inferior/superior (maximización de objetivo cóncavo). Evaluar soluciones factibles con ingresos reales para mejorar LB. La diferencia superior puntual es \((p-\ell)u\); se reduce al estrechar intervalos. Para SD con gamma variable siguen existiendo restricciones bilineales; no declarar convexidad del modelo completo. Si una aproximación se usa en alternancia, aceptar únicamente mejoras del objetivo real o demostrar monotonía.

Demanda recortada: estas expresiones no se aplican sin más a intervalos que crucen \(A/b\). En región de demanda cero, ventas cero; subdividir por puntos de ruptura o construir una relajación válida. Probar primero casos sin recorte y luego el dominio general, sin modificar silenciosamente la ley de demanda.

## 5. Descomposición y optimización global — extensión futura

Fijar coeficientes/precios y obtener LP no basta para Benders clásico. En el subproblema de operaciones, p afecta simultáneamente objetivo y RHS; la factibilidad dual depende de p y un multiplicador obtenido en un precio no necesariamente da un corte válido para otro. Ejemplo: una unidad de stock para dos periodos con precio actual p y futuro fijo 3 produce valor max(p,3), no cóncavo. Alternancia de LP no equivale a Benders exacto.

Dos rutas candidatas para cotas globales:
- Lost sales: dentro de caja de precios, usar cota superior \(Ap-bp^2-\ell u\). Separar ingresos potenciales cóncavos al maestro (QP o tangentes superiores LP) y pérdidas/costos con coeficiente fijo al subproblema LP. El precio afecta RHS y no el objetivo del subproblema; los cortes duales son válidos dentro de la caja. Evaluar un precio candidato con ingresos reales.
- McCormick: introducir \(r=py\) y, para SD, \(v=\gamma B\); envolver productos con cotas válidas. Las relajaciones LP pueden descomponerse dentro de cada caja; ramificar sobre intervalos continuos para reducir errores. No confundir envolventes con igualdades exactas.

La convergencia global requiere dominios/cotas válidas, particionamiento convergente y recuperación de soluciones factibles; especialmente para SD, las cotas sobre coeficientes continuos y la recuperación factible aún requieren derivación. No prometer certificados antes de demostrar estos elementos. Referencia algorítmica a examinar: Haering et al., OR Spectrum (2024), [DOI](https://doi.org/10.1007/s00291-024-00799-3). Implementación especializada pospuesta hasta H5 si los resultados la justifican.

### Cotas físicas y económicas

Para precios no negativos acotados, árbol finito y costos de compra positivos, sea \(\bar R=\sum_m\pi_m\sum_j\max_{p\in[p_j^{min},p_j^{max}]}pD_{jm}(p)\). Si LB es el beneficio de una solución factible de la misma formulación, cualquier solución con objetivo ≥ LB satisface \(x_{in}\le(\bar R-LB)/(\pi_nc_i)\) para masas positivas y restantes costos no negativos. Para objetivos relajados V, usar una cota de ingresos válida para esa relajación y su propio incumbente. De estas cotas se deducen cotas para B y pipeline; pueden ser débiles. No imponer capacidades arbitrarias ni usar máximo observado como cota global. La dominancia de pedidos excesivos no se transfiere automáticamente a SD. Las cotas del árbol no son cotas OOS. Las cotas de coeficientes de estado permanecen abiertas.

## 6. Entrenamiento versus ejecución y garantías

Mantener cuatro niveles separados: objetivo de entrenamiento; verificación de coeficientes y solución; beneficio discreto reoptimizado cuando corresponda; beneficio causal OOS. Para V, la relajación libre de MS-TREE acota superiormente el óptimo relajado de las reglas que son sus restricciones; MS-TREE entero no es cota superior de objetivos relajados. E está contenida en SD de la misma representación cuando gamma=0 permitido y demás dominios iguales, pero los incumbentes heurísticos no certifican el óptimo SD. S continuo y V relajado no tienen una relación general de dominancia. No trasladar relaciones de entrenamiento a OOS.

Los empates de entrenamiento dentro de `1e-7` conservan la referencia verificada con gamma cero cuando está entre los mejores candidatos. Para los demás empates se usa el orden lexicográfico del identificador. Esta convención provisional usa exclusivamente entrenamiento. Un incumbente conjunto puede certificarse mediante una cota externa válida del mismo dominio.

Si la matriz de historia con intercepto tiene rango fila completo en cada etapa, E puede representar cualquier tabla admisible del árbol. Para V se ajustan los primeros \(K-1\) pesos y se define el último como uno menos los demás. Para S se ajusta cada tabla de precios continuos en su intervalo. Bajo los mismos dominios y con coeficientes libres, el rango completo da igualdad de los óptimos E/SD dentro de cada representación. Véanse la demostración, el diagnóstico de rango y los límites de transferencia de cotas en [validación H3.4.0](h3_4_0_correction_validation_report.md).

El controlador [evaluation_framework.md](evaluation_framework.md) usa información causal, horizonte restante, estados propios y coeficientes congelados. E permite fijar precios futuros a partir de historias; SD requiere que el selector futuro sea consistente con estados endógenos o una aproximación explícita de continuación. Esta última debe validarse, no puede sustituirse por precios libres ni inventarios de entrenamiento. No exigir ausencia de binarias en un controlador discreto exacto si ello no se ha demostrado; el objetivo de ausencia de binarias se refiere al entrenamiento LDR. Evaluación completa se pospone a H3.3.5 cuando el controlador esté definido para las cuatro.

## 7. Literatura y preguntas abiertas

Bodur y Luedtke (2022), [DOI](https://doi.org/10.1007/s10107-018-1339-4): parametrización parcial y recourse; no equivale a precio afín en estado endógeno. Bertsimas y Georghiou (2018), [DOI](https://doi.org/10.1007/s10107-017-1135-6): reglas binarias, no justificación de relajación+argmax; no adoptar scores con binarias. See y Sim (2010), [DOI](https://doi.org/10.1287/opre.1090.0746): referencia para reducción de dimensión, no equivalencia de memoria truncada. Goulart et al. (2006), [DOI](https://doi.org/10.1016/j.automatica.2005.08.023): equivalencias bajo hipótesis de sistemas lineales, no trasladables automáticamente a ATO. Véase [sources_and_audit.md](sources_and_audit.md) para alcance de la revisión. Las derivaciones y algoritmos candidatos de esta especificación no constituyen una revisión exhaustiva de originalidad.

Preguntas: efecto de inventario dentro de V y S; efecto de representación dentro de E y SD; calidad de proyección; esfuerzo de entrenamiento y ejecución; extensión posterior con pipeline, memoria y agregación. Estudiar primero casos pequeños y no inferir dominancia OOS. La versión anterior de este documento queda disponible en el historial Git (74ccb0ac); las propuestas de scores discretos y grillas de coeficientes no gobiernan el encargo actual.

## 8. Secuencia y aceptación

H3.3.1–H3.3.4 desarrollaron las cuatro formulaciones y H3.3.5 validó su ejecución causal. H3.4.0 consolida las identidades vectoriales, la selección y la referencia IH. Se verifican física, información, coeficientes, restricciones, objetivo y ausencia de binarias de pricing en el entrenamiento LDR. [Validación H3.4.0](h3_4_0_correction_validation_report.md)
