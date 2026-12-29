# Registro de decisiones y supuestos

Fecha de corte: 21 de diciembre de 2026. Este registro distingue autorización del usuario de elecciones metodológicas provisionales.

## A. Decisiones acordadas con el usuario

| ID | Decisión | Consecuencia |
|---|---|---|
| A01 | El proyecto estudia joint pricing y ATO multietapa con demanda y lead times inciertos. | Mantener coordinación económica y cronología en todos los modelos. |
| A02 | El usuario tiene CPLEX y no tiene Gurobi. | El núcleo nuevo se ejecutará con CPLEX. |
| A03 | Primero comparación simple de políticas; después escalabilidad. | No iniciar descomposición ni experimentos grandes en H0–H2. |
| A04 | Revisar escenarios y literatura LDR antes de asumir que el enfoque previo es correcto. | Auditar los supuestos y la representación antes de migrar las aproximaciones. |
| A05 | Comparar MS, E-LDR, SD-LDR, una política pertinente de literatura y política TS, preferentemente fuera de muestra. | Definir políticas completas y una evaluación causal común. |
| A06 | Preparar documentos y prompt antes de implementar. | Separar commits metodológicos y desarrollo local con CODEX. |
| A07 | Consolidar, validar y eventualmente extender el trabajo de Vicente como parte de la contribución científica del proyecto. | No tratar sus reglas como aportes externos ni exigir una extensión para justificar novedad. |
| A08 | Comparar cuatro familias en un diseño 2×2: E/SD y V/S. | V: pesos relajados por precio; S: precio continuo afín. SD añade inventario propio a la historia exógena. |
| A09 | Eliminar las variables binarias de pricing durante entrenamiento LDR. | No usar scores con argmax impuesto mediante binarias ni cuantización binaria de la regla escalar. |
| A10 | Investigar métodos de resolución eficaces aunque el modelo sea bilineal/no convexo. | LP alternados, QP de referencia, cotas convexas y eventualmente descomposición global. No suponer optimalidad de la alternancia. |

La recomendación de trabajo es un núcleo limpio e incremental, preservando el legado. No se interpreta esta recomendación como autorización para borrar, reemplazar o publicar repositorios.

## B. Convenciones operativas propuestas para v0

Estas convenciones hacen concreto H0–H2. Se implementan como supuestos identificables y se revisan si nueva evidencia del proyecto exige otra interpretación. No se deben atribuir al usuario como decisiones expresas ni al manuscrito como hechos que este no especifica.

| ID | Convención v0 | Motivo y límite |
|---|---|---|
| V01 | Decisión–Hazard–Decisión: x y precio usan F_(t−1); ensamblaje usa F_t. | Respaldada por figura 2 y ecuaciones (5)–(7) del manuscrito. |
| V02 | L_i,t≥1 se conoce después de emitir x_i,t. | El momento exacto del anuncio no está inequívocamente fijado en el PDF. |
| V03 | Se observa el vector completo epsilon, delta y L después del evento. | Permite una filtración inicial explícita; observar ventas no equivale a observar esos shocks. |
| V04 | L_i,t se observa incluso si x_i,t=0, como señal del proveedor para ese componente y fecha. | Evita introducir observación dependiente de la acción sin modelarla. Es una hipótesis informativa. |
| V05 | Las recepciones conocidas del periodo se incorporan antes del precio; el estado usa disponibilidad antes de ventas y pipeline por vencimiento. | Diferencia inventario final anterior, disponibilidad actual e inventario final actual. |
| V06 | D_j,t(p)=max(0,epsilon_t(a_j−b_j p)+delta_j,t). | Coincide con la tabla de demanda del código revisado; difiere del PDF cuando la expresión bruta es negativa. |
| V07 | No se rectifica delta salvo que la distribución configurada lo indique expresamente. | El recorte de la demanda total no autoriza cambiar la ley de delta. |
| V08 | Cantidades continuas; precio seleccionado de una grilla finita. | Respeta el dominio de variables del manuscrito. |
| V09 | Lost sales, sin backlog ni penalización adicional; sin capacidad ni costo de ensamblaje. | Sigue la estructura de restricciones y objetivo del modelo base revisado. |
| V10 | I0 y pipeline inicial conocidos; compras iniciales en pipeline ya pagadas. | Evita duplicar stock y costos; ambas condiciones son iguales para todas las políticas. |
| V11 | Horizonte finito, sin descuento, valor terminal de stock y pipeline cero; holding incluido en T. | Conserva el objetivo base. No se obliga a vaciar el inventario al final. |
| V12 | a_j,b_j y grillas por producto admitidos, recuperando el caso común del PDF. | Generalización de datos, documentada; las primeras pruebas pueden usar parámetros homogéneos. |
| V13 | Observar el estado no habilita a observar shocks actuales antes del precio. | Todas las políticas comparten la misma información exógena. |
| V14 | Primer piloto con todo el horizonte económico restante en cada reoptimización. | Posponer el sesgo por truncar el horizonte de planificación y las funciones de valor terminal. |

