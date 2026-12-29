# Modelo matemático de referencia

**Proyecto:** ATO-Pricing. **Versión:** especificación v0, 8 de diciembre de 2026.

Este documento define el MILP multietapa que debe implementarse y validarse en H2. Se apoya en el manuscrito de Vicente Arce, secciones 3.1–3.4, páginas 6–11, y explicita convenciones necesarias para una implementación reproducible. Las diferencias respecto del manuscrito se identifican en la sección 10. La formulación no presupone una familia definitiva de decision rules.

Leer conjuntamente [information_structure.md](information_structure.md), [decisions.md](decisions.md) y [validation_plan.md](validation_plan.md). Las fuentes y el alcance de su revisión figuran en [sources_and_audit.md](sources_and_audit.md).

## 1. Objetivo y alcance

Un fabricante compra componentes y los conserva hasta utilizarlos en el ensamblaje de productos finales. Varios productos pueden compartir componentes. En cada periodo se eligen precios y cantidades de compra antes de observar los shocks del periodo; después se decide cuánto ensamblar y vender.

Se maximiza el beneficio esperado sobre un horizonte finito. El modelo incluye ingresos por ventas, costo de componentes comprados y costo de mantener inventario de componentes. La demanda no satisfecha se pierde y no se traslada al periodo siguiente. No hay inventario de productos finales, penalización adicional por ventas perdidas, restricciones de capacidad ni costos fijos de pedido en v0.

Las cantidades de compra, ensamblaje, venta e inventario son **continuas**. Las únicas variables binarias del modelo base seleccionan un precio por producto. Convertir las cantidades a enteras constituiría una modificación del problema.

El solver objetivo es IBM ILOG CPLEX, inicialmente mediante DOcplex. Esta formulación es un MILP y no requiere restricciones cuadráticas ni Gurobi.

## 2. Convenciones operativas v0

Las siguientes convenciones hacen concreto el modelo. Deben registrarse como decisiones de v0 y distinguirse de afirmaciones textuales del manuscrito.

1. Los periodos son \(t=1,\ldots,T\).
2. Al inicio de \(t\) se reciben los pedidos antiguos cuya fecha anunciada de recepción es \(t\).
3. Se deciden conjuntamente el precio y el pedido de cada componente con la información disponible hasta ese momento.
4. Después se revela \(\xi_t=(\epsilon_t,\delta_t,L_t)\), incluyendo el lead time del pedido recién emitido.
5. Se decide el ensamblaje tras conocer la demanda generada por el precio elegido.
6. El lead time es un entero positivo. Un pedido emitido en \(\tau\) se recibe exactamente en \(\tau+L_{i,\tau}\); nunca en el mismo periodo de emisión.
7. El inventario inicial es fijo. Los pedidos del pipeline inicial ya fueron pagados y sus fechas de llegada son conocidas.
8. Se cobra holding sobre el inventario al cierre de cada periodo, incluido \(T\). El valor terminal de inventario y pipeline es cero.
9. Los shocks exógenos completos se observan después del hazard. En particular, el vector de señales de lead time se revela para todos los componentes aunque no se haya emitido un pedido positivo. La interpretación y el alcance de esta hipótesis se explican en [information_structure.md](information_structure.md).

## 3. Conjuntos y árbol de información

| Símbolo | Definición |
| --- | --- |
| \(\mathcal I\) | Componentes |
| \(\mathcal J\) | Productos finales |
| \(\mathcal T=\{1,\ldots,T\}\) | Periodos |
| \(\mathcal K_j\) | Índices de los precios admisibles del producto \(j\) |
| \(\mathcal P_j=\{p_{j,k}:k\in\mathcal K_j\}\) | Grilla finita, ordenada y sin precios duplicados |
| \(\mathcal N_t\) | Nodos anteriores al hazard del periodo \(t\) |
| \(\mathcal M_t\) | Nodos posteriores al hazard del periodo \(t\) |
| \(n(m)\in\mathcal N_t\) | Padre anterior del nodo posterior \(m\in\mathcal M_t\) |
| \(g(n)\in\mathcal M_{t-1}\) | Nodo posterior precedente de \(n\in\mathcal N_t\), para \(t>1\) |
| \(\mathcal C(n)\subseteq\mathcal M_t\) | Hijos posteriores del nodo anterior \(n\) |

