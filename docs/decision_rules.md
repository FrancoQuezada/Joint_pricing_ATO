# Reglas de decisión para precios: especificación y revisión pendiente

**Proyecto:** ATO-Pricing. **Versión:** 0.1. **Fecha:** 8 de diciembre de 2026.

**Estado:** especificación de investigación para el hito H3. Este documento no certifica el código existente ni selecciona una formulación definitiva de SD-LDR. El primer encargo de CODEX se limita a H0–H2: auditoría, generador y modelo multietapa MILP de referencia. Las alternativas aquí descritas deben resolverse mediante evidencia matemática y pruebas pequeñas antes de incorporarlas. La cronología y el diseño v0 son propuestas de trabajo para coordinar los modelos; no se presentan como supuestos ya demostrados por el manuscrito ni como decisiones científicas aprobadas individualmente por el usuario.

## 1. Qué se comparará inicialmente

La primera comparación estudiará **reglas de precios** con dos conjuntos de características de la misma información disponible:

- **E-LDR:** regla afín en características de las perturbaciones exógenas ya observadas.
- **SD-LDR híbrida:** la misma regla, ampliada con características del estado físico que genera la propia política.

Ambas compartirán las características exógenas, su normalización, la representación del precio, el selector de precios discretos y el mecanismo causal que complete pedidos y ensamblaje. Este último se especifica en [evaluation_framework.md](evaluation_framework.md). Una regla de precios, por sí sola, no define una política ejecutable de todo el sistema ATO.

La SD-LDR híbrida responde a la pregunta de investigación «¿qué aporta incorporar el estado al precio?». Una regla que utilice solamente el estado es una posible ablación posterior; generalmente no contiene a la E-LDR como caso particular.

El README recibido describe una aproximación afín que relaja las variables de selección de precios. Esto es evidencia documental, no una inspección de la implementación. En H0 se identificarán las formulaciones y heurísticas existentes y sus supuestos. La auditoría matemática y computacional de las aproximaciones de precios y de la heurística iterativa corresponde a H3. Tampoco se presupone que una heurística sea necesaria: primero se clasificará el problema resultante.

## 2. Información disponible y cronología v0

La convención v0 debe ser idéntica en el generador, el MILP, las políticas y el simulador. Su definición de referencia se encuentra en [information_structure.md](information_structure.md). Se toma \(\mathcal F_{t-1}\) como la información disponible inmediatamente antes de las decisiones de precio y pedido del período \(t\): historia observada hasta el final de \(t-1\), acciones anteriores y estado físico derivado de ellas.

1. Al comienzo de \(t\) se reciben los pedidos anteriores que vencen en ese período. Si \(I_{i,t-1}\) es el inventario final del componente \(i\) y \(R_{it}\) su recepción actual, el inventario disponible es

   \[
   B_{it}=I_{i,t-1}+R_{it}.
   \]

2. Se seleccionan los precios \(p_t\) y los pedidos \(x_t\), antes de conocer las innovaciones de ese período. El controlador de pedidos respeta esta misma frontera de información; su coordinación con la regla de precios debe quedar definida en el protocolo de evaluación.
3. Después de emitir el pedido se revelan las innovaciones \(\xi_t=(\varepsilon_t,\delta_t,L_t)\), con \(L_{it}\geq1\). La demanda se obtiene con el precio elegido y las innovaciones del generador. La fecha de llegada del nuevo pedido queda entonces conocida.
4. El ensamblaje y la asignación del período pueden reaccionar a la demanda observada y a la información revelada en el paso anterior. Se calcula el inventario final \(I_t\), que será parte del estado del período siguiente.

Con esta convención, las recepciones actuales proceden de una cartera de pedidos con fechas de llegada ya conocidas. Incorporarlas en \(B_t\) no permite anticipar una perturbación nueva. El pedido emitido en \(t\) no está disponible para ensamblar en \(t\), porque su plazo es positivo.