Para comprobar equivalencia matemática con las ecuaciones de demanda del PDF, usar fixtures cuya demanda bruta sea no negativa en todos los precios y nodos. Un resultado bajo demanda recortada no certifica equivalencia para otras instancias.

## C. Cuestiones abiertas y momento de resolución

| ID | Cuestión | Cuándo y con qué evidencia |
|---|---|---|
| O01 | Distribuciones finales, correlación temporal y entre productos/suministro. | H1 fija un caso simple explícito; H4/H6 amplían según preguntas de investigación. |
| O02 | Representación V/S acordada; falta validar entrenamiento y ejecución coherentes. | H3.3, comparar las dos representaciones con mismo catálogo en ejecución. |
| O03 | Calidad y garantías de SD-LDR continua. | LP alternados inicialmente; descomposición global posterior si se justifica. No discretizar coeficientes por defecto. |
| O04 | Memoria completa, retardos limitados, agregación y estado de pipeline. | H3/H4 mediante pruebas de representación y comparación controlada. |
| O05 | Algoritmo y adaptación de literatura que se comparará. | H3, texto completo y tabla de diferencias; Oh et al. es candidato prioritario. |
| O06 | TS-COMMIT y TS-CLAIRVOYANT implementados (H3.2); TS-RH opcional. | TS-COMMIT causal para evaluación; clairvoyant solo diagnóstico de entrenamiento. |
| O07 | Tamaño estadístico final del estudio. | Después del piloto, usando dispersión de diferencias y costos de cómputo observados. |
| O08 | Métodos de escalabilidad. | H5, una vez comprobado el interés y el cuello de botella de las políticas. |
| O09 | Observación parcial de demanda o de fechas de llegada. | Extensión posterior; exige una filtración y estados distintos. |

## C.1. Convenciones de implementación H3.3 (propuestas operativas)

- Características iniciales: historia completa admisible de epsilon, delta y L; SD añade B_t, inventario disponible por componente antes de ventas y del pedido actual. Pipeline explícito en física, no en la primera regla. Normalización fija, idéntica entre variantes.
- Coeficientes por producto y periodo; V además por precio. No columnas de información futura. Argmax V y precio más cercano S al ejecutar catálogo; empate al menor precio como convención reproducible. Registrar desviaciones del simplex y saturación fuera de muestra, sin reajustar coeficientes.
- Comparación principal con catálogo común; precios continuos ejecutados constituyen experimento separado. V08 permanece para el modelo base. Entrenamiento S continuo no equivale al modelo discreto.
- H3.3.1–2: V; H3.3.3–4: S; H3.3.5: integración y piloto. H5: métodos globales especializados si hay evidencia. Ver [plan](research_plan.md).
- No forzar mejoras estrictas. La inclusión de familias de entrenamiento no implica dominancia OOS; los objetivos relajados no son beneficios ejecutados. La heurística original se audita y reproduce por separado si es viable, incluso si su código utiliza un maestro binario; la variante principal sin binarias no se identifica falsamente con esa reproducción.

## C.2. Correcciones de H3.4.0

- **Omisión matemática corregida.** Los entrenamientos históricos imponían simplex en nodos. Desde H3.4.0 las reglas V imponen también suma de interceptos uno y suma de cada pendiente cero, incluida gamma en SD-LDR-V-AO. Se conserva la no negatividad en entrenamiento y se distinguen los dos residuos fuera del árbol. La normalización algebraica es un diagnóstico explícito. [Auditoría](h3_3_audit_report.md)
- **Selección provisional.** Sustituir la preferencia histórica por gamma activo por una comparación de objetivos verificados dentro de familia. En empates de hasta `1e-7` se conserva la referencia gamma cero si es elegible y después se ordena por identificador. La opción `--historical-selection` conserva la convención anterior para comparaciones con los archivos H3.3. La selección independiente por validación queda abierta.
- **Tipos de evidencia.** IH-V-MANUSCRIPT-v0 adapta el algoritmo 2 a la cronología v0. IH-V-LEGACY identifica el código de maestro binario revisado estáticamente. SD-LDR-V-AO sigue siendo la extensión con física y demanda en ambos bloques. El rango fila completo permite transferir cotas E a SD en el mismo dominio del árbol. El piloto reutiliza los paneles y presupuestos H3.3.5. [Validación](h3_4_0_correction_validation_report.md)