Existe una sola raíz anterior en \(\mathcal N_1\). Puede tener varios hijos en \(\mathcal M_1\), pues la demanda y el lead time del primer periodo todavía no se conocen al decidir sus precios y pedidos.

Un nodo posterior de \(t\) y el correspondiente nodo anterior de \(t+1\) comparten la misma historia de shocks observados; entre ambos se registran el cambio de periodo y las recepciones conocidas.

Cada nodo representa una **historia observable**, no una etiqueta arbitraria. Si la representación contiene nodos con idéntica historia observable, deben compartir sus decisiones. El contrato de H1 debe evitar o identificar estas duplicaciones; ver [information_structure.md](information_structure.md).

### Probabilidades

Sea \(q_{m\mid n}\) la probabilidad condicional de un hijo \(m\in\mathcal C(n)\), con

\[
q_{m\mid n}>0,
\qquad
\sum_{m\in\mathcal C(n)}q_{m\mid n}=1.
\]

Se utilizan probabilidades **incondicionales** \(P_n\) y \(P_m\):

\[
P_{n_1}=1,
\qquad
P_m=P_{n(m)}q_{m\mid n(m)},
\qquad
P_n=P_{g(n)}\quad(t>1).
\]

La suma de las probabilidades en cada capa anterior o posterior es uno. Los nodos de probabilidad cero deben excluirse de la instancia. No se debe imponer equiprobabilidad salvo que el generador la haya definido.

## 4. Parámetros económicos y de demanda

| Parámetro | Definición |
| --- | --- |
| \(A_{i,j}\geq0\) | Unidades del componente \(i\) necesarias por unidad del producto \(j\) |
| \(c_i>0\) | Costo unitario de compra del componente \(i\) |
| \(h_i\geq0\) | Costo de mantener una unidad del componente \(i\) durante un periodo |
| \(I_{i,0}\geq0\) | Inventario disponible al comienzo del horizonte, antes de las recepciones de \(t=1\) |
| \(R^0_{i,t}\geq0\) | Cantidad del pipeline inicial recibida al inicio de \(t\) |
| \(a_j>0,\ b_j>0\) | Parámetros de la demanda del producto \(j\) |
| \(\epsilon_m>0\) | Shock multiplicativo común observado en el nodo posterior \(m\) |
| \(\delta_{j,m}\in\mathbb R\) | Shock aditivo del producto \(j\) observado en \(m\) |
| \(L_{i,m}\in\{1,2,\ldots\}\) | Lead time anunciado en \(m\) para el pedido del componente \(i\) emitido en \(n(m)\) |

Cada producto debe consumir al menos un componente. Los precios son finitos y no negativos. Las dimensiones de la BOM, costos, grillas e inventario inicial deben ser consistentes.

La demanda **v0** para cada precio admisible se calcula antes de construir el MILP:

\[
d_{j,k,m}
=\max\left\{0,\epsilon_m(a_j-b_jp_{j,k})+\delta_{j,m}\right\}.
\tag{D1}
\]

El shock aditivo se genera conforme a la distribución especificada. No debe recortarse \(\delta\) en cero sin que esa transformación forme parte explícita del proceso estocástico. El máximo de (D1) se aplica a la demanda total.

La grilla común \(\mathcal P_j=\mathcal P\), \(a_j=a\) y \(b_j=b\) recupera la parametrización homogénea del manuscrito. Las distribuciones de los shocks se especifican fuera del constructor del modelo.

## 5. Variables y disponibilidad de componentes

### Decisiones anteriores al hazard

Para cada \(n\in\mathcal N_t\):

\[
x_{i,n}\geq0,
\qquad
w_{j,k,n}\in\{0,1\}.
\]

