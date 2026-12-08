# Plan de investigación e implementación

Estado: plan de trabajo, sin resultados nuevos. Fecha: 8 de diciembre de 2026.

## 1. Pregunta central

¿Cuánto mejora la coordinación de precios, reposición y ensamblaje cuando demanda y lead times son inciertos, y qué parte de ese valor puede conservarse con reglas de decisión compactas y ejecutables?

La contribución propuesta combina formulación multietapa, comparación de reglas de precios y evidencia operacional. La novedad frente a la literatura debe comprobarse mediante revisión; no se da por establecida en este documento.

El primer objetivo empírico es pequeño: determinar si las políticas difieren de manera relevante bajo la misma información, el mismo sistema físico y una evaluación fuera de muestra. Solo después se justificará invertir en escalabilidad.

## 2. Preguntas de investigación

| Pregunta | Comparación o evidencia necesaria |
|---|---|
| ¿La incertidumbre está representada correctamente? | Auditoría del generador, cronología y distribuciones; fixtures con prefijos compartidos. |
| ¿La dependencia del estado aporta valor dentro de las familias elegidas? | E-LDR frente a SD-LDR híbrida, mismo selector de precio, mismas features exógenas y mismo controlador operativo. |
| ¿Qué dimensiones de la regla son necesarias? | Historia completa frente a memoria limitada, agregación fija y features del estado; separar reducción exacta de restricción de familia. |
| ¿Qué se gana con adaptación multietapa? | MS-RH frente a TS-COMMIT y, opcionalmente, TS-RH, explicando sus diferencias informativas. |
| ¿Cómo se compara con políticas pertinentes de la literatura? | Reproducción del algoritmo original en su dominio y adaptación documentada a nuestro dominio. |
| ¿Cuándo compensa computacionalmente cada política? | Entrenamiento, tiempo online, memoria, gap y calidad económica en una fase posterior. |
| ¿Qué explica los resultados? | Cambios controlados de incertidumbre, elasticidad, componentes comunes y costo de inventario. |

El objetivo de SD-LDR no es necesariamente disponer de información externa adicional. El estado resume el efecto de la historia y de las decisiones de la propia política; puede mejorar una representación restringida sin ampliar la filtración.

## 3. Estrategia de código

Construir un núcleo nuevo y modular dentro de un repositorio de trabajo controlado, conservando el legado como referencia. Esto permite corregir de forma trazable los problemas informativos y cambiar de solver sin trasladar automáticamente los supuestos ocultos.

No es necesario rehacer todos los datos o utilidades desde cero. Se podrán reutilizar instancias, parámetros y lógica independiente del solver una vez contrastados. La unidad de migración es un modelo validado, no una lista de llamadas a la API de Gurobi.

El contrato de entorno está en [AGENTS.md](../AGENTS.md). La evidencia de la revisión está en [sources_and_audit.md](sources_and_audit.md).

## 4. Hitos y criterios de salida

| Hito | Trabajo | Entregable y criterio de salida |
|---|---|---|
| **H0 — Auditoría y entorno** | Inspeccionar destino, legado, fuentes, versiones y disponibilidad real de CPLEX; contrastar supuestos. | Informe con commit inspeccionado, mapa ecuación→implementación prevista, diferencias clasificadas y estado del solver. |
| **H1 — Datos, incertidumbre e información** | Separar instancia, proceso aleatorio y árbol; implementar cronología DHD y pipeline. | Generador pequeño y reproducible; validación de probabilidades, historia, primera incertidumbre y llegadas. |
| **H2 — MILP base CPLEX** | Construir modelo por nodos pre/post, resolver fixtures y verificar solución por una vía independiente. | Base validada con óptimos analíticos, balances, reporte de solver y un ejemplo mínimo reproducible. |
| **H3 — Políticas ejecutables y LDR** | Implementar simulador causal y MS-RH; definir TS-COMMIT; cerrar formulación LDR; incorporar E-LDR, SD-LDR y política de literatura una a una. | Cada política tiene entrenamiento, decisión pre/post, estado, exportación y replay; elección LDR y adaptación bibliográfica documentadas. |
| **H4 — Primera comparación fuera de muestra** | Ejecutar piloto pequeño con shocks comunes, varias réplicas y pruebas diagnósticas. | Una tabla común de beneficio, diferencias pareadas, servicio, inventario, tiempos y fallos; sin conclusiones de escalabilidad. |
| **H5 — Escalabilidad** | Aumentar tamaño y estudiar las limitaciones detectadas en H4. | Fronteras tamaño–tiempo–calidad, propuestas concretas de reducción, formulaciones o descomposición justificadas por evidencia. |
| **H6 — Managerial insights** | Diseños controlados sobre factores económicos y operativos relevantes. | Interpretación causal de comparaciones de diseño y reglas prácticas apoyadas por resultados robustos. |

El primer prompt comprende H0–H2. Se debe terminar ese bloque con evidencia revisable antes de pasar a H3. Esto es un límite del encargo inicial, no una petición de permiso para cada cambio de archivo.

Si CPLEX no está disponible en el entorno remoto, H0–H1 y la preparación del modelo pueden avanzar. H2 no se considera validado hasta realizar las resoluciones exigidas.

