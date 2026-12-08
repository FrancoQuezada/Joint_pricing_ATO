# Prompt inicial para CODEX — ATO-Pricing con CPLEX

Copia desde la siguiente sección en la sesión de CODEX abierta en el repositorio de trabajo.

---

Quiero que comiences la implementación del plan de ATO-Pricing que acompaña este prompt. El objetivo es estudiar decisiones conjuntas de precios, reposición y ensamblaje en un sistema ATO multietapa con demanda y lead times inciertos.

**En este encargo completa únicamente H0–H2: auditoría, datos/árbol/información y MILP multietapa base en CPLEX con validación.** La prioridad es tener una base pequeña y correcta. La comparación completa de políticas, LDR, escalabilidad y managerial insights vendrá después.

## 1. Lee primero la especificación

Lee `AGENTS.md`, `START_HERE.md` y los documentos siguientes:

- `docs/research_plan.md`.
- `docs/decisions.md`.
- `docs/mathematical_model.md`.
- `docs/information_structure.md`.
- `docs/validation_plan.md`.
- `docs/sources_and_audit.md`.

Revisa `docs/decision_rules.md` y `docs/evaluation_framework.md` para conocer las interfaces futuras; no implementes todavía esas políticas.

Tienes el PDF fuente en `references/Manuscrito_VicenteArce.pdf`. El README histórico está en `references/README_legacy_attached.md`. El código de referencia es `https://github.com/varce104/ATO_PRICING`.

Los documentos distinguen acuerdos, convenciones v0 y cuestiones abiertas. Usa las convenciones v0 para este primer hito y registra sus límites. No las presentes como si todas estuvieran establecidas inequívocamente por el manuscrito.

## 2. Inspecciona antes de modificar

Identifica el repositorio de destino, instrucciones locales, estado de Git, cambios existentes y estructura útil. Conserva los cambios del usuario. Trabaja en una rama o checkout aislado cuando corresponda.

Si el destino ya tiene el legado, crea un núcleo nuevo separado; si está vacío, crea una estructura mínima. No borres el código anterior ni publiques cambios remotos. No presupongas que un repositorio remoto está vacío.

Registra el commit del legado que realmente inspecciones. Los SHA del documento de auditoría son blobs de archivo, no un commit común. Si el legado no está accesible, informa la limitación y avanza con el PDF y la especificación; no inventes una reproducción del código.

Primero presenta un plan breve de archivos y pruebas. Después realiza el trabajo necesario sin solicitar confirmación para cada paso rutinario.

## 3. Entorno de CPLEX

Tengo CPLEX instalado en mi PC y no tengo Gurobi. Usa Python con `docplex.mp` y el runtime de CPLEX. Verifica qué está disponible en el entorno real donde se ejecuta esta sesión, sin asumir que una sesión remota comparte mi instalación.

Registra Python, DOcplex y CPLEX efectivamente utilizados. Distingue importación, runtime, licencia y una resolución real. No reemplaces ni desinstales mi instalación. Aísla las dependencias del solver para poder probar datos y árbol sin CPLEX.

No uses `gurobipy` en el núcleo nuevo ni en pruebas. La validación no depende de ejecutar Gurobi.

Si CPLEX no está disponible, completa el trabajo independiente del solver, prepara el modelo y los comandos de ejecución local, y señala qué pruebas no pudiste ejecutar. No declares H2 validado sin las resoluciones correspondientes.

## 4. H0 — Auditoría concreta

Contrasta las ecuaciones del PDF con los documentos y los archivos relevantes del legado. Revisa especialmente:

- alineación entre generación de escenarios y no anticipatividad;
- incertidumbre del primer periodo y significado del branching;
- recepción de pedidos en τ+L;
- diferencia entre demanda bruta, recorte de delta y recorte de demanda total;
- semilla estructural frente a semillas de entrenamiento y test;
- momento de observación del lead time y de los shocks de demanda;
- estado y definición del pipeline inicial.

Clasifica diferencias como representación, error demostrado, convención v0 o cuestión abierta. No cambies silenciosamente la especificación para reproducir una salida heredada.

Entrega esta evidencia en `docs/implementation_audit.md`.

## 5. H1 — Datos, incertidumbre y árbol

Implementa representaciones independientes del solver para la instancia, proceso aleatorio, nodos y probabilidades.

La cronología v0 es:

1. Al inicio de t se conocen historia hasta t−1, inventario y recepciones anunciadas que vencen en t.
2. Se incorporan esas recepciones a la disponibilidad y se deciden pedidos y precios sin observar el shock de t.
3. Se revela el vector completo epsilon_t, delta_t y L_t. L_i,t≥1 y el pedido de t llega en t+L_i,t. L_i,t se observa como señal del proveedor incluso si no se pidió ese componente.
4. Se observa la demanda inducida por el precio, se ensambla/vende y se actualizan inventario y pipeline.

No utilices ventas observadas como si identificaran automáticamente epsilon y delta; observación completa es un supuesto v0.

Usa una raíz previa y nodos posteriores al evento actual. Dos historias observables idénticas no pueden habilitar decisiones distintas por tener etiquetas diferentes. Las variables previas y posteriores se definen en sus nodos correspondientes.

Implementa primero fixtures de distribución finita y un caso estocástico pequeño configurable. Un branching de largo T representa los T eventos, incluido el primero. Las probabilidades deben ser explícitas, validadas y no necesariamente uniformes.

Separa semillas de instancia, entrenamiento, validación, test y planificación futura. La ley del proceso no debe depender de cómo se numera un árbol. No implementes todavía un generador sofisticado de correlación o reducción de escenarios.

## 6. H2 — MILP base

Implementa la formulación de `docs/mathematical_model.md`:

- pedidos y precios en nodos previos;
- ventas desagregadas por precio, ensamblaje e inventarios en nodos posteriores;
- cantidades continuas no negativas y selección de precio binaria;
- demanda tabulada v0 max(0,epsilon(a_j−b_j p)+delta_j);
- llegadas correctas, cruces de órdenes y pipeline inicial;
- compras pagadas al ordenar, holding al cierre incluido T y valor terminal cero;
- demanda no servida perdida, sin backlog, capacidades ni penalizaciones añadidas.

Evita productos no lineales innecesarios usando ventas desagregadas por precio y su cota de demanda. No introduzcas límites artificiales ni grandes M sin justificación.

Mantén la diferencia con el PDF, que escribe demanda sin recorte. Para comprobar equivalencia inicial usa fixtures con expresión bruta no negativa.

No conviertas el modelo a cantidades enteras para facilitar formulaciones futuras. No copies automáticamente las agrupaciones de escenarios del legado.

Exporta decisiones y metadatos de solver en un formato sencillo y legible. Registra estado, incumbente, objetivo, mejor cota, gap y tiempos. Una solución factible por límite de tiempo no es un óptimo certificado.

## 7. Validación obligatoria

Implementa las pruebas sustantivas de `docs/validation_plan.md`. Como mínimo, los casos de información deben producir:

- V01: precio causal antes de demanda, objetivo 8; un valor 9 indicaría anticipación.
- V02: probabilidades 0.8/0.2, objetivo 6.
- V03: ensamblaje causal con demanda futura desconocida, objetivo 5; un valor 7 indicaría anticipación.
- V04: llegada en t+1 y costo al ordenar, objetivo 6.

Añade comprobaciones de cruce de órdenes, pipeline inicial, componente compartido, demanda recortada, holding terminal y dominio de variables.

Construye un comprobador físico/económico independiente de las expresiones del modelo. Recalcula llegadas, balances y objetivo a partir de las decisiones exportadas. No te limites a comprobar el estado de solución del solver.

La verificación/replay mínimo de H2 no implica implementar todavía el simulador completo fuera de muestra ni MS-RH.

## 8. Qué entregar y cuándo detenerte

Completa H0–H2 y entrega:

1. Núcleo nuevo organizado y ejemplo mínimo reproducible.
2. Configuraciones y pruebas con resultados esperados frente a observados.
3. `docs/implementation_audit.md`.
4. `docs/baseline_validation_report.md`, con comandos exactos, versiones, estado de CPLEX y pruebas no ejecutadas si las hay.
5. Resumen de cambios, decisiones, diferencias respecto al legado y riesgos pendientes.
6. Propuesta concreta del siguiente encargo H3, sin implementarlo.

No implementes aún E-LDR, SD-LDR, heurística iterativa, adaptación de literatura, Benders, un experimento OOS completo ni optimizaciones de escalabilidad.

Si encuentras una contradicción material que impide una parte del hito, identifica su fuente y el efecto matemático, completa el trabajo independiente y plantea una pregunta concreta al final. No pares ante decisiones rutinarias ya cubiertas por el contrato v0.