**Supuesto de observación v0:** se observan completamente las innovaciones exógenas después de precio/pedido y antes del ensamblaje, además de la demanda realizada. Observar la demanda no implica automáticamente observar sus componentes aleatorios. Por ejemplo, si existe recorte de demanda, varias innovaciones pueden dar la misma demanda. La observación completa es una hipótesis explícita para la primera comparación y debe contrastarse con el legado en la auditoría. En v0 se revela el plazo potencial de todos los componentes, incluso cuando el pedido es cero, interpretado como una señal del proveedor. Observar plazos solamente de pedidos positivos sería una alternativa con observaciones dependientes de decisiones y exige otra especificación.

Las características exógenas permitidas para el precio de \(t\) tienen la forma

\[
\phi_t=\Phi_t(\xi_1,\ldots,\xi_{t-1};\text{datos conocidos}),
\]

y el estado puede incluir \(B_t\) y cantidades pendientes clasificadas por fecha conocida de llegada. No puede incluir el inventario final contemporáneo \(I_t\), las ventas de \(t\), \(\varepsilon_t\), \(\delta_t\) o \(L_t\) al decidir el precio. Todas las características deben llevar documentado su instante de observación.

## 3. Definición de las familias

Sean \(j\) un producto, \(t\) un período y \(s_t\) el vector de características físicas observables antes del precio. Una representación genérica es

\[
f^{E}_{jt}=\alpha_{jt}+\Beta_{jt}\phi_t,
\qquad
f^{SD}_{jt}=\alpha_{jt}+\Beta_{jt}\phi_t+\Gamma_{jt}s_t.
\]

El vector o escalar \(f_{jt}\) es una salida intermedia. El precio ejecutable pertenece al catálogo \(\mathcal P_j\) y se obtiene mediante un selector explícito:

\[
p_{jt}=\mathcal Q_{jt}(f_{jt}).
\]

La dimensión de \(f\) depende de la representación elegida en la sección siguiente. Los coeficientes pueden variar por producto y período, pero no por escenario dentro de una misma regla. Permitir coeficientes libres por escenario destruiría la interpretación de política común.

El estado \(s_t\) debe reconstruirse con las decisiones que realmente ha tomado esa política. No se utilizarán inventarios del MILP de referencia como si fueran estados de la SD-LDR. El estado mínimo propuesto para revisar es el inventario disponible y el pipeline por vencimiento; su suficiencia depende del modelo, de los costes, de las restricciones y de la cronología auditada.

Una característica no lineal predeterminada puede formar parte de \(\phi_t\) o \(s_t\), pero entonces la regla es afín en esas características, no necesariamente en las perturbaciones o inventarios originales. Esta diferencia debe aparecer en el nombre y la descripción de cada variante.

## 4. Tres representaciones posibles del precio discreto

| Representación | Definición y alcance | Riesgo que debe resolverse antes de compararla |
|---|---|---|
| Pesos continuos y proyección | Una salida por precio del catálogo, con restricciones de simplex durante el entrenamiento; después se elige un precio, por ejemplo mediante argmax. Es una candidata para reproducir y auditar la aproximación descrita en el README. | El óptimo del modelo relajado no es automáticamente el óptimo de la política discreta que se ejecuta. Hay que medir la pérdida de proyección y comprobar qué ocurre fuera de muestra si los pesos abandonan el simplex. |
| Puntuaciones afines por precio | Una puntuación por precio; se ejecuta el precio con mayor puntuación mediante una regla de desempate fija. No requieren una interpretación de probabilidad. | Las restricciones MILP deben representar el selector efectivo. Los empates pueden permitir elecciones arbitrarias en el entrenamiento que los coeficientes exportados no reproducen. |
| Precio latente escalar y cuantización | Una sola salida afín por producto y período; se transforma en un precio del catálogo mediante umbrales o distancia al precio más próximo. Reduce la cantidad de coeficientes de salida. | Introduce una clase diferente, con regiones ordenadas en el escalar latente. Deben fijarse los umbrales y su tratamiento en las fronteras. Su menor dimensión no demuestra que tenga la misma capacidad de decisión. |

