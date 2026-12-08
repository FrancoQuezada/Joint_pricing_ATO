# Estructura de información y generación de escenarios

**Proyecto:** ATO-Pricing. **Versión:** especificación v0, 8 de diciembre de 2026.

Este documento define qué conoce cada decisión, cómo se actualiza el estado físico y qué contrato deben satisfacer el proceso estocástico, el generador de árboles y el futuro simulador. H1 implementará este contrato; H2 utilizará sus nodos para construir el MILP definido en [mathematical_model.md](mathematical_model.md).

Las convenciones v0 aquí descritas son decisiones operativas propuestas para comenzar de forma reproducible. No deben atribuirse al manuscrito cuando este no las especifica. Ver [decisions.md](decisions.md) y [sources_and_audit.md](sources_and_audit.md).

## 1. Secuencia temporal

El problema sigue una secuencia Decision–Hazard–Decision en cada periodo.

| Momento | Información o acción | Resultado |
| --- | --- | --- |
| Inicio de \(t\) | Se reciben pedidos antiguos con fecha anunciada \(t\) | Se calcula disponibilidad \(B_t\) y se retiran esas cantidades del pipeline |
| Antes del hazard | Se conocen historia hasta \(t-1\), disponibilidad, pipeline y parámetros del proceso | Se fijan precios \(w_t\) y compras \(x_t\) |
| Hazard de \(t\) | Se revela \(\xi_t=(\epsilon_t,\delta_t,L_t)\) | Se determina demanda al precio ya fijado y fecha de llegada del pedido nuevo |
| Después del hazard | Se conoce la demanda actual y la disponibilidad física | Se decide ensamblaje/venta \(y_t\) |
| Cierre de \(t\) | Se consumen componentes y se conservan remanentes | Se obtiene inventario final \(I_t\), se registra holding y se pasa al periodo siguiente |

Las compras y precios se toman con la misma información. Dibujar ambas acciones una después de otra no autoriza a revelar un shock entre ellas. El ensamblaje puede adaptarse al hazard actual, pero no a shocks futuros.

El lead time positivo impide recibir el pedido actual durante el mismo periodo. Las recepciones de pedidos anteriores son conocidas porque sus fechas fueron anunciadas tras su emisión.

## 2. Filtración y observaciones v0

Sea

\[
\mathcal F_t=\sigma(\xi_1,\ldots,\xi_t),
\qquad
\mathcal F_0=\{\varnothing,\Omega\},
\]

condicionada al inventario inicial, pipeline inicial, configuración y parámetros conocidos. Las decisiones anteriores satisfacen

\[
(x_t,w_t)\text{ son }\mathcal F_{t-1}\text{-medibles},
\]

y las decisiones posteriores

\[
y_t,\bar y_t,I_t\text{ son }\mathcal F_t\text{-medibles}.
\]

Para una política causal, los inventarios y pedidos pasados son funciones de sus propias acciones y observaciones anteriores. Están disponibles al decidir aunque no sean shocks exógenos. Esta dependencia del estado no concede información futura.

### Qué observa el decisor en esta primera versión

- Los shocks de demanda \(\epsilon_t\) y \(\delta_{j,t}\) completos después del hazard.
- Las señales de lead time \(L_{i,t}\) de todos los componentes después del hazard, incluso si \(x_{i,t}=0\).
- Sus propias acciones, cantidades recibidas, inventarios, ventas y demanda no satisfecha.
- La distribución o modelo generador usado para construir escenarios, sin conocer sus realizaciones futuras.

La revelación de \(L\) para todos los componentes se interpreta como una señal de entrega del proveedor disponible junto con \(\epsilon_t\) y \(\delta_t\), después de fijar precio y pedido y antes de decidir el ensamblaje. Hace que el proceso informativo siga siendo exógeno. **No equivale a observar solo el lead time de pedidos realmente emitidos.** Esa alternativa introduciría observaciones dependientes de decisiones y requiere otra especificación.

Observar ventas o demanda realizada a un único precio tampoco permite, en general, identificar por separado \(\epsilon\) y \(\delta\). Por ello, v0 es un experimento con observación idealizada de los shocks; no se presentará como una política que necesite únicamente datos de ventas. La extensión con censura por stockout o shocks latentes queda pendiente.

