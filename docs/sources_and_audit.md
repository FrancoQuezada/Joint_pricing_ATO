# Fuentes, trazabilidad y auditoría preliminar

Revisión documental y estática realizada para este paquete el 8 de diciembre de 2026. No se ejecutó el proyecto anterior ni se compararon numéricamente Gurobi y CPLEX. Los hallazgos de código son observaciones de los archivos consultados; su impacto computacional deberá reproducirse en casos mínimos.

## 1. Fuentes del proyecto

### MANUSCRIPT

Vicente Arce. *Coordination of pricing and production in an assemble-to-order system under uncertain demand and lead times*. PDF de 35 páginas aportado al proyecto.

Archivo incluido: [Manuscrito_VicenteArce.pdf](../references/Manuscrito_VicenteArce.pdf).

Se revisaron las secciones pertinentes a la especificación, especialmente páginas 6–14, figura 2 y ecuaciones (1)–(16). La cronología y ecuaciones relevantes se verificaron también visualmente.

| Parte del documento | Evidencia para el paquete |
|---|---|
| Pp. 6–7, figura 2 | Pedidos y precios antes de demanda; ensamblaje después. |
| P. 7, conjunto de llegadas | Un pedido emitido en τ está disponible desde τ+L; se admiten cruces de órdenes. |
| P. 9, ecs. (1)–(9) | Beneficio, demanda, precio único, balance, no anticipatividad y dominios. |
| Pp. 10–11, ecs. (10)–(12) | Ventas desagregadas por precio y objetivo lineal. |
| Pp. 11–14, ecs. (13)–(16) y explicación | Aproximación afín de precios y uso de estado procedente de iteraciones anteriores. |

El anuncio exacto del lead time no queda inequívocamente especificado. La demanda escrita no incluye recorte total en cero. Estos puntos se resuelven como convenciones v0 visibles en [decisions.md](decisions.md).

La descripción verbal de two-stage en p. 8 no coincide con la definición del modelo TS del archivo de código revisado. Se debe nombrar cada benchmark por sus decisiones y su información, no por una etiqueta genérica.

### README-ATTACHED

[README_legacy_attached.md](../references/README_legacy_attached.md), copia del archivo aportado por el usuario. Describe dependencias Gurobi y una estructura que no coincide completamente con la versión de archivos consultada en línea. Sirve como referencia histórica, no como prueba de estado actual.

### LEGACY-REPO

