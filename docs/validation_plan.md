# Validación del núcleo y de las políticas

## 1. Propósito y alcance

Este plan define pruebas con significado matemático y operacional. Las cifras que siguen son resultados calculados analíticamente para fixtures; no son resultados ya obtenidos con CPLEX.

H0–H2 deben demostrar que el MILP representa el sistema y la información especificados. H3 añade pruebas de ejecución de políticas. H4 añade controles estadísticos. No se requiere Gurobi.

Referencias: [modelo](mathematical_model.md), [información](information_structure.md), [LDR](decision_rules.md) y [evaluación](evaluation_framework.md).

## 2. Tres vías de evidencia

1. **Oráculos manuales.** Instancias mínimas con solución calculable sin el constructor del modelo.
2. **Comprobador físico y económico independiente.** Recalcular llegadas, consumos, demanda, inventarios y objetivo a partir de datos y decisiones exportadas. No reutilizar las expresiones simbólicas del constructor como verificador.
3. **Pruebas de información y representación.** Historias compartidas, incertidumbre en t=1, probabilidades desiguales y separación entre señales observables y etiquetas internas.

Una enumeración de selecciones de precio con un LP operativo construido independientemente puede añadirse si queda una discrepancia concreta. No es requisito implementar un segundo framework de optimización completo.

## 3. Fixtures requeridas para H1–H2

En todas las fixtures se explicitan los parámetros no mencionados. Las cantidades son continuas y no negativas. La BOM se escribe A. Los precios fijados se imponen como datos de la prueba; no cambian la definición general del modelo.

### V01 — Precio antes de demanda, ensamblaje después

- T=1, un componente y un producto, A=1, I0=3, sin pipeline inicial.
- Precios {2,4}; a=5, b=1, epsilon=1.
- Delta=0 o 2, con probabilidad 1/2 cada uno.
- L=1, costo de compra 100, holding 0, valor terminal 0.

Demandas por precio:

| Delta | D(2) | D(4) |
|---|---:|---:|
| 0 | 3 | 1 |
| 2 | 5 | 3 |

Con precio 2 se venden 3 unidades en ambos escenarios y se obtiene 6. Con precio 4 se venden 1 o 3 unidades y se obtiene beneficio esperado 8. Comprar no ayuda porque no hay recepción dentro del horizonte.

**Resultado esperado:** precio 4, pedidos 0, ventas (1,3), inventarios finales (2,0), objetivo 8.

Si se permite elegir el precio después de ver delta, el valor sube incorrectamente a 9. Esta diferencia detecta anticipación del precio. Si ambos hijos están obligados a vender lo mismo, se ha eliminado recourse válido.

### V02 — Probabilidades desiguales

Repetir V01 con probabilidad 0.8 para delta=0 y 0.2 para delta=2.

Precio 4 produce 0.8×4+0.2×12=5.6. Precio 2 produce 6.

**Resultado esperado:** precio 2, pedidos 0, ventas 3 en ambos hijos, objetivo 6.

La prueba detecta equiprobabilidad implícita y ponderación incorrecta de nodos.

### V03 — Ensamblaje sin conocer demanda futura

- T=2, un componente/producto, I0=1, A=1, sin pipeline, holding 0.
- Precios fijados p1=4 y p2=10.
- Demanda de t=1 igual a 1.
- Demanda de t=2 igual a 0 o 1, con probabilidad 1/2.
- L=2 para nuevos pedidos y costo de compra positivo. Ninguno puede servir dentro de T.

Una parametrización compatible es a=11, b=1, epsilon1=1/7, delta1=0, epsilon2=1 y delta2 en {−1,0}. Los precios se fijan en la fixture.

Sea q la venta en t=1. El beneficio esperado causal es 4q+5(1−q), con 0≤q≤1. Conviene conservar toda la unidad.

**Resultado esperado:** venta inicial 0, venta final (0,1), objetivo 5. Si el ensamblaje inicial conoce el futuro, el modelo puede alcanzar 7; ese resultado falla la no anticipatividad.

