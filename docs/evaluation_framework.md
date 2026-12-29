# Protocolo de comparación fuera de muestra

**Proyecto:** ATO-Pricing. **Versión:** plan v0, 21 de diciembre de 2026. **Estado:** H3.1–H3.2 validados localmente; LDR y comparación completa pendientes. Este documento no acredita resultados LDR.

El primer objetivo es obtener una comparación pequeña, reproducible y económicamente interpretable de las políticas. La escalabilidad se estudia después de verificar que las políticas están bien definidas, son causales y aportan diferencias relevantes. La evaluación compara políticas completas de precio, pedido y asignación, aunque una LDR parametrice únicamente precios.

Las convenciones v0 de este documento son propuestas operativas para comenzar de forma reproducible. No deben atribuirse al usuario como decisiones expresas ni al manuscrito como hechos que este no especifica; su registro y revisión corresponden a [decisiones y supuestos](decisions.md).

Este documento se complementa con [modelo matemático](mathematical_model.md), [estructura de información](information_structure.md), [reglas de decisión](decision_rules.md), [plan de validación](validation_plan.md) y [fuentes y auditoría](sources_and_audit.md). Las discrepancias entre manuscrito, código original y convenciones v0 deben conservarse en el registro de auditoría.

## 1. Contrato operativo v0

### 1.1. Orden de eventos

La convención v0 es precio/pedido antes de la demanda actual. Para cada período t:

| Momento | Información disponible | Acción o actualización |
|---|---|---|
| Inicio | Historia observada hasta t−1; inventario final previo; pipeline de pedidos anteriores | Recibir los componentes cuya fecha de llegada es t. |
| Predecisión | Inventario disponible después de recepciones; pipeline pendiente; historia de shocks hasta t−1; parámetros públicos del modelo | Elegir precios p_t y pedidos x_t. |
| Revelación | Se observan conjuntamente los shocks actuales de demanda ε_t, δ_t y el vector de lead times potenciales L_t | Calcular la demanda bajo los precios elegidos y registrar cuándo llegarán los pedidos actuales. |
| Posdecisión | Todo lo anterior, demanda actual y decisiones p_t, x_t ya irrevocables | Elegir ensamblaje/ventas y_t usando exclusivamente inventario disponible. |
| Cierre | Ventas y recursos consumidos | Registrar demanda no servida, inventario final, costos y pipeline; avanzar a t+1. |

Los lead times son enteros y L_it ≥ 1. Un pedido emitido en t llega al comienzo de t+L_it y no puede alimentar ensamblajes del mismo período t. La incertidumbre del plazo se resuelve al revelarse L_it después de decidir el pedido. Las fechas de llegada de pedidos anteriores ya se conocen cuando se eligen los siguientes precios.

La v0 supone observación completa de ε_t, δ_t y L_t después de la revelación, incluso si hay ventas perdidas. L_it se genera y se revela como shock potencial del componente i y período t aunque x_it=0. Es una convención informativa explícita de esta versión, no una consecuencia automática del manuscrito. Un modelo con lead times ocultos hasta la recepción o con demanda censurada por ventas requeriría otra filtración y otro experimento.

Las características exógenas de una regla de precio en t, φ_t, solo pueden contener shocks hasta t−1. El estado admisible para SD-LDR es el estado propio de la política, observado después de las recepciones de inicio de t y antes del pedido actual. No puede incluir el lead time del pedido que todavía no se ha decidido ni la demanda actual.

### 1.2. Demanda no negativa y registro de diferencias

La demanda de simulación v0 es:

\[
D_{jt}^{v0}=\max\{0,D_{jt}^{PDF}(p_{jt};\epsilon_t,\delta_{jt})\}.
\]

El operador de truncamiento en cero se añade explícitamente en v0: no figura en la expresión de demanda del PDF. Debe aplicarse de forma coherente en entrenamiento y evaluación, y registrarse como diferencia matemática. Incluir un caso sin truncamientos para comprobar equivalencia y un caso con demanda bruta negativa para verificar el comportamiento adoptado. No aplicar el truncamiento únicamente dentro del simulador.