[varce104/ATO_PRICING](https://github.com/varce104/ATO_PRICING), archivos consultados en la rama main.

Los SHA de la tabla son **blobs de archivo**, no un commit común. No se dispone en este paquete de un checkout completo fijado a un commit. CODEX debe registrar el commit real al comenzar y volver a comprobar los hallazgos sobre esa versión.

| Archivo consultado | SHA de blob |
|---|---|
| [data/generator.py](https://github.com/varce104/ATO_PRICING/blob/main/data/generator.py) | `a44ddb94910ec23be2c60db70071c8009e39bfb7` |
| [models/linealization_prop.py](https://github.com/varce104/ATO_PRICING/blob/main/models/linealization_prop.py) | `6ce1ba152bfdd4f0c56129bb95ce1d7f18c600bc` |
| [data/phi_features.py](https://github.com/varce104/ATO_PRICING/blob/main/data/phi_features.py) | `7133ca53a414fab2925ae2a995b2ad4bc919a718` |
| [data/demand.py](https://github.com/varce104/ATO_PRICING/blob/main/data/demand.py) | `7c5beec61c6cdb65cebafc172c5434b19bfedf62` |
| [data/extract.py](https://github.com/varce104/ATO_PRICING/blob/main/data/extract.py) | `25022f80e95430ffe7e97673d87b3fdea683c587` |
| [sol_approach/rolling_horizon.py](https://github.com/varce104/ATO_PRICING/blob/main/sol_approach/rolling_horizon.py) | `c0158c2d0322f5c473e1d7a89e1c9ff058e3cd16` |

## 2. Hallazgos estáticos y acción propuesta

| Hallazgo observado | Interpretación y límite | Acción |
|---|---|---|
| El generador muestrea por grupos antes de incrementar el número de grupos según el branching. | El primer evento aleatorio queda común a las hojas con esa construcción. Una raíz única es correcta; un primer hazard único no representa incertidumbre inicial si esta se pretende. | Representar raíz previa y realizaciones posteriores separadamente; probar V01 y V10. |
| La agrupación de decisiones del MS y la actualización de grupos no se alinean de forma transparente con la revelación del generador. | Hay un riesgo identificable de que x/w usen un shock actual y de que y distinga historias todavía idénticas. No se ha medido el efecto numérico. | Contrastar generador y NAC conjuntamente; formular por nodos informativos y probar V03. |
| El helper de rolling horizon sustituye los shocks de la primera etapa de la ventana por los realizados de test. | Bajo nuestro DHD, esos datos no pueden entrar antes de fijar precio y pedido. La operación podría corresponder a otra cronología, que debe declararse. | No copiar esa convención; una raíz predecisión conserva incertidumbre actual. |
| Delta se genera como max(0,normal). | Es una normal rectificada con masa en cero; no una normal condicionada ni una normal sin recorte. Cambia la media y el soporte. | Nombrar la distribución real y separar recorte de delta y de demanda total. |
| La tabla de demanda usa max(0,epsilon(a−bp)+delta). | Difiere de la expresión bruta escrita en el PDF para valores negativos. | V0 recortada explícita; equivalencia con PDF solo en dominio compatible. |
| `build_phi` está definido dos veces; la segunda definición oculta la primera. | La implementación activa debe ser identificada antes de interpretar experimentos. | Unificar la especificación; no copiar ambas definiciones. |
| La matriz de features activa reserva posiciones de periodos futuros y las rellena con cero. | Hay coeficientes redundantes para cada etapa. Eliminarlos puede reducir dimensión sin perder esa familia. | Indexar solo features observables y útiles; t=1 puede ser solo intercepto. |
| La semilla de configuración alimenta tanto parámetros estructurales como incertidumbre. | Cambiar una réplica puede cambiar la instancia económica, no solo el entrenamiento. | Separar semillas de instancia, entrenamiento, validación, test y planificación online. |
| La versión de lead time determinista redondea una media muestral. | El valor depende de muestras y no equivale necesariamente al parámetro determinista deseado. | Configurar directamente un L determinista explícito. |
| El TS del archivo fija x y precios para todos los periodos, pero permite recourse por trayectoria completa. | No define por sí solo un ensamblaje causal; no hay dominancia general automática respecto a MS. | Distinguir objetivo TS, política TS-COMMIT y eventual TS-RH. |

El generador admite configuraciones más amplias que la instancia por defecto; no se concluye que toda restricción sea un error. Por ejemplo, un sufijo con branching 1 puede ser una aproximación deliberada. Debe declararse su efecto sobre la información y la adaptabilidad.

Una semilla común entre funciones no demuestra por sí sola una correlación de demanda y suministro deseada. La dependencia conjunta se debe definir y comprobar.

La heurística iterativa necesita una auditoría propia en H3. El estado fijado desde iteraciones anteriores no certifica por sí mismo el óptimo global de una política con estado endógeno. El primer encargo no requiere migrar esa heurística.

## 3. Fuentes primarias de LDR y control

### BL22

Merve Bodur y James R. Luedtke (2022). *Two-stage linear decision rules for multi-stage stochastic programming*. Mathematical Programming 191, 347–380. Publicación online 2018.

- [DOI](https://doi.org/10.1007/s10107-018-1339-4).
- [Ficha editorial](https://link.springer.com/article/10.1007/s10107-018-1339-4).
- [Preprint de los autores](https://optimization-online.org/wp-content/uploads/2018/03/6531.pdf).

Revisadas las secciones de definición de LDR, bases y parametrización de variables de estado. Su two-stage LDR hace afín el estado respecto a información exógena; no equivale sin más a optimizar un precio afín en un inventario endógeno. Se usa para distinguir conceptos y guiar la formulación.

### BG18

Dimitris Bertsimas y Angelos Georghiou (2018). *Binary decision rules for multistage adaptive mixed-integer optimization*. Mathematical Programming 167, 395–433. Publicación online 2017.

- [DOI](https://doi.org/10.1007/s10107-017-1135-6).
- [PDF de los autores](https://www.mit.edu/~dbertsim/papers/Robust%20Optimization/Binary%20decision%20rules%20for%20multistage%20adaptive%20mixed-integer%20optimization.pdf).

Revisada la definición de reglas binarias y sus bases. Referencia para decisiones discretas; no avala la exactitud de relajar pesos de precio y aplicar argmax posteriormente.

### SEE10

Chuen-Teck See y Melvyn Sim (2010). *Robust Approximation to Multiperiod Inventory Management*. Operations Research 58(3), 583–594.

- [Artículo y DOI](https://pubsonline.informs.org/doi/10.1287/opre.1090.0746).

Se verificaron datos bibliográficos y resumen. El trabajo es pertinente para modelos de factores y políticas sobre historia de demanda. No se ha revisado aquí el algoritmo completo y no se usa como prueba de suficiencia de una agregación específica de ATO.

### GKM06

Paul J. Goulart, Eric C. Kerrigan y Jan M. Maciejowski (2006). *Optimization over state feedback policies for robust control with constraints*. Automatica 42(4), 523–533.

- [DOI](https://doi.org/10.1016/j.automatica.2005.08.023).
- [Página editorial](https://www.sciencedirect.com/science/article/pii/S0005109806000021).

Verificados los datos bibliográficos y el alcance descrito en el resumen editorial; no se revisó aquí la demostración completa. No se trasladan sus hipótesis automáticamente a pricing discreto, demanda recortada y lead times aleatorios.

## 4. Fuentes para benchmarks y evaluación

### OH14

Sechan Oh, Karthik Sourirajan y Markus Ettl (2014). *Joint Pricing and Production Decisions in an Assemble-to-Order System*. Manufacturing & Service Operations Management 16(4), 529–543.

- [Artículo y DOI](https://pubsonline.informs.org/doi/10.1287/msom.2014.0492).
- [Resumen en IBM Research](https://research.ibm.com/publications/joint-pricing-and-production-decisions-in-an-assemble-to-order-system).

Se verificó el resumen y la pertinencia temática. El trabajo estudia políticas dependientes del estado y una heurística coordinada; incluye backlog en su contexto. **No se ha reconstruido aquí su algoritmo completo.** Es candidato prioritario para LIT-ADAPT, sujeto a leer el texto completo y documentar diferencias de dominio.

### GFB24

Daniele Giovanni Gioia, Edoardo Fadda y Paolo Brandimarte (2024). *Rolling horizon policies for multi-stage stochastic assemble-to-order problems*. International Journal of Production Research 62(14), 5108–5126. Publicación online 2023.

- [DOI](https://doi.org/10.1080/00207543.2023.2283570).
- [Texto de autores, arXiv v3](https://arxiv.org/html/2210.00491v3).
- [Registro institucional](https://iris.polito.it/handle/11583/2984004).

Revisadas formulación, cronología y evaluación rolling horizon. Su orden de eventos observa demanda antes de asignar y producir componentes. Esa cronología no permite justificar que nuestra demanda actual se revele antes del precio. El trabajo orienta la evaluación fuera de muestra y el estudio posterior del horizonte terminal.

## 5. Documentación del solver

### IBM-DOCPLEX

IBM Decision Optimization. *Creating a Mathematical Programming Model*, documentación de DOcplex.MP, sección de restricciones cuadráticas.

- [Documentación oficial](https://ibmdecisionoptimization.github.io/docplex-doc/mp/creating_model.html).

DOcplex/CPLEX no admite de forma general igualdades cuadráticas no convexas entre variables continuas. Un producto entre coeficiente continuo y estado continuo requiere analizar o reformular su estructura. La documentación consultada no demuestra compatibilidad del runtime en el PC; eso se verifica en H0.

### IBM-MIQCP

IBM ILOG CPLEX Optimization Studio. *MIQCP: mixed integer programs with quadratic terms in the constraints*.

- [Documentación oficial](https://www.ibm.com/docs/en/icos/22.1.2?topic=smippqt-miqcp-mixed-integer-programs-quadratic-terms-in-constraints).

Consultar junto con las restricciones y capacidades de la versión efectivamente instalada. Las opciones de objetivos no convexos QP/MIQP no habilitan de forma general restricciones bilineales no convexas.

## 6. Qué queda por comprobar

- Commit común y código completo del legado usado para una futura reproducción.
- Efecto numérico de los problemas informativos identificados.
- Compatibilidad y licencia efectiva de CPLEX en el entorno de ejecución.
- Algoritmo completo y adaptación de OH14 u otro benchmark pertinente.
- Formulación definitiva y garantía de optimalidad de la SD-LDR seleccionada.
- Novedad bibliográfica del estudio y resultados económicos.

El paquete no contiene mediciones de tiempos, beneficios o mejoras de políticas. Las cifras de [validation_plan.md](validation_plan.md) son oráculos de instancias construidas expresamente.