### V04 — Lead time mínimo y costo al ordenar

- T=2, I0=0, A=1, L=1.
- Precio fijado 5, demanda t=1 igual a 0 y demanda t=2 igual a 2.
- Costo de compra 2, holding 0, sin pipeline inicial.

Una parametrización compatible es a=7, b=1, epsilon_t=1, delta1=−2 y delta2=0, con el precio fijado en 5.

**Resultado esperado:** x1=2, x2=0, y1=0, y2=2, stock final 0, beneficio 10−4=6.

Añadir una comprobación física con demanda positiva en t=1 y acciones prefijadas x1=2: esas unidades no pueden venderse en t=1. Cambiar L1 a 2 impide utilizarlas en el horizonte de dos periodos.

### V05 — Cruce de órdenes

Prueba física con acciones prefijadas, un componente y un producto, A=1, T=4, I0=0:

- Pedido de t=1 de 4 unidades, L1=3.
- Pedido de t=2 de 2 unidades, L2=1.
- Sin otros pedidos.

**Recepciones esperadas:** (0,0,2,4). Con ventas (0,0,2,4), todos los inventarios finales son cero.

El pedido posterior llega primero. La recepción recursiva usa igualdad de fecha; la disponibilidad acumulada usa llegada anterior o igual. Ninguna recepción se cuenta dos veces.

### V06 — Pipeline inicial

Un componente y un producto, A=1, T=2, I0=1 y recepción inicial comprometida de 3 unidades en t=2. No hay nuevos pedidos. Ventas prefijadas (1,3).

**Resultado esperado:** inventarios finales (0,0), sin costo de compra nuevo por ese pipeline. Las tres unidades pendientes no se incluyen también en I0.

### V07 — Componente compartido

T=1, tres componentes, dos productos:

\[
A=\begin{pmatrix}1&1\\1&0\\0&1\end{pmatrix},
\qquad I_0=(1,1,1).
\]

Precios fijos (5,8), ambas demandas al menos 1, holding 0. No hay recepciones posibles de nuevos pedidos.

**Resultado esperado:** ventas (0,1), objetivo 8, inventario final (0,1,0). Vender una unidad de cada producto violaría la conservación del componente común.

### V08 — Demanda bruta negativa

Elegir datos y precio fijo con epsilon(a−bp)+delta=−2.

**Resultado esperado en v0:** demanda total recortada 0, ventas 0 y factibilidad de no vender.

El modelo con demanda bruta sin recorte tendría una restricción incompatible con ventas no negativas para ese precio. La prueba debe confirmar la convención elegida; no presentar ambos modelos como equivalentes en este caso.

### V09 — Contabilidad terminal

T=1, I0=2, demanda 0, holding por unidad 1, sin pipeline, costo de compra positivo y L≥1.

**Resultado esperado:** pedidos 0, ventas 0, inventario final 2, objetivo −2. No hay salvamento y no se obliga a eliminar stock. El holding de T sí se cobra.

### V10 — Árbol y primeras observaciones

Construir un árbol finito explícito con T=2 y dos realizaciones posibles ya en t=1.

Comprobar una raíz previa, dos hijos posteriores en el primer periodo, probabilidades condicionales que suman 1 y masa incondicional 1 en cada capa. Un branching de largo T describe los T eventos inciertos; no completar silenciosamente una lista corta.

Crear además dos caminos con la misma historia observada hasta t=1 y diferente futuro en t=2. No deben existir dos decisiones distintas de t=2 antes de observar ese futuro si la información previa es idéntica. Las etiquetas de hoja no son observaciones.

### V11 — Validación de datos y dominio

Rechazar explícitamente probabilidades negativas, masa inconsistente, lead times menores que 1 en v0, dimensiones incompatibles y precios duplicados que vuelvan ambigua la identificación.