### 1.3. Interfaz de una política completa

Una política debe definir dos mapas causales: un mapa previo que devuelve precio y pedido, y un mapa posterior que devuelve asignación. El primero recibe historia hasta t−1 y estado disponible; el segundo recibe además los shocks actuales, la demanda calculada y las decisiones ya ejecutadas.

El simulador conserva la trayectoria futura, pero esos valores no forman parte de la entrada de ninguno de los mapas. Tampoco se puede entregar una semilla que permita a la política reconstruir el futuro realizado del panel test. Las semillas internas de planificación pertenecen a un flujo separado.

## 2. Modelos de entrenamiento y políticas ejecutables

| Etiqueta | Definición y alcance |
|---|---|
| MS-TREE | MILP multietapa sobre un árbol finito, con no anticipatividad acorde al contrato v0. Es el modelo de referencia de entrenamiento. Su certificado de optimalidad pertenece a ese árbol y formulación. |
| MS-RH | Política fuera de muestra que resuelve problemas multietapa condicionales, ejecuta la decisión de la época actual y reoptimiza con la nueva información. Es la extensión operativa elegida para MS-TREE. |
| REL-EVAL-RH | Referencia opcional que redondea una relajación libre y resuelve un LP de precios fijados en cada ventana. Después del evento, conserva el precio y pedido de la raíz. [Validación H3.6](h3_6_rel_eval_validation_report.md) |
| E-LDR-V | Pesos afines por precio candidato, historia exógena; argmax. |
| SD-LDR-V | Misma representación vectorial más inventario disponible propio. |
| E-LDR-S | Precio escalar afín en historia exógena; proyección al catálogo. |
| SD-LDR-S | Precio escalar afín en historia exógena e inventario propio; proyección al catálogo. |
| TS-CLAIRVOYANT | Diagnóstico de entrenamiento anticipativo; no ejecutar como política causal. |
| TS-COMMIT | Precios y pedidos de todo el horizonte elegidos inicialmente y ejecutados como compromiso. La asignación posterior debe ser causal y se completa respetando esos compromisos. |
| TS-RH, H4.1 | Reoptimiza el modelo two-stage causal en cada ventana fija y ejecuta sus decisiones actuales. Conserva únicamente el precio y pedido de la raíz al condicionar la posdecisión. |
| LIT-ADAPT | Adaptación documentada de una política pertinente de la literatura. Su selección y especificación exacta siguen pendientes de auditoría; no existe todavía un benchmark validado. |

La comparación principal debe mostrar todas las políticas válidas en una única tabla. TS-RH tiene una fila propia en H4.1 y conserva a TS-COMMIT como referencia histórica. Si LIT-ADAPT todavía no está especificada o alguna política no obtiene una solución entrenada válida, mostrar ese estado sin inventar resultados.

No interpretar el beneficio de MS-RH como óptimo global fuera de muestra, ni como cota para las otras políticas. Tampoco exigir que el orden observado fuera de muestra reproduzca el orden de objetivos de entrenamiento. Una dominancia de entrenamiento solo es esperable cuando los conjuntos de políticas están efectivamente anidados, usan el mismo árbol, información, dominio, costos y restricciones, y los certificados son comparables.

### 2.1. Atención especial a two-stage

Si el modelo original fija precios/pedidos inicialmente pero permite que la asignación de cada período use toda la trayectoria futura, su recourse es anticipativo respecto de una ejecución secuencial. Su objetivo entrenado no es el beneficio esperado de una política causal ejecutable.

H3.2 implementó ambas variantes: TS-COMMIT con causalidad también en entrenamiento y TS-CLAIRVOYANT como diagnóstico del recourse anticipativo. Véase [informe H3.2](h3_2_two_stage_validation_report.md). La evaluación siempre usa asignación causal.

## 3. Controlador operacional y horizonte restante