## C.3. Diseño controlado H3.4.1

- **Instancia y muestra.** Mantener W4 y entrenar B16, B81 y B128 con semilla 202, iniciando cada árbol desde un flujo fresco. Son árboles muestreados por separado. Los tres catálogos comparten cada árbol y las nueve celdas comparten el panel de W4 ya generado en H3.3.5. La ramificación online permanece B16. [Configuración](../configs/h3_4_1.json)
- **Costos de entrenamiento.** Una resolución global tiene 60 s de CPLEX y un hilo. Un bloque iterativo tiene 2 s con máximos predefinidos de vueltas e inicializaciones. Se distingue costo incremental SD, costo completo con E y proyección. El entrenamiento continuo se cobra una vez por árbol y se guardan nuevos LP de proyección para cada catálogo.
- **Alcance de las cotas.** La referencia escalar libre impone el mismo intervalo, física y cronología. Su cota CPLEX global o la del QP convexo superior se puede aplicar a E y SD. La transferencia de una cota específica de E a SD exige rango fila completo y dominio compatible. Los rangos de matrices con (B) reconstruido son condicionales a las operaciones verificadas.
- **Benchmarks.** MAX-PRICE y MIN-PRICE fijan precios por producto y reutilizan el LP causal de E. Las coincidencias de IH con MAX se miden en el árbol, sobre estados propios en ejecución y por acciones operacionales. [Diseño y resultados](h3_4_1_experimental_design_report.md)

## C.4. Pipeline H3.5

- **Selección.** Evaluar cada regla verificada en validación independiente y seleccionar por beneficio medio causal. Dentro de `1e-7`, se prefiere la referencia gamma cero y se desempata por identificador. Los candidatos y el criterio permanecen fijos durante validación.
- **Congelación.** Las políticas, escalas, árboles, opciones, presupuestos y semillas se identifican en un manifiesto que se escribe antes de generar la primera trayectoria de test. Las reglas idénticas dentro de una familia comparten el cálculo de validación y cada candidato conserva su entrada y puntuación.
- **Unidad estadística.** Las diferencias se calculan sobre shocks comunes. Se resume cada bloque por separado y el error estándar y el intervalo t entre ajustes usan una media por bloque. Los cuantiles combinados por trayectoria son descriptivos.
- **Alcance.** Se mantienen historia completa, características de disponibilidad, modelos y controladores existentes. Memoria reducida, agregación y regularización quedan postergadas. [Protocolo realizado](h3_5_experimental_pipeline_report.md)

## C.5. Referencia REL-EVAL

- REL-EVAL proyecta mediante argmax la relajación multietapa libre y resuelve un LP con los precios fijados. Los empates dentro de `1e-8` eligen el menor precio. La relajación certificada acota el beneficio discreto en el mismo árbol.
- REL-EVAL-RH repite el procedimiento en cada ventana condicional. Después del evento, ambos LP conservan precio y pedido de la raíz. En la posdecisión terminal solo se resuelve el LP con esas decisiones fijadas.
- REL-EVAL-RH es una referencia opcional del pipeline. Sus resoluciones se contabilizan online. [Validación W2/W4](h3_6_rel_eval_validation_report.md)

## C.6. Tolerancia del inventario en reglas dependientes del estado (2026-12-23)

- **Decisión anterior.** `ScalarRule.evaluate` y `VectorRule.select` exigían disponibilidad ≥ 0 sin tolerancia. Los verificadores aceptaban residuos de hasta `1e-7` y los recortaban a cero.
- **Decisión nueva.** Las reglas SD usan la constante `FEASIBILITY_TOLERANCE = 1e-7` del verificador (`ato_pricing.data`). Un valor menor que `-1e-7` lanza un error. Un valor en `[-1e-7, 0)` se recorta a 0. Los valores no negativos no cambian. Las rutas IS (proyección y consistencia) y OOS (`select_state`) pasan por las mismas reglas.
- **Razón.** En la campaña inicial histórica H4 c1 (no en la campaña oficial c2), 175 de 200 instancias abortaron con residuos de CPLEX y de coma flotante entre `-9.95e-9` y `-4.4e-16`. Ninguno de esos valores es una violación física.
- **Resultados afectados.** Ninguna entrada que el código original pasó a una regla SD en los 241 registros SD/IH completos estaba en `[-1e-7, 0)`; ver `analisis/04b_entradas_select.py`. Los valores de esos registros no cambian. Las firmas de código sí cambian, porque `data.py`, `verify.py`, `scalar_rule.py` y `vector_rule.py` entran en la huella de entrenamiento y evaluación. Pruebas: `tests/test_inventory_tolerance.py`.