### Qué nunca recibe una política

- El shock actual antes de fijar precio y pedido.
- Los shocks de periodos futuros.
- La identidad de la hoja de test, la semilla del test o una etiqueta que permita reconstruir su futuro.
- Inventarios u órdenes de otra política aplicados como si fueran los suyos.
- Los datos futuros de la trayectoria de test utilizados como escenarios de continuación.

El simulador puede almacenar internamente una trayectoria completa para reproducibilidad. Solo debe entregar a la política la parte observable en el momento correspondiente.

## 3. Estado operacional

Al inicio de \(t\), después de registrar las recepciones, el estado disponible puede representarse por

\[
S_t^-=(B_t,Q_t,H_{t-1},t),
\]

donde \(H_{t-1}\) contiene las observaciones históricas que la política esté autorizada a usar.

- \(I_{i,t-1}\) es inventario al cierre anterior.
- \(R_{i,t}\) es recepción efectiva al inicio de \(t\).
- \(B_{i,t}=I_{i,t-1}+R_{i,t}\) es disponibilidad antes de fijar precio y pedido; en \(t=1\) se usa \(I_{i,0}\).
- \(Q_{i,t}(d)\) es cantidad pendiente del componente \(i\) con fecha absoluta de llegada \(d>t\), tras retirar las recepciones de hoy.

Para pedidos ya comprometidos no hay incertidumbre adicional sobre sus fechas en v0. El pedido emitido hoy se añade a la fecha \(d=t+L_{i,t}\) cuando se anuncia su lead time después del hazard.

El pipeline puede expresarse también por periodos restantes, siempre que el desplazamiento de índices conserve exactamente las fechas. El total \(\sum_dQ_{i,t}(d)\) pierde información sobre cuándo llegarán los componentes y no se considerará automáticamente un estado suficiente.

La disponibilidad \(B_t\) y el inventario final \(I_t\) no son intercambiables como features del precio del mismo periodo. \(I_t\) depende de la demanda y de las ventas posteriores al precio. Usarlo en la decisión anterior introduciría circularidad o anticipación.

El pipeline inicial está separado de \(I_0\). Sus compras son anteriores al horizonte y su costo es hundido. Se contabilizan sus recepciones una vez y el holding que generen durante el horizonte, sin volver a cargar el costo de adquisición.

## 4. Separación de responsabilidades

La arquitectura deberá mantener cuatro conceptos separados.

| Concepto | Responsabilidad |
| --- | --- |
| Proceso estocástico | Define la ley conjunta/condicional de shocks, su soporte y parámetros |
| Generación de trayectorias | Produce realizaciones completas para evaluación o construcción de fixtures |
| Construcción del árbol | Aproxima la evolución condicional de la incertidumbre mediante nodos y probabilidades |
| Transición física | Actualiza inventarios, recepciones, pedidos pendientes, ventas e ingresos a partir de acciones y shocks |

Una trayectoria de prueba no requiere construir un árbol. La topología del árbol no debe redefinir silenciosamente el proceso físico. Todos los modelos y políticas usan la misma función de demanda y la misma transición de componentes.

Los parámetros estructurales de una instancia, como BOM y costos, deben conservarse al cambiar la semilla del árbol. Se necesitan semillas o identificadores distintos para instancia estructural, entrenamiento, validación y test.

## 5. Proceso estocástico inicial

Para H1 basta una configuración IID sencilla, configurable y reproducible:

- Shock multiplicativo positivo, inicialmente uniforme en un intervalo declarado.
- Shock aditivo normal sin recorte individual, con media y desviación especificadas por configuración.
- Lead times enteros positivos, inicialmente con distribución discreta declarada.
- Shock multiplicativo común a los productos, para representar un factor de mercado compartido.

Los parámetros exactos pertenecen a cada instancia o experimento. Un nombre de instancia bibliográfica no debe sobrescribir silenciosamente distribuciones solicitadas por el experimento.