**Alcance histórico de esta sección.** El horizonte restante se conserva para H4 c2 y los protocolos LDR existentes. Las nuevas comparaciones controladas de MS-RH, TS-RH y REL-EVAL-RH se rigen por la [especificación de ventana fija de H4.1](h4_1_rolling_horizon.md). Interpretar TS-COMMIT frente a MS-RH en c2 como evidencia diagnóstica de ese protocolo.

**H4.2.** MS-RH, TS-RH y REL-EVAL-RH comparten la predecisión de horizonte fijo. La comparación nueva utiliza una posdecisión LP sobre un subárbol del árbol ya resuelto. H4.1 queda como comparador de reoptimización completa. El piloto H4.2 separa esa comparación de los resultados oficiales c2 y de las LDR. [Protocolo H4.2](h4_2_rolling_horizon.md)


Para el primer piloto, cada problema de planificación utiliza todo el horizonte restante T−t+1. El problema posterior a la revelación de t incluye la asignación actual y la continuación t+1,…,T. Así se pospone la elección de aproximaciones terminales asociadas a un horizonte de planificación truncado.

El controlador común se define por sus tiempos de decisión, restricciones físicas, costos y ley de generación de escenarios condicionales. Sus restricciones de precios y compromisos dependen de la política:

- **MS-RH:** antes de la revelación, precios y pedidos actuales son libres dentro de su dominio; después, se fijan las decisiones ejecutadas y se optimiza la asignación actual con continuación futura.
- **E-LDR y SD-LDR:** el precio actual procede de la regla congelada. El controlador optimiza pedidos y asignaciones; en la continuación respeta la regla de precios correspondiente y sus coeficientes congelados. SD-LDR utiliza estados futuros planificados dentro de la optimización y el estado real de su propia trayectoria cuando vuelve a ejecutarse.
- **TS-COMMIT:** el controlador respeta todos los precios y pedidos previamente comprometidos, y completa las asignaciones usando información causal.

El controlador utiliza escenarios de planificación independientes del futuro realizado de test y condicionados únicamente a información ya observada. Antes del precio no puede fijar la demanda actual realizada en la raíz. Después de la revelación sí puede fijar esa demanda y el lead time actual, manteniendo fijos precio y pedido.

«Mismo controlador» significa misma lógica económica e informativa, no mismos pedidos o asignaciones. Los precios diferentes pueden justificar decisiones operativas diferentes. No usar una política miope de asignación como sustituto implícito: consumir componentes compartidos hoy modifica oportunidades futuras. Si se utiliza una asignación simple para depurar el simulador, identificarla como política auxiliar.

Para las cuatro LDR, congelar características, coeficientes, normalización y selector. El catálogo es común en la comparación principal: V usa argmax, S precio más cercano (empate al menor precio); ejecutar S continuo es otro experimento. En E las decisiones futuras de precio pueden calcularse para cada historia del árbol y fijarse como parámetros (LP operacional, sin selectores binarios necesarios). En SD el selector futuro depende de inventarios endógenos; una continuación con pesos relajados, estados congelados o precios libres es una aproximación distinta que debe declararse. No considerar completa la política SD hasta validar su controlador, ni sacrificar la causalidad para mantener un LP. La ausencia de binarias de pricing se exige en entrenamiento LDR, no se presupone que todo controlador discreto exacto pueda ser LP. Véanse [reglas de decisión](decision_rules.md). La decodificación forma parte de la política. Si una E-LDR debe mapear un precio propuesto a un catálogo, ese paso no puede introducir dependencia del estado inadvertidamente. No reentrenar coeficientes, reajustar interceptos ni permitir un precio libre en la raíz durante test.

## 4. Trayectorias comunes y estados propios

### 4.1. Common random numbers

Dentro de una réplica, todas las políticas reciben la misma trayectoria de primitivas exógenas ε, δ y L. La demanda se recalcula al precio que eligió cada política. Mantener demandas realizadas iguales cuando los precios difieren eliminaría parte del mecanismo investigado.

