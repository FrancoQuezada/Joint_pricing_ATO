# ATO-Pricing — instrucciones para agentes de desarrollo

## Fuente oficial de resultados H4

H4 c2 está completa. Para cualquier análisis, informe o manuscrito basado en H4, usar exclusivamente [analisis/c2_relanzada/](analisis/c2_relanzada/MANIFIESTO.md), sus tablas consolidadas y su [reporte general](analisis/c2_relanzada/REPORTE_GENERAL.md). c1 y piloto son archivos históricos de diagnóstico/reproducibilidad; no combinar sus registros con c2 ni interpretar sus fallos como el estado vigente. Una instancia completada no implica que todos los métodos tengan una solución válida: consultar `unavailable.csv`. No relanzar c2 por el fallo de c1.

## Misión

Desarrollar un núcleo nuevo, pequeño y verificable para joint pricing y operaciones ATO multietapa con demanda y lead times inciertos. Usar el legado como referencia, conservar su historia y migrar el trabajo operativo a CPLEX.

Prioridades en orden: corrección matemática; causalidad; reproducibilidad; comparación simple de políticas; escalabilidad; managerial insights.

## Contexto y alcance

- El investigador responsable es Franco Quezada.
- El usuario dispone de CPLEX y no dispone de Gurobi.
- Las instrucciones del usuario y las instrucciones de mayor prioridad prevalecen sobre este archivo.
- Consultar [START_HERE.md](START_HERE.md) y [docs/research_plan.md](docs/research_plan.md).
- H0–H3 y H4 c2 tienen evidencia histórica. H4.1 define el protocolo de horizonte fijo para MS-RH, TS-RH y REL-EVAL-RH. Usar sus resultados por separado. La evaluación OOS c2 sirve como diagnóstico del protocolo decreciente. Conservar su evidencia IS.
- Consultar [el informe H4.1](docs/h4_1_rolling_horizon.md) y [los comandos del piloto](rh_h41/README.md). Cualquier campaña de producción posterior requiere un encargo explícito. Preservar el protocolo y los entrenamientos LDR existentes.
- No crear, publicar o modificar un repositorio remoto ni enviar cambios a terceros sin autorización aplicable. Trabajar localmente y preservar cambios del usuario.
- No pedir autorización para cada decisión rutinaria. Avanzar con las convenciones v0 documentadas y registrar las decisiones técnicas.

## Documentos que gobiernan la implementación

La cronología y los datos observables se definen en [docs/information_structure.md](docs/information_structure.md). Las ecuaciones están en [docs/mathematical_model.md](docs/mathematical_model.md). Las pruebas están en [docs/validation_plan.md](docs/validation_plan.md).

Consultar [docs/decisions.md](docs/decisions.md) antes de resolver una ambigüedad. Distinguir siempre acuerdos del usuario, convenciones operativas v0 y cuestiones de investigación abiertas. Si dos documentos se contradicen de forma material, documentar la contradicción y completar el trabajo que no dependa de ella; no cambiar silenciosamente el modelo.

## Entorno y CPLEX

1. Inspeccionar primero el workspace, el estado de Git, las instrucciones locales y las dependencias.
2. Usar Python y `docplex.mp` como interfaz preferida para el MILP, con el runtime local de CPLEX. Registrar versiones efectivamente utilizadas y compatibilidad del intérprete.
3. No importar `gurobipy` en el núcleo nuevo, las pruebas o los ejemplos. No convertir Gurobi en dependencia opcional necesaria para una importación.
4. Aislar el acceso a CPLEX para que los datos, el árbol y el simulador puedan importarse y probarse sin solver.
5. No desinstalar ni reemplazar la instalación de CPLEX del usuario. Si se necesita un entorno Python, usar uno aislado y explicar su propósito.
6. Diferenciar paquete de modelado instalado, runtime accesible, licencia disponible y resolución real. No declarar CPLEX operativo solo porque una importación funciona.
7. Registrar estado, existencia de incumbente, objetivo, mejor cota, gap, tiempos, límites y tolerancias. Una finalización por tiempo no equivale a optimalidad.
8. La formulación SD-LDR con coeficientes y estados continuos endógenos puede ser bilineal. No prometer que CPLEX resuelve restricciones no convexas generales por activar un parámetro.

Si el solver no está disponible en el entorno de CODEX, completar auditoría, generador y verificadores. Marcar las pruebas correspondientes como no ejecutadas e indicar una instrucción concreta para ejecutarlas con CPLEX. No simular un resultado ni declarar terminado H2.

## Reglas matemáticas