## 5. Qué hacer dentro de H1

Auditar antes de ampliar el generador. El proceso de incertidumbre y su discretización no son lo mismo.

1. Documentar la ley conjunta de epsilon, delta y L, sus parámetros, observabilidad y dependencias.
2. Contrastar el soporte temporal del árbol con las decisiones que lo consultan.
3. Sustituir etiquetas implícitas por nodos y probabilidades explícitos.
4. Implementar una distribución finita pequeña y casos deterministas para probar el contrato.
5. Añadir un primer proceso estocástico simple, configurable y reproducible.
6. Mantener la generación de trayectorias de test separada del árbol de entrenamiento.

No es necesario implementar inmediatamente correlación temporal, estacionalidad, factores latentes, aprendizaje de demanda y lead times parcialmente observables. Sí es necesario que el diseño no los confunda con un árbol independiente y que los supuestos actuales sean visibles.

La clasificación de distribuciones importa: max(0,Z), con Z normal, es una normal rectificada con masa en cero; una normal condicionada a ser no negativa es otra distribución. El recorte de delta y el recorte de la demanda total también son operaciones distintas.

## 6. Qué resolver antes de programar LDR

En H3 se redactará una decisión breve y verificable:

- ¿Se parametrizan solo precios o también decisiones operativas? La primera comparación propuesta parametriza precios.
- ¿La salida de la regla es un vector de pesos relajados, scores por precio o un precio latente escalar?
- ¿Cómo se selecciona un precio de la grilla y cómo se resuelven empates?
- ¿Las features son observables, necesarias, redundantes o una restricción deliberada?
- ¿Se optimiza una familia continua, una familia con coeficientes discretizados o una aproximación heurística?
- ¿Qué garantiza el solver y qué queda fuera de esa garantía?

El documento [decision_rules.md](decision_rules.md) desarrolla estas opciones. No reimplementar la heurística iterativa del legado como camino obligatorio; tampoco asumir sin demostración que toda SD-LDR es un MILP.

## 7. Primera matriz de políticas

| Identificador | Papel |
|---|---|
| MS-TREE | Óptimo o mejor solución del MILP en un árbol finito; referencia de entrenamiento. |
| MS-RH | Política causal obtenida reoptimizando el modelo multietapa durante la simulación. |
| TS-COMMIT | Plan de precios y pedidos precomprometidos, con ensamblaje causal explícito. |
| E-LDR | Regla de precios basada en features exógenas observadas. |
| SD-LDR | Regla de precios híbrida que añade el estado propio anterior a ventas. |
| LIT-ADAPT | Política pertinente de la literatura, con adaptación y alcance declarados. |

MS-TREE no se añade como si fuera una política directamente definida para cualquier trayectoria fuera del árbol. TS-RH puede ser un control adicional; no sustituye silenciosamente a TS-COMMIT.

Un precio fijo y una política determinista simple pueden servir como controles de diagnóstico baratos. No deberían multiplicar el piloto antes de que las cinco políticas operativas principales estén definidas.

## 8. Piloto deliberadamente pequeño

Comenzar con una instancia ATO de tres componentes y dos productos que comparten un componente, cuatro periodos, una grilla corta de precios y árboles pequeños. Usar parámetros explícitos; no afirmar que una topología W constituye una reproducción de los parámetros de Oh et al.

La primera comparación cubrirá pocos niveles de incertidumbre de demanda y suministro. Mantener fija la instancia estructural y verificar los momentos efectivamente inducidos por el recorte de demanda. Para lead times se pueden usar distribuciones distintas con media común, por ejemplo L=2 frente a L en {1,3} equiprobable, si se quiere aislar dispersión.

Los valores de tamaño y réplica son un punto de partida ajustable tras medir costos reales. No constituyen una prueba previa de potencia estadística ni un objetivo de rendimiento.

El diseño detallado se encuentra en [evaluation_framework.md](evaluation_framework.md).

## 9. Escalabilidad después del piloto

Investigar solo cuellos de botella observados. Registrar por separado número de periodos, nodos, componentes, productos, precios y coeficientes de reglas. Comparar:

- eliminación de parámetros redundantes;
- features agregadas o memoria limitada, tratadas como cambios de familia cuando corresponda;
- formulaciones y cotas válidas más fuertes;
- reducción de árboles y horizontes, con su impacto económico;
- algoritmos de descomposición solo si la estructura realmente lo permite.

Separar tiempo de entrenamiento de costo online. Una regla pequeña puede requerir un controlador operativo costoso; no equiparar pocos coeficientes con una política rápida.

## 10. Managerial insights

Las preguntas finales deberán conectar comportamiento y mecanismo. Por ejemplo: cuándo el stock escaso induce cambios de precio, cuándo el pipeline mejora la reacción frente al inventario disponible, qué cambia al compartir componentes y si el valor del estado crece con incertidumbre de entrega.

Variar una dimensión económica principal por comparación, conservar las demás y reportar precios, compras, ventas, demanda no servida y costos. El fill rate aislado no demuestra mejor servicio si la política eleva precios y reduce su propia demanda.

No anticipar que SD-LDR dominará siempre, que MS-RH será mejor fuera de muestra o que una agregación será suficiente. Esas son cuestiones a resolver con el estudio.