El entorno de suministro se genera por componente y período potencial de pedido, incluyendo períodos con pedido cero. No consumir una secuencia aleatoria distinta según el número de pedidos efectivamente emitidos. Cuando haya más de un lote posible por período, el índice del shock potencial debe incluir un identificador de lote definido previamente.

La v0 mantiene el proceso de shocks exógeno a las acciones. Si posteriormente se incorpora una distribución de plazo dependiente de cantidad o proveedor, compartir primitivas uniformes y transformarlas mediante el kernel condicional apropiado; no imponer plazos idénticos artificialmente. Ese cambio requiere una nueva versión del experimento.

Cada política actualiza su inventario, ventas y pipeline con sus propias decisiones. Ninguna puede usar el inventario o plan de otra como sustituto de su estado. Los shocks pueden ser comunes aunque los estados y demandas sean diferentes.

### 4.2. Separación de aleatoriedad

Registrar por separado semillas o identificadores de instancia estructural, entrenamiento, validación, test y planificación online. La instancia estructural fija BOM, costos, catálogo y demás parámetros del sistema; cambiar una semilla de test no puede cambiar la fábrica.

La planificación online utiliza flujos distintos del test. Cuando sea coherente, compartir también primitivas de planificación entre políticas para reducir ruido de comparación. Si sus árboles o necesidades de muestreo difieren, registrar el mecanismo de correspondencia; compartir simplemente un entero de semilla no acredita que estén enfrentando el mismo entorno.

## 5. Beneficio, no servicio y condiciones terminales

Bajo la contabilidad v0, el beneficio de una trayectoria es:

\[
\Pi_\pi=\sum_{t=1}^{T}\left[
\sum_j p_{jt}^{\pi}y_{jt}^{\pi}
-\sum_i c_i x_{it}^{\pi}
-\sum_i h_i I_{it}^{\pi}
\right],
\]

donde I_it es inventario al cierre del período, después del ensamblaje. Si los parámetros del caso varían con t, utilizar los coeficientes temporales correspondientes. Confirmar esta contabilidad frente al modelo matemático durante H0; cualquier costo adicional descubierto exige documentar y propagar la decisión adoptada a todas las políticas.

La demanda no servida es u_jt=D_jt−y_jt ≥ 0. En v0 son ventas perdidas, sin backlog y sin penalización monetaria adicional por no servicio. Su efecto económico entra a través de ingresos no obtenidos; las unidades y tasas de no servicio se reportan como métricas operativas. No introducir una penalización de otro artículo en una sola política.

El valor terminal es cero para inventario y pipeline: no hay salvamento ni ingresos ficticios por pedidos que lleguen después de T. Aplicar mantenimiento sobre inventario de cierre también en t=T. Cargar cada pedido una vez. Los pedidos cuya recepción ocurre después del horizonte no generan inventario disponible dentro del horizonte.

Usar el mismo inventario y pipeline inicial para todas las políticas. En v0 las compras del pipeline inicial ya están pagadas: son costo hundido anterior al horizonte y no se vuelven a cargar cuando llegan. Sí se registra el mantenimiento del inventario que generen durante el horizonte. Registrar inventario y pipeline finales aunque su valor terminal sea cero.

El piloto finito no utiliza calentamiento. Un estudio de operación estacionaria, un horizonte recortado H<T−t+1 o una función terminal estimada pertenecen a experimentos posteriores y deben identificarse como cambios del protocolo.

## 6. Entrenamiento, validación y estimación pareada

### 6.1. Bloques independientes

Usar R bloques independientes. Cada bloque r contiene su entrenamiento, validación cuando corresponda y panel test independiente de N trayectorias. Dentro del bloque, todas las políticas comparten las primitivas de test. Entre bloques, no reutilizar el panel de prueba en este primer diseño.

La arquitectura básica y el procedimiento de selección de parámetros se fijan antes del test. La validación puede elegir una agregación, regularización, parámetros de una política publicada o una decodificación entre alternativas predefinidas. Congelar la elección del bloque y los coeficientes antes de abrir su panel test. No ajustar políticas mirando resultados test.