La incertidumbre de demanda y de suministro será independiente en el caso IID inicial, salvo que se declare una distribución conjunta distinta. Usar repetidamente la misma semilla reiniciada en diferentes funciones no constituye un diseño de correlaciones. Se utilizarán flujos aleatorios diferenciados, derivados de una semilla maestra mediante una estrategia registrada.

La ley de demanda v0 es

\[
D_{j,t}(p)=\max\{0,\epsilon_t(a_j-b_jp)+\delta_{j,t}\}.
\]

El recorte de la demanda final puede cambiar su media al aumentar la dispersión, incluso si el shock aditivo sigue teniendo media cero. Al interpretar experimentos de variabilidad se deberán informar las medias resultantes; no asumir que modificar una desviación mantiene automáticamente constante la demanda media.

La configuración con persistencia temporal se reserva para los experimentos posteriores de selección y comparación de políticas. Deberá definir explícitamente el estado del proceso, inicialización, transición y muestreo condicional. No hace falta implementarla para cerrar H2.

## 6. Construcción correcta del árbol

### Ramificación por periodo de hazard

Si \(b_t\) es el número de resultados posteriores de cada nodo anterior de \(t\), una configuración regular con incertidumbre en todos los periodos tiene

\[
|\mathcal N_t|=\prod_{u=1}^{t-1}b_u,
\qquad
|\mathcal M_t|=\prod_{u=1}^{t}b_u,
\qquad
S=\prod_{u=1}^{T}b_u.
\]

Estas expresiones suponen ramificación uniforme por etapa y ausencia de fusiones de historias duplicadas. Los árboles irregulares deben usar relaciones explícitas padre-hijo y probabilidades, sin inferir grupos mediante división entera de índices.

Un ejemplo mínimo con \(T=2\) y \(b_1=b_2=2\) tiene una raíz anterior, dos nodos posteriores del primer periodo, dos nodos anteriores del segundo y cuatro hojas posteriores finales. La primera raíz no representa un shock de demanda conocido.

Para construir cada periodo:

1. Partir de la historia disponible en el nodo anterior.
2. Obtener varios posibles resultados de \(\xi_t\), condicionados únicamente a esa historia.
3. Crear los nodos posteriores y sus probabilidades condicionales.
4. Asociar compras y precios al nodo anterior, y ensamblaje al posterior.
5. Propagar la historia de cada resultado al periodo siguiente.

Muestrear una única realización de \(\xi_t\) en el nodo anterior y ramificar después con etiquetas sin una nueva observación no representa esta secuencia.

### Historias duplicadas

Dos nodos distintos de la estructura de datos no implican dos estados informativos distintos. Si sus secuencias completas de shocks observables son idénticas, las decisiones que pueden utilizar esa historia deben ser comunes.

El generador debe construir nodos canónicos por historia o conservar las igualdades informativas necesarias. Si combina resultados duplicados, debe agregar sus probabilidades y preservar correctamente la distribución condicional de continuaciones. No se fusionarán simplemente estados de inventario parecidos ni se perderán correlaciones del proceso.

Una fixture deliberadamente determinista seguida de incertidumbre futura debe incluir un único historial observable actual. Es una prueba central para impedir que el ensamblaje se beneficie de la etiqueta de una hoja futura.

### Periodos sin ramificación

Un factor \(b_t=1\) significa que el árbol aproximado representa un único resultado condicional del hazard en esa etapa. No prueba que el proceso original sea determinista.

Si tras un nodo ya no hay ninguna ramificación, toda su continuación resulta conocida dentro del árbol. Ello puede modificar el valor de la adaptabilidad y favorecer políticas que explotan ese futuro aproximado. En la primera comparación se evitará interpretar estos árboles como equivalentes a una representación con incertidumbre persistente en todas las etapas. La topología se registrará junto con el número de hojas.

## 7. Lead times y recepciones

Cada realización \(L_{i,\tau}\) está asociada al componente y al periodo de emisión del pedido. En v0 no depende de la cantidad pedida y no existe recepción parcial. La cantidad completa \(x_{i,\tau}\), que puede ser continua en unidades del modelo, llega en la fecha anunciada \(\tau+L_{i,\tau}\).

