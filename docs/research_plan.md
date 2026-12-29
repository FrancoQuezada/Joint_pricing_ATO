# Plan de investigación e implementación

Estado actualizado al 29 de diciembre de 2026: H4 c2 ejecutada (200/200 instancias). La única fuente de resultados H4 es el [reporte oficial c2](../analisis/c2_relanzada/REPORTE_GENERAL.md) y sus [tablas consolidadas](../analisis/c2_relanzada/consolidado/). El plan original del 21 de diciembre se conserva como diseño metodológico; sus hitos no indican necesariamente tareas pendientes.

## 1. Pregunta central

¿Cuánto mejora la coordinación de precios, reposición y ensamblaje cuando demanda y lead times son inciertos, y qué parte de ese valor puede conservarse con reglas de decisión compactas y ejecutables?

La contribución parte de la consolidación y validación del trabajo de Vicente Arce: formulación multietapa, reglas vectoriales de precios y evidencia operacional. Las reglas escalares y los métodos de resolución son extensiones potenciales, no requisitos para que la contribución original tenga interés. La novedad frente a la literatura debe comprobarse mediante revisión; no se da por establecida en este documento.

El primer objetivo empírico es pequeño: determinar si las políticas difieren de manera relevante bajo la misma información, el mismo sistema físico y una evaluación fuera de muestra. Solo después se justificará invertir en escalabilidad.

## 2. Preguntas de investigación

| Pregunta | Comparación o evidencia necesaria |
|---|---|
| ¿La incertidumbre está representada correctamente? | Auditoría del generador, cronología y distribuciones; fixtures con prefijos compartidos. |
| ¿La dependencia del estado aporta valor dentro de las familias elegidas? | SD-LDR-V frente a E-LDR-V y SD-LDR-S frente a E-LDR-S, misma representación y controlador. |
| ¿Compensa reducir la dimensión de la regla mediante una salida escalar? | V frente a S dentro de E y SD, mismas características y catálogo ejecutado; separar efecto de entrenamiento no convexo y decodificación. |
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
| **H4.1 — Validación del Rolling Horizon** | Comparar MS-RH, TS-RH y REL-EVAL-RH con ventana, árbol y reloj de fase comunes. | Auditoría c2, validación causal y matemática, piloto separado y propuesta de producción. [Informe H4.1](h4_1_rolling_horizon.md) |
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

## 6. Secuencia H3.3 acordada

| Subhito | Trabajo y salida |
|---|---|
| H3.3.1 | E-LDR-V: características compartidas, LP relajado, exportación, argmax, verificación y reoptimización causal con precios exógenos proyectados. |
| H3.3.2 | SD-LDR-V: auditar heurística de Vicente, validar LP alternados con inventario propio, comparar objetivo relajado y factibilidad; no certificar ejecución si falta el controlador. |
| H3.3.3 | E-LDR-S: QP global de referencia donde demanda bruta no negativa, LP alternados con recorte exacto y cotas convexas. |
| H3.3.4 | SD-LDR-S: LP alternados y alternativas con coeficientes fijos; mantener coeficientes continuos. |
| H3.3.5 | Integrar cuatro políticas con controlador causal y selector futuro consistente; comparación preliminar sobre árboles pequeños y trayectorias comunes. |
| H3.4.0 | Recuperar identidades globales del simplex, cotejar el algoritmo 2 y verificar la capacidad representacional de W2/W4. [Validación](h3_4_0_correction_validation_report.md) |
| H3.4.1 | Cruzar B16/B81/B128 con K2/K5/K10 sobre W4. Medir capacidad, pérdida afín y calidad–tiempo con cotas por dominio. Evaluar las nueve políticas con tres trayectorias compartidas y planificación online B16. [Diseño y resultados](h3_4_1_experimental_design_report.md) |
| H3.5 | Integrar entrenamiento, validación independiente, selección, congelación y test. Verificar el flujo con B16-K2 y B81-K5, dos ajustes por celda y 10/20 trayectorias por ajuste. [Pipeline y evidencia](h3_5_experimental_pipeline_report.md) |
| H3.6 | Reproducir REL-EVAL del manuscrito en el árbol v0 y validar su adaptación causal opcional REL-EVAL-RH en W2/W4. [Validación](h3_6_rel_eval_validation_report.md) |

La especificación matemática está en [reglas de decisión](decision_rules.md). La familia escalar mantiene su dimensión al ampliar el catálogo, con objetivo bilineal. La reformulación de ventas perdidas sirve para construir cotas convexas del mismo continuo. La reducción de memoria, la agregación de características y la regularización quedan postergadas. Los métodos globales especializados se reservan para después de establecer el interés económico y el cuello de botella. El piloto de integración H3.5 precede al estudio estadístico H4.

## 7. Primera matriz de políticas

| Identificador | Papel |
|---|---|
| MS-TREE | Óptimo o mejor solución del MILP en un árbol finito; referencia de entrenamiento. |
| MS-RH | Política causal obtenida reoptimizando el modelo multietapa durante la simulación. |
| TS-COMMIT | Plan de precios y pedidos precomprometidos, con ensamblaje causal explícito. |
| TS-CLAIRVOYANT | Diagnóstico de entrenamiento con ensamblaje anticipativo; no es una política OOS. |
| E-LDR-V | Pesos por precio, historia exógena. |
| SD-LDR-V-AO | Pesos por precio, historia exógena más inventario disponible propio. |
| E-LDR-S | Precio escalar, historia exógena. |
| SD-LDR-S | Precio escalar, historia exógena más inventario disponible propio. |
| IH-V-MANUSCRIPT-v0 | Adaptación diagnóstica que conserva pricing con ventas fijas y reoptimiza las operaciones. |
| MAX-PRICE y MIN-PRICE | Precios extremos fijos con un LP causal para compras y ensamblaje. |
| LIT-ADAPT | Política pertinente de la literatura, con adaptación y alcance declarados. |

MS-TREE no se añade como si fuera una política directamente definida para cualquier trayectoria fuera del árbol. TS-RH puede ser un control adicional; no sustituye silenciosamente a TS-COMMIT.

Un precio fijo y una política determinista simple pueden servir como controles de diagnóstico baratos. No deberían multiplicar el piloto antes de que las políticas operativas principales estén definidas.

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