Una política que no requiere entrenamiento estimativo no necesita un paso de aprendizaje artificial: el bloque identifica sus escenarios iniciales y aleatoriedad interna de planificación. Toda información estimada a partir de datos, si existe, debe respetar la misma separación de muestras.

### 6.2. Diferencias, error estándar e intervalo

Para políticas A y B, calcular la diferencia media pareada dentro de cada bloque:

\[
d_r^{A,B}=\frac{1}{N}\sum_{n=1}^{N}
\left(\Pi_{A,r,n}-\Pi_{B,r,n}\right).
\]

El estimador global y su dispersión entre bloques son:

\[
\widehat\Delta_{A,B}=\frac{1}{R}\sum_{r=1}^{R}d_r^{A,B},
\qquad
s_d^2=\frac{1}{R-1}\sum_{r=1}^{R}
\left(d_r^{A,B}-\widehat\Delta_{A,B}\right)^2.
\]

\[
SE(\widehat\Delta_{A,B})=\frac{s_d}{\sqrt R},
\qquad
IC_{95\%}\approx\widehat\Delta_{A,B}
\pm t_{0.975,R-1}\,SE(\widehat\Delta_{A,B}).
\]

Este intervalo t es un resumen aproximado entre bloques independientes, con soporte limitado si R es pequeño. Mostrar también los d_r y la variación entre entrenamientos. No tratar R×N resultados como independientes: varias trayectorias comparten una política entrenada. No juntar diferencias de distintas celdas de incertidumbre para inflar artificialmente el tamaño de muestra.

Predefinir los contrastes de estado SD-LDR-V menos E-LDR-V y SD-LDR-S menos E-LDR-S; los contrastes de representación E-LDR-S menos E-LDR-V y SD-LDR-S menos SD-LDR-V; y, como diagnóstico de interacción, la diferencia de los dos efectos de estado. Todos sobre el mismo catálogo, mismas características por bloque y trayectorias pareadas. MS-RH y TS-COMMIT son referencias. Otros contrastes son exploratorios. Evitar proclamar dominancia general a partir de un intervalo o de un solo sistema pequeño.

### 6.3. Tamaño diagnóstico

Propuesta inicial: R=5 y N=50–100 por celda. Es una escala diagnóstica, no un cálculo de potencia ni una garantía de precisión. Comenzar con una corrida de integridad mucho menor, sin extraer conclusiones estadísticas, y luego ejecutar el panel definido.

Si la precisión resulta insuficiente, ampliar mediante una regla documentada basada en un piloto de desarrollo separado o en una meta de error estándar predefinida. No detener el muestreo cuando aparezca significancia ni seleccionar políticas según el test que se reportará como confirmatorio.

## 7. Matriz inicial de experimentos

### 7.1. Sistema pequeño común

Usar una instancia estructural con componentes compartidos, por ejemplo una BOM tipo W de dos productos y tres componentes y pocos precios. Comenzar con T=4 y comprobar que la reposición puede afectar ventas dentro del horizonte; no exigir dos ciclos completos en esta primera comparación. Si el efecto terminal domina la interpretación, estudiar después T=6 como cambio explícito del experimento. Conservar parámetros económicos documentados y evitar una disponibilidad de inventario tan abundante que haga irrelevante la reposición.

El árbol de entrenamiento debe ser pequeño y su construcción estar documentada. Reducir el tamaño mediante muestreo no autoriza a eliminar por conveniencia la independencia, correlación o soporte del proceso que se pretende estudiar. La muestra y la ley generadora son objetos distintos.

### 7.2. Dos niveles por fuente de incertidumbre

| Celda | Demanda | Lead times | Propósito |
|---|---|---|---|
| U00 | Dispersión baja | Dispersión baja | Referencia con menor dificultad informativa. |
| U10 | Dispersión alta | Dispersión baja | Aislar el efecto de incertidumbre de demanda. |
| U01 | Dispersión baja | Dispersión alta | Aislar el efecto de incertidumbre de suministro. |
| U11 | Dispersión alta | Dispersión alta | Examinar su interacción en el mismo sistema. |