\(x_{i,n}\) es la cantidad comprada y \(w_{j,k,n}=1\) indica la selección del precio \(p_{j,k}\). Estas variables no tienen un índice de hijo posterior.

### Decisiones y estado posteriores al hazard

Para cada \(m\in\mathcal M_t\):

\[
\bar y_{j,k,m}\geq0,
\qquad
y_{j,m}\geq0,
\qquad
I_{i,m}\geq0.
\]

\(\bar y_{j,k,m}\) son las unidades vendidas al precio \(p_{j,k}\), \(y_{j,m}\) el total ensamblado y vendido, e \(I_{i,m}\) el inventario final del componente.

### Recepciones de pedidos anteriores

Para \(n\in\mathcal N_t\), sean \(a_\tau(n)\in\mathcal N_\tau\) y \(m_\tau(n)\in\mathcal M_\tau\) los nodos anteriores y posteriores de su historia en el periodo \(\tau<t\). La recepción al inicio de \(t\) es

\[
R_{i,n}
=R^0_{i,t}
+\sum_{\tau=1}^{t-1}
\mathbf1\{\tau+L_{i,m_\tau(n)}=t\}
x_{i,a_\tau(n)}.
\tag{R1}
\]

Todos los indicadores de (R1) son parámetros conocidos en \(n\). La cantidad \(R_{i,n}\) es una expresión afín en pedidos anteriores. No se vuelve a muestrear el lead time de un pedido que ya tiene fecha anunciada.

La disponibilidad antes de precio y pedido se denota por \(B_{i,n}\), para distinguirla de la BOM \(A\):

\[
B_{i,n}=
\begin{cases}
I_{i,0}+R_{i,n}, & t=1,\\
I_{i,g(n)}+R_{i,n}, & t>1.
\end{cases}
\tag{R2}
\]

No es necesario crear variables independientes para \(R\) y \(B\); pueden ser expresiones del modelo. Si se crean, deben tener las igualdades definitorias exactas. El pedido actual \(x_{i,n}\) no aparece en \(B_{i,n}\), pues su lead time es positivo.

## 6. MILP de referencia

### Función objetivo

\[
\max\ Z=
\sum_{t=1}^{T}
\left[
\sum_{m\in\mathcal M_t}P_m
\left(
\sum_{j\in\mathcal J}\sum_{k\in\mathcal K_j}
p_{j,k}\bar y_{j,k,m}
-\sum_{i\in\mathcal I}h_iI_{i,m}
\right)
-\sum_{n\in\mathcal N_t}P_n
\sum_{i\in\mathcal I}c_ix_{i,n}
\right].
\tag{M1}
\]

Las compras se ponderan por la probabilidad del nodo donde se emiten. Las ventas y el holding se ponderan por la del nodo posterior. No se multiplica de nuevo por la probabilidad del padre una cantidad que ya usa una probabilidad incondicional.

### Selección única del precio

\[
\sum_{k\in\mathcal K_j}w_{j,k,n}=1,
\qquad j\in\mathcal J,\ n\in\mathcal N_t,\ t\in\mathcal T.
\tag{M2}
\]

### Acoplamiento entre precio, demanda y ventas

\[
0\leq\bar y_{j,k,m}
\leq d_{j,k,m}w_{j,k,n(m)},
\qquad j,k,m.
\tag{M3}
\]

\[
y_{j,m}=\sum_{k\in\mathcal K_j}\bar y_{j,k,m},
\qquad j,m.
\tag{M4}
\]

La constante de (M3) es la demanda de ese precio y nodo. No se introduce un Big-M arbitrario. La función objetivo permanece lineal porque \(p_{j,k}\) es un parámetro.

### Balance de componentes

\[
I_{i,m}
=B_{i,n(m)}
-\sum_{j\in\mathcal J}A_{i,j}y_{j,m},
\qquad i,m.
\tag{M5}
\]