Se permiten cruces de órdenes. Por ejemplo, \(x_{i,1}=4\), \(L_{i,1}=3\), \(x_{i,2}=2\), \(L_{i,2}=1\) produce dos unidades recibidas en \(t=3\) y cuatro en \(t=4\). El pedido de \(t=2\) llega primero.

Un pedido pendiente no debe recibir una nueva fecha al reoptimizar. El rolling horizon futuro heredará el pipeline comprometido. Las recepciones posteriores al horizonte de una ventana no desaparecen del estado físico, aunque no entren en el balance de esa ventana.

La alternativa donde la fecha efectiva se conoce solo al recibir un pedido requiere información sobre edad, supervivencia y distribución residual de llegada. No se mezclará con la convención v0 de anuncio tras la emisión.

## 8. Trayectorias independientes y números aleatorios comunes

Entrenamiento, validación y test deben usar realizaciones independientes entre conjuntos. Dentro del test, todas las políticas se enfrentarán a los mismos shocks exógenos potenciales por producto, componente y periodo.

Esto significa compartir \((\epsilon_t,\delta_t,L_t)\), no las cantidades demandadas ni los inventarios. La demanda se recalcula usando el precio elegido por cada política:

\[
D_{j,t}^{\pi,s}
=\max\{0,\epsilon_t^s(a_j-b_jp_{j,t}^{\pi,s})+\delta_{j,t}^s\}.
\]

Cada política genera su propio estado mediante sus propias decisiones. Un componente con pedido cero no debe consumir un número aleatorio adicional que desplace la secuencia de shocks de las demás políticas. Asociar realizaciones potenciales a índices estables de componente y periodo evita ese problema.

Los escenarios de continuación generados durante una evaluación rolling horizon deben ser independientes del futuro de la trayectoria de test, condicionados solo a la información revelada. La política puede conocer la distribución, pero no acceder al futuro almacenado por el simulador.

El protocolo completo de comparación y de ensamblaje causal figura en [evaluation_framework.md](evaluation_framework.md).

## 9. Comprobaciones exigidas en H1

H1 debe producir evidencia de las siguientes propiedades.

| Propiedad | Comprobación |
| --- | --- |
| Probabilidades válidas | Condicionales positivas, suma uno por padre y masa uno por capa |
| Estructura del árbol | Padres, periodos y ancestros consistentes; ausencia de hojas huérfanas |
| Incertidumbre del primer periodo | Varios hijos posteriores si la configuración declara varios resultados iniciales |
| Reproducibilidad | Misma configuración y semillas producen los mismos datos |
| Separación de experimentos | Cambiar la semilla del árbol no modifica BOM, costos ni grillas |
| Ley de shocks | La configuración efectiva coincide con la solicitada, sin sobrescrituras por nombre de instancia |
| Soporte físico | Lead times enteros positivos; demanda final no negativa; dimensiones correctas |
| Historia observable | Las etiquetas no permiten distinguir historias idénticas |
| Calendario de suministro | Cada pedido se recibe una sola vez en su fecha, incluso con cruces |
| No anticipación | Modificar un futuro no observado no cambia el estado ni las entradas disponibles actualmente |
| Contabilidad | Pipeline inicial separado de inventario inicial; compras cargadas una sola vez |

Las comprobaciones de distribución se basarán en momentos o frecuencias con tolerancias justificadas y muestras suficientes; no en igualdades exactas de una muestra pequeña con parámetros teóricos. No deben producir tests frágiles por azar.

La revisión del código anterior será estática durante H0. Los hallazgos heredados de la conversación se verificarán contra el commit realmente consultado antes de etiquetarlos como defectos confirmados del repositorio actual.

## 10. Límites de la primera etapa

El primer prompt de CODEX abarca H0–H2. Debe permitir construir y resolver instancias pequeñas del MILP con información coherente. No requiere implementar la familia definitiva de LDR, políticas bibliográficas, persistencia temporal, el experimento out-of-sample completo ni algoritmos de escalabilidad.

Las interfaces de datos y de estado deben facilitar esos hitos posteriores, pero se desarrollarán solo los módulos necesarios para validar esta primera etapa. Cualquier desviación de las convenciones anteriores se documentará y no se introducirá silenciosamente para facilitar la resolución.