Definir los niveles antes del test, mantener BOM, costos, estado inicial, catálogo y horizonte, y preservar medias y estructura de dependencia siempre que sea posible. Para lead times enteros positivos, L=2 frente a L∈{1,3} con probabilidades iguales ilustra un contraste de dispersión con media común; usarlo solo si es compatible con el caso y la ley elegidos en H1. Las dependencias entre componentes deben especificarse aparte.

Para demanda, mantener medias de las primitivas no asegura medias de demanda realizadas iguales cuando actúa el truncamiento en cero. Reportar el efecto del truncamiento por precio y no atribuir exclusivamente a varianza un cambio que también modifica la demanda media.

La primera entrega empírica es una tabla con todas las políticas válidas en una celda de referencia declarada. Ejecutar las otras tres celdas después de verificar esa corrida. Esta matriz estudia incertidumbre con tamaño estructural fijo; no es todavía un experimento de escalabilidad. Añadir más productos, componentes, períodos o escenarios queda para H5.

## 8. Métricas y tablas de salida

La tabla de entrenamiento distingue objetivo relajado V, objetivo continuo S, beneficio discreto reoptimizado (solo si válido), beneficio causal OOS, dimensiones, clase de problema, método, certificado y tiempo. No comparar estos objetivos heterogéneos como una misma magnitud. Registrar desviaciones del simplex, saturación/proyección, precios, diferencias de proyección y aproximaciones de continuación. El número de coeficientes no equivale al esfuerzo total.

La tabla principal debe incluir:

- Beneficio medio fuera de muestra y dispersión entre bloques.
- Diferencias pareadas absolutas e intervalos respecto de referencias predefinidas.
- Ingresos, compras y mantenimiento, para reconciliar el beneficio.
- Demanda, ventas, unidades no servidas, nivel de servicio, inventario medio/final y pipeline final.
- Estado del entrenamiento, certificado o gap disponible, tiempo offline y esfuerzo de solución online por separado.
- Frecuencia de activación del fallback y de fallos que impidan ejecutar una política.

Definir el fill rate de manera reproducible —por ejemplo, ventas totales divididas por demanda total en el panel— y marcar denominador cero como no definido. Reportar también métricas por producto cuando la agregación pueda ocultar una asignación desigual de componentes compartidos. Una mejora de servicio puede provenir de precios que reducen demanda; interpretarla junto con volumen, precios y beneficio.

Porcentajes de mejora requieren una referencia con denominador significativo. Si su beneficio es cero, muy pequeño o negativo, privilegiar diferencias monetarias absolutas. No usar porcentajes inestables para ordenar políticas.

Los tiempos de esta fase informan sobre viabilidad práctica del piloto. No acreditan una contribución de escalabilidad ni una comparación justa de velocidad entre formulaciones con gaps diferentes.

## 9. Estado del solver y fallback

### 9.1. Estados que deben distinguirse

Registrar al menos: óptimo certificado dentro de tolerancias; incumbente factible sin certificado solicitado; infactible; no acotado; límite sin incumbente; error de formulación/solver; entorno CPLEX no disponible. Conservar límite de tiempo, tolerancias, mejor cota y gap cuando el solver los proporcione. No confundir factibilidad con optimalidad, ni ausencia de certificado con prueba de suboptimalidad.

Si una formulación SD-LDR no tiene una representación admitida por CPLEX o solo se resuelve mediante una heurística, identificar la clase realmente ejecutada y sus garantías. Este protocolo no presupone que cualquier producto entre coeficientes y estados sea un MILP. La decisión corresponde a H3 y al análisis de [reglas de decisión](decision_rules.md).

Una política sin solución de entrenamiento válida se registra como no disponible para evaluación. No convertirla silenciosamente en otra política. Un entorno sin CPLEX tampoco es evidencia de que el modelo falle ni habilita a reportar tiempos o resultados simulados.