Junto con \(I_{i,m}\geq0\), esta igualdad impide consumir componentes no disponibles. Las ecuaciones (R1)–(R2) completan el modelo.

### Demanda perdida

Como indicador, sin necesidad de una variable adicional de optimización,

\[
\ell_{j,m}
=\sum_{k\in\mathcal K_j}d_{j,k,m}w_{j,k,n(m)}-y_{j,m}\geq0.
\tag{M6}
\]

\(\ell\) no genera backlog, ingreso ni costo adicional en v0. Si se usa posteriormente una penalización de ventas perdidas, debe introducirse como cambio de especificación y aplicarse a todas las políticas comparadas.

## 7. No anticipatividad y equivalencia con escenarios

La asociación de \(x,w\) a \(\mathcal N_t\) y de \(y,\bar y,I\) a \(\mathcal M_t\) representa directamente la estructura informativa. Cuando el árbol tiene un nodo por historia observable no hacen falta igualdades adicionales de no anticipatividad.

Una formulación equivalente por hojas \(s\) debe satisfacer:

\[
(x_t^s,w_t^s)=(x_t^{s'},w_t^{s'})
\quad\text{si }\xi_{1:t-1}^s=\xi_{1:t-1}^{s'},
\]

\[
(y_t^s,\bar y_t^s,I_t^s)=(y_t^{s'},\bar y_t^{s'},I_t^{s'})
\quad\text{si }\xi_{1:t}^s=\xi_{1:t}^{s'}.
\]

En el modelo binario, el precio único y \(y\) determinan \(\bar y\). En la relajación de \(w\), la igualdad de \(y\) total ya no basta para determinar cómo se reparten las ventas entre precios. **Las ventas desagregadas deben conservar la misma causalidad en cualquier relajación.** Definirlas por nodo posterior resuelve este problema desde el modelo base.

La comparación node-based versus scenario-based puede utilizarse como comprobación independiente en instancias diminutas; no es necesario mantener dos implementaciones de producción permanentemente.

## 8. Inventario acumulativo, cruces y horizonte final

Sumando (M5) a lo largo de una trayectoria se recupera

\[
I_{i,t}^s
=I_{i,0}+\sum_{u=1}^{t}R^0_{i,u}
+\sum_{\tau=1}^{t}
\mathbf1\{\tau+L_{i,\tau}^s\leq t\}x_{i,\tau}^s
-\sum_{u=1}^{t}\sum_jA_{i,j}y_{j,u}^s.
\tag{C1}
\]

El indicador acumulativo usa \(\leq t\); el indicador de recepción de (R1) usa \(=t\). Usar el indicador acumulativo en una transición recursiva volvería a recibir el mismo pedido en varios periodos.

La recepción se determina pedido a pedido. No se impone FIFO ni se supone que un pedido posterior llega después del anterior. Dos pedidos del mismo componente pueden cruzarse.

Los pedidos que llegan después de \(T\) se conservan en el registro físico del pipeline, pero no aportan disponibilidad ni salvamento dentro del horizonte evaluado. El costo de compra se carga al emitirlos. Con \(c_i>0\) y valor terminal cero, una compra que nunca puede llegar antes del cierre es estrictamente dominada en el modelo base.

El MILP base no necesita cotas arbitrarias de inventario para su linealización. Si una futura SD-LDR requiere cotas para productos binario-continuos, habrá que justificarlas específicamente y explicar si limitan la familia de políticas; ver [decision_rules.md](decision_rules.md).

## 9. Two-stage, políticas y certificados

El benchmark de dos etapas debe definirse por separado. La variante discutida para comparación fija \(x_{i,t}\) y \(w_{j,k,t}\) al inicio para todos los periodos, mientras que la formulación de entrenamiento permite ensamblaje dependiente de cada trayectoria completa.

Ese modelo combina menor adaptabilidad de precios y compras con información adicional en el ensamblaje. Su conjunto factible no está, en general, incluido en el del multistage ni lo contiene. No se debe declarar una desigualdad general entre ambos objetivos.

Una política implementable basada en TS requiere ejecutar el plan fijo de precios y compras con una regla causal de ensamblaje. Reoptimizar TS en cada periodo define otra política, TS-RH. Estos aspectos se especifican en [evaluation_framework.md](evaluation_framework.md) antes de H4.

Un óptimo certificado de este MILP es el óptimo de la **instancia finita del árbol y de la especificación v0**. No constituye por sí solo un certificado del problema estocástico sobre la distribución original ni del desempeño fuera de muestra.

Para cada resolución se registrarán estado del solver, existencia de incumbente, objetivo factible, mejor cota, gap, tolerancias, tiempo, tamaño del árbol y versión de CPLEX. Un tiempo límite con incumbente no se reportará como óptimo. Si no existe incumbente, no se consultarán ni inventarán valores de variables.

### Recourse operacional H4.2 con precios fijos

El LP posdecisión fija los precios de todo el subárbol seleccionado y el pedido de la raíz al valor ejecutado. Su objetivo sustituye el ingreso desagregado por \(\sum_m q_m\sum_j p_{j,n(m)}y_{jm}\), con precios constantes. La demanda acota cada venta con el shock de su nodo y el precio prefijado. Los balances v0, los costos y las igualdades de órdenes por periodo en TS se conservan. La llegada del pedido actual usa el lead time efectivamente revelado. [Derivación y validación H4.2](h4_2_rolling_horizon.md)

## 10. Correspondencia con el manuscrito

| Fuente | Correspondencia v0 | Precisión necesaria |
| --- | --- | --- |
| Sección 3.1, p. 6, y figura 2, p. 7 | Precios/pedidos antes del hazard; ensamblaje después | El anuncio exacto de lead times se explicita como convención v0 |
| Ecuación (1), p. 9 | Objetivo (M1) | Misma lógica económica; se sustituyen probabilidades de hojas por probabilidades de nodos |
| Ecuaciones (2)–(3), p. 9 | Demanda (D1), selección (M2) y ventas (M3)–(M4) | El PDF escribe demanda bruta; v0 recorta la demanda total en cero |
| Ecuación (4), p. 9 | Balances (R1), (R2), (M5) y equivalente (C1) | Se añade pipeline inicial explícito; con pipeline cero se recupera ese aspecto del PDF |
| Ecuaciones (5)–(7), p. 9 | Variables por nodo anterior/posterior | La historia observable debe coincidir entre generador y modelo |
| Ecuaciones (8)–(9), p. 9 | Cantidades continuas; selección binaria | No introducir integridad adicional |
| Ecuaciones (10)–(12), pp. 10–11 | Ventas desagregadas y objetivo lineal | Equivalencia exacta con precios binarios y el mismo tratamiento de demanda |
| Descripción verbal de two-stage, p. 8 | Benchmark pendiente de definición explícita | El PDF menciona pricing en recourse, diferente de la variante del código revisado en la conversación |
| Ecuaciones (13)–(16), pp. 12–13 | Referencia para la revisión de LDR en H3 | No forman parte de H2 ni fijan la familia definitiva |

Para verificar la equivalencia del modelo base con las ecuaciones originales se comenzará con fixtures donde la demanda bruta sea no negativa en todos los precios y nodos. Las pruebas de demanda recortada se identificarán separadamente.

## 11. Criterio de aceptación de H2

H2 se considera completo cuando el modelo CPLEX reproduce los resultados analíticos de [validation_plan.md](validation_plan.md), respeta todas las transiciones e información de este documento, supera una comprobación independiente de balances y objetivo y produce resultados trazables. Los tests del núcleo que no necesitan solver deben poder ejecutarse aunque CPLEX no esté disponible; las pruebas de integración omitidas por falta de entorno deben señalarse como omitidas, nunca como aprobadas.

El cierre de H2 no autoriza a decidir automáticamente la familia LDR, adaptar una política bibliográfica no revisada o comenzar trabajo de escalabilidad. Esas tareas tienen sus propios hitos en [research_plan.md](research_plan.md).