**Estado posterior (29-12-2026).** La campaña c2 con esta corrección se ejecutó en su totalidad: 200/200 instancias en IS, validación y OOS. Los resultados oficiales son [c2](../analisis/c2_relanzada/REPORTE_GENERAL.md). Los datos c1 y piloto se conservan exclusivamente como evidencia histórica de esta decisión.

## C.7. Protocolo común H4.1

- Separar H de planificación, N de simulación, W=1 de implementación y B de hojas efectivas. Mantener H más allá de N y reponer las B hojas posdecisión en las etapas aún inciertas. Con H=1 la posdecisión tiene una hoja.
- Compartir semillas indexadas por trayectoria, periodo y fase. Cada método conserva su stock y pipeline. Los árboles con B iguales tienen las mismas historias y probabilidades. Rechazar leyes que no alcancen B hojas efectivas con este muestreo.
- TS-RH conserva las igualdades por periodo de TS-COMMIT dentro de una ventana. Solo precio y compra de la raíz quedan fijos después del hazard. La siguiente ventana recalcula ambos.
- Aplicar un reloj común de 900 s por fase para los tres métodos y un nivel ampliado de 1800 s. Usar un hilo CPLEX. REL-EVAL-RH comparte el reloj entre sus dos LP y mantiene el desempate de menor precio. Registrar estados nativos, verificaciones y respaldo explícito.
- Mantener valor terminal cero en la ventana modelada. Solo se contabilizan flujos realizados hasta N. Conservar en el reporte los pedidos pendientes anunciados, aunque su llegada sea posterior a N.
- Tratar la evaluación OOS de c2 como diagnóstico del protocolo decreciente. Separar campañas y exigir autorización antes de producción. [Especificación y validación H4.1](h4_1_rolling_horizon.md)

## C.8. Posdecisión por subárbol H4.2

- Mantener la predecisión H4.1 con un reloj acumulado de 900 s o 1800 s y guardar la solución completa. Seleccionar el hijo inmediato más cercano mediante la distancia por bloques con escalas teóricas IID. Conservar su descendencia y sustituir solo el shock de raíz por el observado.
- Resolver un LP de operaciones con todos los precios de la rama fijados. Fijar también el pedido ya ejecutado. Los pedidos futuros de TS-RH siguen siendo comunes por periodo dentro del subárbol. El LP tiene su propio límite de seguridad, inicialmente 900 s.
- Si falta un LP verificado a tiempo, ejecutar las ventas de la raíz seleccionada tras recortarlas a la demanda real y reescalarlas por disponibilidad de componentes. Registrar el motivo y conservar la simulación causal.
- Los valores condicionados coinciden para MS y REL-EVAL certificados si el shock coincide y se fijan las mismas decisiones. En TS, las compras originalmente compartidas entre ramas pueden mejorar al resolver dentro de una sola rama. [Especificación H4.2](h4_2_rolling_horizon.md)

## C.9. Producción H4.2

- S4/K10, H=8, N=30, W=1, seis celdas que cruzan B=128/256/512 y U00/U11. Diez réplicas independientes por celda. La posdecisión restringe a 64/128/128 hojas según las ramas efectivas de la raíz.
- Compartir paneles y flujos de planificación por réplica. Compartir las realizaciones dentro de cada ambiente y usar los mismos sorteos base entre ambientes para el contraste pareado de incertidumbre. Mantener el estado físico propio de cada método.
- Conservar el protocolo H4.2 y el gap MIP relativo del 1 % usado en el piloto de 30 periodos. Cada fase dispone de 900 s, con alternativa común de 1800 s. Los doce procesos usan un hilo CPLEX cada uno.
- Confirmar cada periodo tras replay y recuperar el último checkpoint verificado. El beneficio por periodo de una trayectoria es la unidad del contraste. Usar cinco periodos iniciales y cinco finales para el diagnóstico temporal.
- La preparación incluye el manifiesto, el lanzamiento, la reanudación y el análisis. El investigador ejecutará manualmente la campaña. [Diseño y validación](h4_2_production_campaign.md)

## D. Regla de actualización

Cada cambio material debe registrar fecha, decisión anterior, decisión nueva, razón, fuente o prueba y resultados afectados. No cambiar una convención después de ver el test sin declarar una nueva versión de experimento.

Normalizaciones, hiperparámetros, grillas de coeficientes y selección de políticas se fijan con entrenamiento/validación. El panel de test no se usa para seleccionarlos.

Un fallo de implementación no se corrige modificando el resultado esperado de una fixture manual para que coincida con el solver.