### 9.2. Fallback operacional predefinido

Antes de ejecutar test, definir una respuesta causal ante fallo de una optimización online. El objetivo del piloto pequeño es no necesitarla, pero su ausencia no puede provocar filtrado selectivo de trayectorias difíciles.

Propuesta para v0, a validar contra las restricciones efectivas: conservar decisiones irrevocables y compromisos de TS; conservar el precio admisible ya dado por una LDR o un plan; elegir pedido cero si el pedido actual todavía es libre; asignar cero unidades si no se obtiene otra asignación factible. En MS-RH, si el fallo ocurre antes de producir precio, usar un precio de referencia del catálogo fijado antes del test. Registrar la demanda no servida y todos los costos resultantes.

Una LDR que devuelve un precio fuera del dominio necesita un decodificador o protocolo de recuperación definido y validado antes del test. No resolver ese fallo concediéndole silenciosamente un precio libre de MS-RH. Si no existe una acción de precio válida bajo la política especificada, declarar que su definición operativa está incompleta.

Esta construcción requiere ausencia de mínimos de servicio, pedidos obligatorios u otras restricciones que la hagan infactible; verificarla en H2/H3. Si dichas restricciones existen, diseñar previamente una recuperación causal de factibilidad y documentarla.

El fallback forma parte de la política efectivamente evaluada. No ocultar su activación, no excluir las trayectorias y no imputarles beneficio favorable. Reportar desempeño de la política con fallback y señalar que la aceptación del piloto sin fallos sigue pendiente. Si no puede construirse una continuación físicamente válida, declarar la trayectoria no ejecutable y detener la interpretación de ese resultado como beneficio operativo.

## 10. Criterios de validación de la comparación

Estos controles complementan [el plan de validación](validation_plan.md):

1. **Causalidad:** dos trayectorias con el mismo prefijo observado y distinta continuación oculta producen la misma decisión actual, usando la misma aleatoriedad interna de planificación y una regla de desempate reproducible. Controlar también la decisión posterior a la revelación con su prefijo correspondiente.
2. **Cronología física:** ningún pedido alimenta ensamblaje antes de llegar; recepciones, inventario y pipeline se actualizan una sola vez. Probar cruces de pedidos cuando L permita que un pedido posterior llegue antes.
3. **Contabilidad:** el ledger de una política fija en una instancia manual coincide con el cálculo directo de ingresos y costos; no duplicar costos del pipeline inicial.
4. **Shocks comunes:** distintos patrones de pedido conservan los mismos shocks potenciales indexados; precios distintos pueden producir demandas diferentes bajo shocks comunes.
5. **Reglas congeladas:** coeficientes, normalización, parámetros elegidos y decodificación permanecen invariables durante test. Cada SD-LDR utiliza su estado propio.
6. **Separación de muestras:** escenarios de planificación, validación y futuro test no se confunden; todas las semillas y artefactos de configuración quedan identificados.
7. **Replay del árbol:** reproducir íntegramente una solución sobre su propio árbol recupera su objetivo, con las mismas probabilidades y contabilidad. No exigir esa identidad a MS-RH cuando cambia el conjunto de escenarios o reoptimiza con una aproximación distinta.
8. **Certificados y completado:** toda cifra identifica política operativa, versión del controlador, estado del solver y fallback. Las comparaciones de dominancia usan únicamente condiciones matemáticas que realmente correspondan.

No usar una prueba de igualdad exacta de acciones cuando existen múltiples óptimos sin un desempate definido. Para comprobar causalidad, fijar un desempate o elegir una instancia de prueba con decisión relevante única; diferencias debidas a tolerancias o incumbentes deben investigarse antes de atribuirlas a información futura.

## 11. Hitos y alcance de la primera instrucción a CODEX

