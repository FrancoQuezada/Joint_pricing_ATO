# H4 — Diseño y validación de infraestructura de la campaña computacional

**Estado actualizado (29-12-2026): H4 c2 completa.** La ejecución oficial corregida (C.6) terminó el 24 de diciembre, con 200/200 instancias en las tres fases, 2.400 registros IS y 240 archivos OOS. Sus resultados y limitaciones están exclusivamente en el [reporte oficial c2](../analisis/c2_relanzada/REPORTE_GENERAL.md) y [manifiesto](../analisis/c2_relanzada/MANIFIESTO.md). c1 y el piloto son históricos. Este documento describe el diseño y las pruebas anteriores a la ejecución oficial, no el estado actual de resultados.

La infraestructura parte de H3.6 (`c1bba712536a2777c3912d4b641b16f6523b0bf3`). La campaña de producción comprende 20 configuraciones, diez ajustes por configuración, 30 trayectorias de validación y 100 de test por ajuste. Se generaron las 200 entradas localmente. Las resoluciones de esta entrega corresponden a pruebas analíticas, de regresión y a un smoke test W4. Los pasos de ejecución están en el [README de campaña](../campaign/README.md).

## Sistemas y procedencia

| Sistema | Componentes × productos | T | Parámetros físicos y económicos |
|---|---:|---:|---|
| S1 | 3 × 2 | 4 | W4, incluido el pipeline inicial existente |
| S2 | 5 × 4 | 4 | `Oh_et_al_2` del código original |
| S3 | 5 × 4 | 6 | Mismos datos que S2 |
| S4 | 5 × 4 | 8 | Mismos datos que S2 |
| S5 | 10 × 8 | 8 | Dos bloques diagonales de S4 |