La representación se escogerá después de auditar el modelo existente y realizar una prueba de consistencia. No se mezclará una E-LDR de pesos relajados con una SD-LDR de puntuaciones y se atribuirá toda diferencia al uso del estado. Cada comparación principal debe mantener el mismo selector y la misma representación.

La regla binaria de Bertsimas y Georghiou utiliza características indicadoras de regiones del espacio de incertidumbre y restricciones que garantizan acciones binarias. Es una referencia para construir reglas discretas; no constituye una justificación de la exactitud de relajar pesos y aplicar argmax posteriormente. Véase [BG18](https://doi.org/10.1007/s10107-017-1135-6).

## 5. Empates, tolerancias y políticas ficticias

Una formulación que imponga solamente

\[
w_{jkt}=1\;\Longrightarrow\;f_{jkt}\geq f_{j\ell t}
\quad\text{para todo }\ell
\]

no necesariamente representa una política determinista exportable. Si todas las puntuaciones son iguales, diferentes nodos del entrenamiento pueden elegir precios distintos aun teniendo la misma salida de la regla. El optimizador estaría utilizando libertad de decisión adicional al selector que se ejecutará después.

El mismo problema aparece cuando dos intervalos de cuantización son cerrados en una frontera compartida. Una salida exactamente en el umbral puede permitir acciones diferentes en distintos nodos.

Para aceptar una implementación se requieren cuatro elementos:

1. Una regla determinista de selección y desempate, documentada antes del test.
2. Una formulación de entrenamiento coherente con esa regla o una identificación explícita de la restricción adicional utilizada.
3. Tolerancias de resolución y evaluación que sean compatibles y estén registradas.
4. Una reproducción de todos los nodos de entrenamiento usando únicamente los coeficientes exportados, las observaciones permitidas y el selector ejecutable. Las acciones deben coincidir con las que el modelo declara.

Una desigualdad estricta sobre variables continuas no se representa exactamente sustituyéndola por un número positivo arbitrario. Exigir un margen mínimo entre puntuaciones puede ser útil, pero restringe la familia y debe declararse. Si los valores posibles pertenecen a un dominio discreto con separación mínima demostrada, esa estructura puede permitir una formulación exacta; debe probarse para el dominio concreto.

No se aceptará un buen valor objetivo como prueba de que una regla existe. La reproducción de las acciones es un criterio matemático y operativo de validez.

## 6. Por qué el estado puede introducir no convexidad

En el entrenamiento conjunto, los coeficientes \(\Gamma\) son variables de decisión y los inventarios o pedidos pendientes también dependen de decisiones. Aparecen productos como

\[
\Gamma_{ji,t}\,B_{it}.
\]

Si ambos factores son continuos y variables, el producto es bilineal. Una igualdad que lo define no es, en general, una restricción cuadrática convexa. Fijar alternativamente coeficientes y trayectorias puede producir una heurística útil, pero no proporciona por sí solo un certificado global del problema conjunto.

DOcplex/CPLEX no admite de forma general igualdades cuadráticas no convexas entre variables continuas. Un producto entre un coeficiente continuo y un estado continuo requiere analizar o reformular su estructura. La documentación de MIQCP precisa las clases aceptadas, y las capacidades para ciertos objetivos cuadráticos no convexos no eliminan esta limitación sobre restricciones. Véanse [IBM-DOCPLEX](https://ibmdecisionoptimization.github.io/docplex-doc/mp/creating_model.html) e [IBM-MIQCP](https://www.ibm.com/docs/en/icos/22.1.2?topic=smippqt-miqcp-mixed-integer-programs-quadratic-terms-in-constraints). H0 debe registrar la versión realmente instalada.

Esto **no prueba que la SD-LDR concreta sea intratable ni que necesite una heurística**. Obliga a examinar su estructura antes de prometer una solución óptima. El dominio base conserva cantidades continuas: no se cambiarán pedidos, ensamblaje o inventarios a enteros para facilitar un algoritmo. La alternativa de estado entero de la tabla es estrictamente condicional a que la formulación auditada justifique ese dominio, o a que se estudie después una variante expresamente diferenciada. Las rutas que deben evaluarse son:

| Ruta | Cuándo podría ser válida | Qué debe demostrarse |
|---|---|---|
| Eliminación o reformulación estructural | Cuando las ecuaciones del sistema permiten eliminar productos o cambiar de parametrización. | Equivalencia de las políticas, la información, la factibilidad y el objetivo; no basta con una similitud algebraica. |
| Estado entero acotado y representación binaria exacta | Si cada estado que multiplica un coeficiente es realmente entero y tiene un dominio finito válido. | Una expansión binaria del estado y cotas finitas válidas para los coeficientes pueden convertir los productos en binario por continuo. Deben verificarse integridad, cotas y equivalencia; no se presupone que el modelo actual las satisfaga. |
| Grilla finita de coeficientes de estado | Si se acepta estudiar una familia restringida para obtener un MILP resoluble en CPLEX. | El certificado corresponde a la grilla seleccionada. No equivale al óptimo de coeficientes continuos. La amplitud y la resolución de la grilla requieren validación. |
| Relajación o heurística | Si no se identifica una reformulación exacta practicable. | Separar cotas, soluciones factibles y calidad empírica; no presentar convergencia de una iteración como prueba de optimalidad global. |

### Producto binario por continuo

Si una alternativa contiene \(z\in\{0,1\}\), un estado \(I\) con cotas válidas \(L\leq I\leq U\), y \(v=zI\), existe la representación exacta

\[
Lz\leq v\leq Uz,
\qquad
I-U(1-z)\leq v\leq I-L(1-z).
\]

Para una grilla \(\gamma\in\{g_1,\ldots,g_K\}\), se escribiría \(\gamma=\sum_k g_kz_k\), \(\sum_kz_k=1\), y \(\gamma I=\sum_k g_kv_k\). Es una **opción abierta**, no la formulación acordada.

En la alternativa de estado entero representado mediante binarios, el factor continuo es el coeficiente, por lo que las cotas necesarias son las del coeficiente. En ambos casos las cotas deben deducirse del dominio físico o de una restricción explícita de la familia. El máximo observado en una trayectoria o iteración no establece una cota válida del problema. Una cota derivada para un árbol finito tampoco es automáticamente válida fuera de muestra si el proceso tiene soporte no acotado. Una envolvente de McCormick con dos factores continuos proporciona, en general, una relajación, no una igualdad exacta.

Una grilla que incluya cero podría preservar la inclusión E-LDR ⊆ SD-LDR, siempre que todas las demás condiciones de la comparación sean idénticas. Esto no selecciona la grilla ni demuestra su suficiencia científica.

## 7. Regla de precios, entrenamiento y política ATO completa

La evaluación debe distinguir tres objetos:

- La familia de reglas de precios y los parámetros aprendidos.
- El problema de entrenamiento utilizado para estimar esos parámetros.
- La política completa que ejecuta precios, pedidos y ensamblaje en una trayectoria nueva.

El controlador común de pedidos y ensamblaje definido en [evaluation_framework.md](evaluation_framework.md) forma parte de la política completa. Debe ser causal, usar el estado de cada política y quedar congelado para la comparación principal. Si necesita resolver subproblemas en ejecución, su tiempo de cómputo y sus tolerancias también forman parte del coste de la política.

Restringir solamente los precios en un árbol y dejar pedidos y ensamblaje libres dentro de ese árbol no entrega automáticamente una política fuera de muestra para esas decisiones. Si el mecanismo de ejecución difiere del recurso usado para entrenar, debe documentarse la diferencia y su posible efecto. Un certificado de optimalidad del entrenamiento sigue siendo un certificado de ese modelo, no del desempeño esperado de una ejecución distinta.

Antes de probar las reglas se congelarán coeficientes, características, normalización, selector, tratamiento de empates, tratamiento de inviabilidad y controlador de completado. Si algún parámetro se ajusta con resultados del conjunto de test, ese conjunto deja de ser un test independiente.

## 8. Inclusión de familias y afirmaciones de optimalidad

La relación

\[
\Pi_E\subseteq\Pi_{SD}
\]

requiere una SD-LDR híbrida con las mismas características exógenas y representación, \(\Gamma=0\) permitido, los mismos dominios para \(\alpha\) y \(\Beta\), el mismo selector y las mismas condiciones de factibilidad y completado.

Para un problema de maximización, solo cuando además ambos problemas se comparan sobre el mismo árbol, información, probabilidades, restricciones físicas y objetivo, y son restricciones válidas del mismo MILP multietapa, los valores óptimos satisfacen

\[
Z_{MS}^{\mathrm{árbol}}\geq Z_{SD}^{\mathrm{árbol}}\geq Z_E^{\mathrm{árbol}}.
\]

La relación no se transfiere automáticamente a incumbentes obtenidos con distintos gaps, a objetivos de relajaciones continuas, a una SD-LDR solo de estado ni a resultados fuera de muestra. Tampoco implica que una familia más rica generalice mejor con una muestra finita.

Cada resultado debe identificar qué se certifica: solución factible; optimalidad dentro de una familia o grilla concreta; cota del problema de entrenamiento; diferencia tras discretizar; o desempeño estimado fuera de muestra. Deben reportarse separadamente el gap del solver y la incertidumbre estadística de la comparación de políticas.

## 9. Qué permite afirmar la literatura y qué sigue abierto

### Bodur y Luedtke: no confundir dos usos de «estado»

En **Bodur y Luedtke (2022; online 2018)**, el estado sigue una regla como \(s_t=\beta_t\Phi_t(\xi^t)\), mientras otras decisiones conservan recourse. Se revisaron las secciones pertinentes de la versión de autor. [BL22](https://link.springer.com/article/10.1007/s10107-018-1339-4)

Nuestro precio afín en inventario endógeno es otro objeto. La transferencia de una reformulación requiere demostrar equivalencia; la notación \(\xi^t\) del artículo tampoco autoriza observar el shock actual antes del precio en nuestra cronología.

### Reglas discretas y reducción de dimensión

Bertsimas y Georghiou proporcionan una referencia primaria para reglas binarias basadas en características indicadoras. Se revisaron la definición de la familia y su extensión multietapa con información causal. La familia concreta y el tipo de problema del artículo deben distinguirse de nuestra formulación de precios. [BG18](https://doi.org/10.1007/s10107-017-1135-6)

Las siguientes operaciones tienen efectos diferentes:

| Operación | Interpretación |
|---|---|
| Eliminar columnas de información futura que deban ser siempre cero | Corrección de causalidad o eliminación de variables redundantes. |
| Eliminar una característica constante duplicada por el intercepto | Reducción exacta de una redundancia, si se preservan los dominios equivalentes. |
| Cambiar unidades mediante escalas fijas | Reparametrización equivalente cuando también se transforman correctamente cotas y restricciones. |
| Sustituir historia completa por los últimos \(k\) períodos | Restricción de memoria; debe validarse empíricamente. |
| Sustituir la historia por promedios, acumulados o factores | Cambio de familia. Si la agregación es lineal, produce una subfamilia de la regla afín completa; no garantiza suficiencia. |
| Compartir coeficientes entre productos o períodos | Restricción estructural que reduce parámetros; requiere justificación económica o experimental. |
| Agregar todo el pipeline en una sola cantidad | Puede perder información sobre las fechas de disponibilidad; no es una equivalencia sin demostración. |

See y Sim (2010) estudian gestión multiperíodo de inventario y reglas truncadas en un marco robusto con factores de demanda. Se verificaron la referencia y el resumen, no toda su derivación. El término «truncada» no debe utilizarse como prueba de que una regla de memoria corta sea equivalente a una regla con toda la historia. [SEE10](https://doi.org/10.1287/opre.1090.0746)

Goulart, Kerrigan y Maciejowski (2006) establecen relaciones entre determinadas políticas afines de estado y perturbaciones para sistemas lineales bajo hipótesis específicas. Se verificaron la referencia y el resumen. No se extrapolará esa equivalencia a precios discretos, pérdidas de venta, observaciones censuradas o la dinámica ATO sin revisar el texto completo y verificar las hipótesis. [GKM06](https://doi.org/10.1016/j.automatica.2005.08.023)

## 10. Revisión y ablaciones previstas para H3–H4

La revisión se organizará alrededor de decisiones concretas, no de una lista extensa de artículos. Para cada referencia se registrarán información observada, variables controladas, tipo de incertidumbre, forma de la regla, integridad de acciones, método de entrenamiento, garantía matemática y forma de evaluación.

El conjunto inicial de variantes debe ser pequeño:

1. **E-LDR de historia completa admisible:** referencia dentro de la representación de precios seleccionada.
2. **SD-LDR híbrida:** la misma base exógena más inventario disponible y pipeline por vencimiento, sujeto a la formulación validada en H3.
3. **Ablación de estado:** primero añadir inventario; luego añadir pipeline. Permite distinguir el valor de cada bloque.
4. **Ablación de dimensión:** comparar una memoria limitada o una agregación elegida por una hipótesis concreta con la base completa. No explorar simultáneamente todas las combinaciones.

El caso solo de estado y otras representaciones de precios son extensiones separadas. Sus resultados no deben mezclarse con la comparación principal como si cambiaran únicamente una variable del diseño.

Cada variante se seleccionará con entrenamiento y validación. El test fuera de muestra usará las mismas innovaciones exógenas entre políticas, respetando que las demandas realizadas pueden diferir porque los precios difieren. Se medirán beneficio ejecutado, nivel de servicio, inventario, estabilidad de precios y coste de cómputo según el protocolo de evaluación. El ajuste de memoria, agregación o grilla no utilizará el test final.

### Condiciones de salida de H3

- Diccionario de características con unidades, tiempo de observación y dimensiones.
- Representación discreta y selector reproducibles, incluidos empates y fronteras.
- Clasificación del modelo: MILP exacto para un dominio especificado, restricción explícita, relajación o heurística.
- Derivación de cotas usadas para productos, indicadores y constantes grandes.
- Reproducción de acciones desde coeficientes exportados sobre todos los nodos de entrenamiento.
- Inclusión E-LDR ⊆ SD-LDR verificada cuando se reclame; una solución E-LDR debe poder trasladarse a la SD-LDR con \(\Gamma=0\).
- Estado generado por las decisiones propias y compatibilidad con el controlador común.
- Etiquetas de resultados que separen optimalidad del entrenamiento y desempeño fuera de muestra.

## 11. Relación con los hitos del proyecto

| Hito | Resultado relacionado con estas reglas |
|---|---|
| H0 — Auditoría | Identificar las reglas existentes, la heurística, los tipos de variables, la cronología y las restricciones del solver; no declarar un error sin localizarlo. |
| H1 — Generador | Establecer qué innovaciones se generan, cuándo se observan y cómo se conservan semillas y conjuntos separados. |
| H2 — MILP multietapa | Construir y verificar en CPLEX el modelo de referencia que fija la dinámica y la factibilidad de las políticas. |
| H3 — Políticas y LDR | Resolver las decisiones abiertas de este documento e implementar solo familias con definición y garantías explícitas. |
| H4 — Comparación fuera de muestra | Ejecutar políticas completas, congeladas, sobre trayectorias comunes independientes; incluir los benchmarks pertinentes del protocolo. |
| H5 — Escalabilidad | Estudiar únicamente cuellos de botella y variantes cuyo interés haya sido validado en H4. |
| H6 — Implicaciones de gestión | Relacionar resultados robustos con incertidumbre de demanda, plazos, estructura ATO y valor de adaptar precios. |

**Fuentes:** los identificadores BL22, BG18, SEE10, GKM06, IBM-DOCPLEX e IBM-MIQCP se consolidan en [sources_and_audit.md](sources_and_audit.md), con referencia bibliográfica, enlace y alcance de la revisión. Las afirmaciones sobre el repositorio se limitan a los archivos realmente inspeccionados y deberán actualizarse después de H0.