| Hito | Resultado requerido | Condición de salida |
|---|---|---|
| H0 — Auditoría | Inventario del repositorio y entorno, ecuaciones, dominios, costos, información y discrepancias | Contrato v0 trazable y decisiones pendientes identificadas. |
| H1 — Generación de escenarios | Ley de primitivas y generador auditados; separación entre muestreo, árbol y panel OOS | Soporte, probabilidades, historia compartida y momentos de revelación correctos en ejemplos pequeños. |
| H2 — MILP base en CPLEX | MS-TREE mínimo y checker de física, ledger y replay de su solución; instancia manual y árbol pequeño | Balances, objetivo, dominio de precios y no anticipatividad verificados; estado CPLEX documentado. |
| H3 — Políticas y elección de LDR | Primero simulador causal completo y MS-RH; después TS, E-LDR, SD-LDR y selección/adaptación de literatura | Cada política tiene mapas pre/post, entrenamiento, completado, tratamiento discreto, garantías y fallback explícitos. |
| H4 — Comparación OOS | Primera tabla conjunta y, después, matriz 2×2 de incertidumbre | Paneles separados, bloques pareados, métricas reconciliadas y conclusiones exploratorias identificadas. |
| H5 — Escalabilidad | Diseño focalizado en los cuellos de botella y políticas de interés identificados | Calidad, tiempo y garantías comparados con un presupuesto coherente. |
| H6 — Managerial insights | Experimentos económicos dirigidos a mecanismos observados | Separar efectos de precio, estado, demanda y suministro; evitar generalizar desde una sola instancia. |

**El encargo inicial H0–H2 es histórico.** El encargo vigente [02_vector_ldr](../prompts/02_vector_ldr.md) cubre H3.3.1–2; la comparación OOS completa sigue fuera de alcance. El documento especifica las fases posteriores para que los componentes iniciales permitan realizarlas sin ambigüedad.

La secuencia de implementación posterior es simulador causal y MS-RH antes de añadir las demás políticas. El propósito es disponer primero de una referencia verificable y de una única contabilidad operativa común.

## 12. Literatura: evidencia verificada y trabajo pendiente

### Gioia, Fadda y Brandimarte (2024)

*Rolling horizon policies for multi-stage stochastic assemble-to-order problems*, International Journal of Production Research 62(14), 5108–5126. [DOI](https://doi.org/10.1080/00207543.2023.2283570). [Texto de autores, arXiv v3](https://arxiv.org/html/2210.00491v3).

El artículo es pertinente para estudiar desempeño fuera de muestra mediante rolling horizon y efectos del horizonte de planificación. Su §3.2 observa demanda, asigna inventario y después produce componentes. Su demanda raíz conocida no puede trasladarse al precio/pedido previo a demanda de v0. También deben auditarse las diferencias en precios, capacidades, dominios y costos antes de reutilizar algoritmos o código.

### Oh, Sourirajan y Ettl (2014)

*Joint Pricing and Production Decisions in an Assemble-to-Order System*, Manufacturing & Service Operations Management 16(4), 529–543. [DOI y página del artículo](https://pubsonline.informs.org/doi/10.1287/msom.2014.0492). [Página de los autores en IBM Research](https://research.ibm.com/publications/joint-pricing-and-production-decisions-in-an-assemble-to-order-system).

El resumen verificado describe una política base-stock/list-price dependiente de estado y una heurística que coordina reposición, precios y asignación. Eso justifica investigarlo como candidato, pero no permite reconstruir fielmente su algoritmo ni transferir sus garantías. Recuperar el texto completo y preparar una tabla de hipótesis, decisiones, información, plazos, demanda, horizonte y adaptación. Hasta completar esa revisión, mantener LIT-ADAPT como selección pendiente; no llamar «política de Oh et al.» a una regla base-stock creada para el proyecto.

Una política publicada completa y una ablation que reutilice solo su regla de precios son objetos diferentes. Si se estudian ambas, deben ocupar filas separadas y explicar qué decisiones conserva cada una. El registro consolidado de evidencia y limitaciones pertenece a [fuentes y auditoría](sources_and_audit.md).