Para S2–S4 se recuperan del commit `caf8ea9c991e2a98dcf46cfaf782e9dc8965e733` la BOM `[[1,1,0,0],[2,1,1,0],[1,1,1,0],[0,0,1,0],[0,0,0,1]]`, costos de compra `[15,15,10,20,15]`, holding igual al 15 % del costo de compra, demanda nominal (50-0.8p) y extremos `[5,50]`. El cálculo heredado del inventario inicial multiplica la BOM por la demanda nominal a precio máximo y da `[20,40,30,10,10]`. Para S2–S5 se usa pipeline inicial vacío. En S5 se duplican costos, productos e inventario por bloque. El shock multiplicativo sigue siendo común a todos los productos. Los shocks aditivos y de lead time conservan el muestreo por producto y componente, respectivamente. [Parámetros originales](https://github.com/varce104/ATO_PRICING/blob/caf8ea9c991e2a98dcf46cfaf782e9dc8965e733/data/params.py#L14-L20) · [Inventario original](https://github.com/varce104/ATO_PRICING/blob/caf8ea9c991e2a98dcf46cfaf782e9dc8965e733/data/extract.py#L35-L36)

La tabla 2 del manuscrito, p. 19, describe una base 5×4 con horizonte 8, 128 escenarios, BOM generada, costos de compra `[25,5,20,15,5]`, holding `[5,1,4,3,1]`, demanda (100-1.6p), precios extremos `[15,60]`, epsilon uniforme en `[0.7,1.3]` y lead time uniforme entre 1 y 2. La parametrización de producción usa el caso fijo nombrado del código original con los ambientes definidos para H4. [Manuscrito](../references/Manuscrito_VicenteArce.pdf#page=19)

## Diseño, incertidumbre y replicación

A1 varía las hojas del árbol en S4-K10-U00. A2 mantiene los extremos y usa catálogos equidistantes de 2, 5, 10 y 20 precios. A3 compara los cinco sistemas en B256-K10-U00. B1 cruza los cuatro ambientes con S1, S4 y S5. La configuración de referencia es S4-B256-K10-U00. Las etiquetas de panel conviven en la misma entrada cuando una celda se comparte. [Configuración](../configs/h4_campaign.json) · [Generador](../campaign/generate_instances.py)

| Ambiente | Epsilon | Desviación de delta en W4 | Ley de lead time |
|---|---|---:|---|
| U00 | Uniforme [0.9, 1.1] | 0.5 | P(1)=0.75, P(2)=0.25 |
| U10 | Uniforme [0.8, 1.2] | 1 | P(1)=0.75, P(2)=0.25 |
| U01 | Uniforme [0.9, 1.1] | 0.5 | P(1)=0.875, P(3)=0.125 |
| U11 | Uniforme [0.8, 1.2] | 1 | P(1)=0.875, P(3)=0.125 |

En S2–S5 la desviación se escala por (q(p_{medio})/3=28/3), incluyendo el mismo factor para cada copia del bloque S5. El denominador 3 es la demanda nominal de cada producto W4 al punto medio de su catálogo. Las dos leyes de lead time dan media 1.25 y varianzas 0.1875 y 0.4375. El efecto del truncamiento a cero se calcula por precio y producto. Condicionado a epsilon, si (X\sim N(\mu,\sigma^2)) y (z=\mu/\sigma), se integran (E[X_+]=\mu\Phi(z)+\sigma\phi(z)), (E[X_+^2]=(\mu^2+\sigma^2)\Phi(z)+\mu\sigma\phi(z)) y (P(X_+=0)=\Phi(-z)). La integración de epsilon usa cuadratura de Gauss–Legendre de 32 puntos.

La `config.json` firmada incluye momentos, mínimos de demanda bruta al extremo superior, ramificación, probabilidades terminales mínima y máxima, suma de masas, nodos por etapa y hash del árbol completo. El árbol se reconstruye con el generador multietapa existente y se coteja con el hash antes de resolver. El árbol agrupa historias observables iguales. Cada rama combina epsilon, deltas y lead times y conserva la cronología v0. En las 200 entradas se obtuvo el número solicitado de hojas efectivas. La condición de demanda bruta no negativa en todo el intervalo se cumple en 20 árboles W4 y falla en los restantes 180. En estos últimos se registra la inaplicabilidad de QP y las envolventes continuas que necesitan esa condición. AO y las proyecciones discretas mantienen la demanda recortada existente. [Intervalo escalar](../src/ato_pricing/scalar_ldr.py) · [Cronología](information_structure.md)

Cada réplica tiene una semilla de entrenamiento independiente de las demás réplicas. Las semillas de validación, test, inicialización y planificación se indexan por función y réplica. El alcance de los paneles es la ley de shocks y horizonte, compartido entre catálogos y ramificaciones comparables. Los paneles de leyes o dimensiones diferentes usan su propio alcance. Las políticas de cada evaluación comparten las trayectorias y semillas de planificación. Cada política conserva su propio inventario, pipeline y demanda inducida. [Semillas y archivo H3.5](../examples/h35_common.py)

## Entrenamiento y certificados

Los nueve métodos de IS son MS-TREE, TS-COMMIT, REL-EVAL, E-LDR-V, SD-LDR-V-AO, E-LDR-S, SD-LDR-S, IH-V-MANUSCRIPT-v0 y MAX-PRICE. Se guardan las referencias V-FREE, S-FREE-QP y S-FREE-UB. V-FREE resuelve el LP explícito de MS-TREE con selectores continuos y proporciona la primera resolución de REL-EVAL. La segunda fija los precios redondeados y resuelve las operaciones en un LP. El costo completo de V-FREE se carga a REL-EVAL. Su pérdida por redondeo se reporta cuando ambos óptimos están certificados. V-FREE termina su admisión de llamadas con 90 s de reserva para la etapa de redondeo y operaciones de REL-EVAL.

El límite de 900 s se aplica al reloj de cada método e instancia. La construcción, inicializaciones, verificaciones, redondeo y escritura de checkpoints durante el método consumen ese mismo tiempo. Antes de llamar a CPLEX, el límite de la llamada queda acotado por el saldo. Para métodos que necesitan proyección se reservan 90 s hasta terminar su ajuste y se conservan 5 s para verificación final. Los tiempos incluyen cualquier exceso por construcción, verificación, E heredado o devolución del solver. La última escritura de resultado y el estado del lanzador quedan fuera del reloj de ajuste. MS-TREE tiene una sola asignación de 900 s y el LP libre aparece como referencia independiente.

La referencia E se resta del presupuesto de SD aunque ya exista. IH carga también su referencia E. Los ajustes escalares con catálogos de extremos iguales pueden importar un ajuste solo si coinciden el problema continuo, árbol, configuración, código y dependencias del ajuste. El tiempo importado consume el saldo del método. La reoptimización discreta se ejecuta en cada catálogo. Los archivos separan costo incremental, compartido y completo, y las llamadas a CPLEX conservan sus propios tiempos y dimensiones. En E-LDR-S se ejecuta primero AO para preservar una alternativa cuando se recorta la demanda. Cada llamada de QP o envolvente E recibe además un tope de un cuarto del presupuesto del método. [Presupuesto](../campaign/budget.py) · [Ejecución IS](../campaign/run_instance.py)

Los checkpoints de MS guardan los incumbentes mejorados que pasan replay. Los ajustes por bloques guardan candidatos verificados y las proyecciones completadas quedan en el mismo registro de método. Al interrumpir una resolución se conservan esos resultados y se vuelve a iniciar el subproblema pendiente con el saldo. Los archivos completados son atómicos y se validan mediante firmas de entrada y hashes de contenido. Los valores ausentes se exportan como `null` en JSON y como celdas vacías en CSV.

Para calcular BKS solo interviene el beneficio discreto físicamente verificado sobre el mismo árbol. El mejor calendario de entrenamiento se conserva aunque validación elija otro candidato. Se comprueba la consistencia de las proyecciones SD al volver a evaluar el selector en el stock anterior a las ventas del plan reoptimizado. El calendario que pasa la verificación física participa en BKS aunque el selector cambie en alguna etapa. El campo de consistencia identifica ese caso.

El gap frente a BKS divide la diferencia por `abs(BKS)`. El gap certificado usa `abs(UB)`, donde UB es el mínimo entre la mejor cota válida del MS-TREE y el óptimo certificado del LP libre. Las diferencias respecto al óptimo MS certificado se informan aparte. Con denominador cero se conserva solo la distancia absoluta. Las cotas del entrenamiento escalar y vectorial tienen el alcance continuo o relajado que indica el resultado. Los nodos B&B se reportan para los MILP y los QP globales que usan ese backend. Los LP quedan sin nodos B&B. El campo de cota de raíz procesada queda vacío porque la API usada no proporciona una observación inequívoca de fin de procesamiento de raíz. Se registra por separado el óptimo del LP explícito. [Consolidación](../campaign/consolidate_results.py)

## Validación, test y análisis

El pipeline H3.5 evalúa los candidatos LDR sobre el panel de validación y selecciona por beneficio medio con su desempate establecido. TS-COMMIT usa su plan verificado, IH congela la última regla verificada y MAX-PRICE usa una regla constante. MS-RH y REL-EVAL-RH ejecutan sus resoluciones online. El panel de test se genera tras verificar el manifiesto con las reglas congeladas. Se conservan las trayectorias y el replay independiente, además de los archivos consolidados. [Pipeline de evaluación](../examples/h35_evaluation.py)

B2 reutiliza las reglas de A1 con límite online de 16 hojas. B3 añade 64 y 128 en S4-B256-K10-U00 y U11. Las ramas se obtienen repartiendo uniformemente el exponente del límite potencia de dos sobre T, con los factores mayores al comienzo. Con T=8 las ramas para 16, 64 y 128 son, respectivamente, `[2,2,2,2,1,1,1,1]`, `[2,2,2,2,2,2,1,1]` y `[2,2,2,2,2,2,2,1]`. Para el periodo t se toma el sufijo que comienza en t. En posdecisión, la primera rama se sustituye por el shock ya observado. Se conserva el mismo manifiesto y panel realizado entre caps. El presupuesto online heredado es 2 s por llamada y 6 s por decisión para los controladores LDR y REL-EVAL-RH, con hasta cuatro iteraciones de continuación LDR. [Planificación causal](../src/ato_pricing/ms_rh.py) · [Ajustes](../configs/h4_campaign.json)

Los tiempos online distinguen la evaluación del selector, la reoptimización operacional y la optimización conjunta de MS-RH y del LP inicial de REL-EVAL-RH. El tiempo total incluye la preparación y controles de cada decisión. Las diferencias se calculan sobre trayectorias emparejadas y después se agregan por réplica. Los intervalos t al 95 % se calculan sobre medias de réplicas independientes. Se exportan BKS, cotas, dimensiones, perfiles, beneficios, diferencias, costos, fill rate, tiempos, ciclos, inconsistencias y fallbacks. La amortización muestra tiempo de ajuste dividido por número de trayectorias más el tiempo online medio. [Figuras](../campaign/generate_figures.py)

## Evidencia local

| Comprobación | Resultado |
|---|---|
| Regresión de H3.6 e infraestructura H4 | 89 pruebas existentes y 7 nuevas aprobadas |
| Óptimos analíticos H2 | 13 certificados por CPLEX y verificados por replay |
| Preparación de producción | 20 configuraciones y 200 árboles firmados, con 200 instancias aún pendientes en el momento de la validación de infraestructura (22-12-2026) |
| Smoke test | Dos réplicas W4 en procesos simultáneos, nueve métodos IS y tres referencias por réplica |
| Evaluación del smoke test | Dos trayectorias de validación y tres de test por réplica, nueve políticas verificadas a cada uno de los dos límites online de prueba |
| Análisis del smoke test | 24 filas IS, 36 filas OOS, 108 trayectorias, 162 diferencias pareadas por réplica, 99 intervalos y 17 figuras en PNG y PDF |
| Recuperación | Reintento de la réplica con validación fallida y reutilización de resultados IS y OOS existentes con firmas válidas |

Se usaron Python 3.10.12, CPLEX API y runtime 22.1.1.0, DOcplex 2.31.254, NumPy 1.24.4, SciPy 1.10.1 y Matplotlib 3.10.8. Una prueba separada con 1001 variables continuas devolvió óptimo 1001. La evidencia JSON resume los objetivos H2, las entradas generadas y los certificados del smoke test. En la validación de infraestructura del 22-12-2026, la ejecución con árboles de producción y la medición de carga con 12 instancias simultáneas estaban pendientes. La ejecución oficial c2 posterior está completa; consultar su reporte. [Evidencia JSON](../results/h4_infrastructure_validation.json)