- Precios y pedidos de t usan información hasta t−1. Ensamblaje de t puede usar la demanda observada en t.
- En v0, L de un pedido se anuncia después de ordenarlo y L≥1. Una orden de τ llega en τ+L.
- El inventario usado para decidir precios es anterior a las ventas del periodo. No utilizar el inventario final I_t para determinar el precio que genera esas ventas.
- Cantidades de pedidos, ensamblaje e inventarios continuas no negativas. La selección de precio es binaria en MS/TS discretos; en entrenamiento LDR se eliminan los selectores binarios: pesos continuos (V) o precio continuo (S). La ejecución principal mantiene el catálogo mediante decodificación determinista. No introducir binarias para imponer argmax o cuantización durante entrenamiento.
- Ninguna identidad de escenario de test, semilla de test, índice de hoja futura o shock no observado puede utilizarse como información de la política. La planificación puede usar aleatoriedad interna independiente y registrada.
- Un nodo representa una historia observable, no una etiqueta que permita distinguir dos historias idénticas.
- Usar probabilidades explícitas; no suponer equiprobabilidad en las ecuaciones.
- Cobrar compras al emitir el pedido, holding al cierre de cada periodo y valor terminal cero en v0. No duplicar pipeline inicial.
- Mantener una única definición explícita de demanda en optimización y simulación. El recorte total en cero es una convención v0 que difiere del PDF cuando la demanda bruta es negativa.
- No agregar capacidades, backlog, penalizaciones, integridad de cantidades o valores terminales sin una decisión documentada.

## Arquitectura mínima

Separar responsabilidades sin construir una plataforma genérica:

| Responsabilidad | Contenido |
|---|---|
| Datos | Instancia física y económica, parámetros de demanda, condiciones iniciales. |
| Incertidumbre | Distribución y muestreo condicional, independientes de políticas y del solver. |
| Árbol | Nodos, padres, etapas, probabilidades e historia observada. |
| Modelo | MILP de referencia y extracción de una solución estructurada. |
| Verificación | Balances, demanda, decisiones de precio, causalidad y objetivo recalculado. |
| Políticas y simulación | Se añaden en H3; ejecución pre/post evento y estados propios de cada política. |
| Experimentos | Configuración, semillas, resultados y tablas reproducibles. |

Se puede usar `src/ato_pricing/`, `tests/`, `configs/` y `docs/` si el repositorio no tiene otra organización apropiada. No crear módulos vacíos para todos los hitos futuros.

Los modelos no deben consultar directamente archivos globales de resultados, cambiar directorios, ejecutar experimentos al importarse ni modificar el generador aleatorio global.

## Relación con el legado

Registrar el commit realmente inspeccionado y la procedencia de instancias. Los hashes de archivo de la auditoría no son hashes de commit.

No hacer una sustitución mecánica de llamadas Gurobi por llamadas CPLEX. Reutilizar únicamente lógica de datos o formulaciones que hayan sido entendidas y verificadas. No ejecutar masivamente scripts heredados con efectos de importación.

Cuando la nueva implementación difiera del legado, clasificar la diferencia:

- cambio de API o representación sin cambio matemático;
- corrección de un error demostrado;
- cambio explícito de supuesto v0;
- cuestión todavía no resuelta.

La coincidencia con un resultado heredado no es criterio suficiente de corrección. La validación no requiere tener Gurobi disponible.

## Pruebas y reporte

Las pruebas principales son casos analíticos, conservación física, información y factibilidad. No medir calidad por el número de pruebas ni repetir literalmente el constructor como verificador.

Al finalizar H0–H2 entregar:

- resumen de cambios y decisiones;
- comandos reproducibles, versiones y configuración usada;
- resultados esperados y observados de cada fixture;
- estado real de CPLEX y cualquier prueba no ejecutada;
- comparación matemática con el manuscrito y con los puntos auditados del legado;
- riesgos concretos pendientes y propuesta de siguiente hito.

Crear o actualizar `docs/implementation_audit.md` y `docs/baseline_validation_report.md` cuando exista esa evidencia. Estos archivos no vienen prellenados con resultados en este paquete.

## Reglas para los hitos posteriores

Las LDR se especifican en [docs/decision_rules.md](docs/decision_rules.md). Las dos familias vectoriales consolidan el trabajo de Vicente; las escalares son extensiones. Conservar los informes H0–H3.2 como evidencia histórica. Distinguir reproducción del manuscrito, reproducción del código y modificaciones. Una reproducción diagnóstica del IH legado puede requerir binarias; no confundirla con la nueva variante LP sin binarias ni trasladarlas silenciosamente. La evaluación se rige por [docs/evaluation_framework.md](docs/evaluation_framework.md).

No presentar la solución óptima de una relajación, una grilla o un árbol como la política óptima general. No comparar beneficios con distinta información. Coeficientes, normalización e hiperparámetros permanecen congelados durante testing.

Los resultados relajados y los ejecutados se registran por separado. Fijar pesos o coeficientes sin verificar los balances endógenos no acredita una política SD. Las variantes escalares no convexas no se descartan por esa razón: estudiar métodos de resolución y garantías. Una regla de precios necesita decisiones causales de compras y ensamblaje para constituir una política completa. Cada política actualiza su propio inventario y pipeline. Las políticas comparten shocks externos de test, no estados ni demandas inducidas por otros precios.