Validar que el constructor mantiene x, y e I continuas y w binaria. Verificar que cambiar la semilla de entrenamiento no cambia BOM, costos, grilla ni condiciones iniciales de la instancia.

## 4. Auditoría independiente de una solución

El reporte de cada fixture debe incluir:

- parámetros y probabilidades efectivamente usados;
- selección de precio única por producto/nodo previo;
- pedidos, recepciones, ventas e inventarios;
- residuos máximos de balances y restricciones de demanda;
- igualdad de decisiones cuando la información es la misma;
- objetivo recalculado a partir del ledger;
- estado, objetivo, mejor cota y gap reportados por CPLEX.

Para llegadas, reconstruir fechas usando el pedido original y su L anunciado; no usar una matriz de llegadas que provenga directamente de las expresiones internas del modelo.

Usar tolerancias numéricas explícitas y apropiadas para la escala, con separación entre tolerancia de factibilidad y exactitud de la comparación de objetivos. No esconder una violación sistemática con una tolerancia amplia.

Si existen múltiples óptimos, comprobar factibilidad y valor esperado antes de exigir un vector de acciones idéntico. Cuando una prueba necesite determinismo, especificar una regla de desempate.

## 5. Pruebas posteriores de políticas en H3

### Causalidad de ejecución

Mantener fija una política entrenada, su estado, el prefijo observado y sus números aleatorios internos de planificación. Cambiar solamente el futuro oculto de test.

La decisión actual debe permanecer idéntica, salvo tolerancias documentadas. Esta prueba no exige que el óptimo de entrenamiento permanezca igual al cambiar la distribución futura: ese sería otro problema.

### Replay de reglas

Exportar coeficientes, normalización, grillas y reglas de selección. Ejecutar el objeto exportado sobre los nodos de entrenamiento.

Los precios deben reproducir los usados para calcular el objetivo de la política ejecutable. Registrar por separado diferencias debidas a proyección de una relajación, empates y tolerancias; no presentar esas discrepancias como optimalidad exacta.

### Estado propio y controlador

Dos políticas reciben los mismos shocks, pero actualizan inventario y pipeline con sus propias acciones. La LDR no puede consultar el stock del MILP de referencia.

Con coeficientes de estado fijados en cero y demás condiciones idénticas, SD-LDR debe poder reproducir E-LDR si se reclama anidación. Esto prueba la especificación, no que un solver con límite de tiempo encuentre la misma solución.

### Acciones ante fallos

Toda política debe devolver una acción factible o declarar un fallo según un protocolo previamente fijado. Registrar si se utilizó un incumbente, una política de respaldo u otra reparación. Una reparación cambia el comportamiento evaluado y no se puede ocultar.

## 6. Controles de H4

- Entrenamiento, validación y test separados por semillas y por datos.
- La instancia estructural permanece fija al variar réplicas de entrenamiento.
- Dentro de un bloque, shocks exógenos comunes entre políticas.
- Cada demanda se recalcula a partir del precio de su política.
- Paneles de test y entrenamientos independientes entre bloques si se usa la inferencia propuesta.
- Diferencias pareadas resumidas por bloque, sin tratar todas las observaciones que comparten entrenamiento como independientes.
- Registro de fallos, tiempo online, entrenamiento y reglas terminales comunes.

Las pruebas estadísticas de distribución no deben ser aserciones frágiles sobre una muestra pequeña. Usar fixtures exactas para el contrato y diagnósticos con tolerancias justificadas para momentos muestrales.

## 7. Aceptación de H0–H2

Se considera validado el primer bloque cuando la formulación, el árbol, los casos V01–V11 aplicables y el comprobador independiente son coherentes, CPLEX ha resuelto las fixtures de optimización y el informe distingue pruebas ejecutadas de no ejecutadas.

No ejecutar un estudio grande para compensar el fallo de una prueba pequeña. Resolver la discrepancia o declarar exactamente qué aspecto sigue sin validar.
