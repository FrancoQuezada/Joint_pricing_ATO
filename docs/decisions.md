# Registro de decisiones y supuestos

Fecha de corte: 8 de diciembre de 2026. Este registro distingue autorización del usuario de elecciones metodológicas provisionales.

## A. Decisiones acordadas con el usuario

| ID | Decisión | Consecuencia |
|---|---|---|
| A01 | El proyecto estudia joint pricing y ATO multietapa con demanda y lead times inciertos. | Mantener coordinación económica y cronología en todos los modelos. |
| A02 | El usuario tiene CPLEX y no tiene Gurobi. | El núcleo nuevo se ejecutará con CPLEX. |
| A03 | Primero comparación simple de políticas; después escalabilidad. | No iniciar descomposición ni experimentos grandes en H0–H2. |
| A04 | Revisar escenarios y literatura LDR antes de asumir que el enfoque previo es correcto. | Auditar los supuestos y la representación antes de migrar las aproximaciones. |
| A05 | Comparar MS, E-LDR, SD-LDR, una política pertinente de literatura y política TS, preferentemente fuera de muestra. | Definir políticas completas y una evaluación causal común. |
| A06 | Preparar documentos y prompt antes de implementar. | Este paquete es documental; la implementación comenzará en el siguiente encargo a CODEX. |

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
| O02 | Pesos relajados, scores discretizados o precio escalar en las LDR. | H3, después de revisar literatura y formular entrenamiento y ejecución consistentes. |
| O03 | Optimalidad de SD-LDR continua, familia con grilla o método aproximado. | H3; derivar la formulación y delimitar qué certifica CPLEX. |
| O04 | Memoria completa, retardos limitados, agregación y estado de pipeline. | H3/H4 mediante pruebas de representación y comparación controlada. |
| O05 | Algoritmo y adaptación de literatura que se comparará. | H3, texto completo y tabla de diferencias; Oh et al. es candidato prioritario. |
| O06 | Benchmark TS concreto y eventual TS-RH adicional. | H3; comenzar con definición explícita TS-COMMIT y controlador causal. |
| O07 | Tamaño estadístico final del estudio. | Después del piloto, usando dispersión de diferencias y costos de cómputo observados. |
| O08 | Métodos de escalabilidad. | H5, una vez comprobado el interés y el cuello de botella de las políticas. |
| O09 | Observación parcial de demanda o de fechas de llegada. | Extensión posterior; exige una filtración y estados distintos. |

## D. Regla de actualización

Cada cambio material debe registrar fecha, decisión anterior, decisión nueva, razón, fuente o prueba y resultados afectados. No cambiar una convención después de ver el test sin declarar una nueva versión de experimento.

Normalizaciones, hiperparámetros, grillas de coeficientes y selección de políticas se fijan con entrenamiento/validación. El panel de test no se usa para seleccionarlos.

Un fallo de implementación no se corrige modificando el resultado esperado de una fixture manual para que coincida con el solver.
