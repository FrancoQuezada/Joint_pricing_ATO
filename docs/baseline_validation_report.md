# Validación del MILP base H1–H2

8 de diciembre de 2026 · ATO-Pricing v0.

**H1 y H2 validados para las instancias finitas especificadas.** Se ejecutaron 17 pruebas, incluidas las comprobaciones aplicables de V01–V11. CPLEX certificó los óptimos de 13 instancias con oráculo y del ejemplo muestreado. El comprobador independiente aceptó todas las soluciones correspondientes. Las 8 pruebas del núcleo también pasaron con los paquetes externos deshabilitados.

## Reproducción

Ejecutar desde la raíz de la carpeta de trabajo, con CPython 3.10 y las interfaces de CPLEX accesibles para el mismo intérprete.

```bash
PYTHONPATH=src python3 -S -m unittest discover -s tests -p 'test_core.py' -v
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 tests/fixtures.py > /tmp/ato-pricing-fixtures.json
PYTHONPATH=src python3 examples/minimal.py --config configs/minimal.json > /tmp/ato-pricing-minimal.json
```

El primer comando prueba datos, incertidumbre, árbol y replay con la biblioteca estándar. La suite completa requiere CPLEX y reporta un error si el runtime falla. Cada JSON exporta parámetros, historias y probabilidades, decisiones por nodo, metadatos de resolución, llegadas, disponibilidad, demanda, ventas, inventarios, pipeline pendiente, ingresos, compras y holding. La exportación de las fixtures vuelve a leer las decisiones desde JSON antes de la verificación. [Pruebas analíticas y exportador](../tests/fixtures.py) · [Ejemplo](../examples/minimal.py)

Para verificar el runtime en otro entorno, abrir el intérprete compatible con la instalación de CPLEX y ejecutar la siguiente prueba desde la raíz. La primera parte comprueba versiones, carga del ejecutable compartido y resolución real. En un entorno sin paquetes, se debe habilitar primero la API `cplex` compatible con la versión instalada de Studio e instalar `docplex==2.31.254` en ese mismo entorno si hace falta. [Instalación de la API CPLEX](https://ibmdecisionoptimization.github.io/cplex-python-doc/)

```bash
python3 - <<'PY'
import platform
import cplex
import docplex
from docplex.mp.model import Model

with cplex.Cplex() as engine:
    print(platform.python_version(), docplex.__version__, cplex.__version__, engine.get_version())
with Model() as model:
    x = model.binary_var()
    model.maximize(x)
    solution = model.solve()
    assert model.solve_details.status_code == 101 and solution.objective_value == 1
    print(model.solve_details.status, solution.objective_value)
PY
```

## Configuración efectiva

| Parámetro | Valor |
| --- | --- |
| Sistema e interfaces | Linux x86-64, CPython 3.10.12, DOcplex 2.31.254, API nativa y runtime CPLEX 22.1.1.0 |
| Límite, hilos y semilla de CPLEX | 60 s, 1 hilo, 13 |
| Tolerancias de CPLEX | Factibilidad $10^{-8}$, integridad $10^{-8}$, gap relativo y absoluto 0 |
| Tolerancias del comprobador | Factibilidad absoluta $10^{-7}$, objetivo absoluto $10^{-7}$ y relativo $10^{-9}$ |
| Probabilidades del árbol | Suma por padre y por capa con tolerancia absoluta $10^{-12}$ |
| Configuración de fixtures | Parámetros físicos, shocks, masas y fijaciones en código. Las etapas deterministas tienen masa 1. Los oráculos y los casos con shocks desiguales se detallan abajo. |
| Configuración del ejemplo | Tres componentes, dos productos, dos periodos y branching `[2,2]`. Epsilon común uniforme en `[0.9,1.1]`, deltas independientes normales `(0,0.5)` como media y desviación, y $L\in\{1,2\}$ con pesos `[0.75,0.25]` por componente. Semillas de instancia, entrenamiento, validación, test y planificación `101,202,303,404,505`. Se usó 202. |

[Configuración reproducible](../configs/minimal.json) · [Prueba del entorno y auditoría](implementation_audit.md)

## Resultados de optimización

En todas las filas hubo incumbente y CPLEX devolvió estado 101, óptimo entero. La mejor cota coincidió con el objetivo observado y el gap relativo fue 0. La columna de tiempo muestra una ejecución, en milisegundos, e incluye por separado el tiempo reportado por CPLEX y el tiempo de pared de la llamada de resolución. El JSON conserva esos tiempos y la medida de ticks deterministas.

| Caso | Objetivo esperado | CPLEX / cota | Replay | Solver / pared (ms) | Resultado físico o informativo observado |
| --- | ---: | ---: | ---: | ---: | --- |
| V01 | 8 | 8 / 8 | 8 | 2.046 / 4.450 | Precio 4 único con masas 0.5/0.5. Pedido 0, ventas (1,3), inventarios (2,0). El contrafactual anticipativo vale 9. |
| V02 | 6 | 6 / 6 | 6 | 1.543 / 3.179 | Masas 0.8/0.2. Precio 2 único, pedido 0 y ventas (3,3). A precio 4 el oráculo da 5.6. |
| V03 | 5 | 5 / 5 | 5 | 0.356 / 1.289 | Precios fijados 4,10. Venta inicial 0 e inventario 1. Ventas finales (0,1) ante ramas 0.5/0.5 con una sola decisión previa en $t=2$. El contrafactual anticipativo vale 7. |
| V04 | 6 | 6 / 6 | 6 | 0.342 / 1.330 | Pedidos (2,0), recepciones y ventas (0,2), inventario final 0. Compra de 4 al emitir y venta de 10 en $t=2$. |
| V04, demanda positiva | 6 | 6 / 6 | 6 | 0.431 / 1.604 | Con pedido inicial fijo de 2 y demanda 2 en $t=1$, la venta inicial es 0. Se reciben y venden 2 en $t=2$. |
| V04, llegada tardía | −4 | −4 / −4 | −4 | 0.442 / 2.110 | Con pedido inicial fijo de 2 y $L_1=2$, las ventas y recepciones de ambos periodos son 0. El pedido queda pendiente para $t=3$ y su compra se cobra en $t=1$. |
| V05 | 18 | 18 / 18 | 18 | 0.505 / 2.439 | Pedidos fijados (4,2,0,0), $L_1=3$ y $L_2=1$. Recepciones y ventas (0,0,2,4), inventarios 0. Ingresos 30 y compras 12. |
| V06 | 20 | 20 / 20 | 20 | 0.374 / 1.453 | $I_0=1$, recepciones (0,3), ventas (1,3), inventarios 0 y compras nuevas 0. |
| V07 | 8 | 8 / 8 | 8 | 0.459 / 2.250 | Un único componente común en stock. Ventas (0,1) a precios (5,8), inventario (0,1,0). |
| V08 | 0 | 0 / 0 | 0 | 0.378 / 1.621 | Demanda bruta −2, demanda v0 0, venta 0 y stock final 1. |
| V09 | −2 | −2 / −2 | −2 | 0.478 / 2.445 | Pedido 0, venta 0, stock final 2 y holding de 2 en el último periodo. |
| Cantidad fraccionaria | 3 | 3 / 3 | 3 | 0.350 / 1.463 | Una compra inicial de 1.5 para ambas señales de $L$. Recepción y venta de 1.5 con probabilidad 0.8, de 0 con probabilidad 0.2. Ingreso esperado 6 menos compra 3. |
| Compra condicional | 5.2 | 5.2 / 5.2 | 5.2 | 0.513 / 2.375 | Pedido inicial fijo de 2 por costo 4. Compra adicional de 2 solo en el nodo de masa 0.2 en $t=2$. Recepción de 2 en $t=3$ en ambas ramas. Valor $10-4-0.2(4)=5.2$. |
| Ejemplo configurable | — | 27.4567351362 / 27.4567351362 | 27.4567351362 | 2.373 / 3.456 | 3 nodos previos, 6 posteriores y 4 hojas. 75 variables y 60 restricciones. Ambos productos se ofrecen a 6 y 7 en la raíz y se reciben cantidades distintas en $t=2$ según la señal de entrega. |

Los objetivos se muestran redondeados. En las fixtures, el máximo entre los residuos de balances, demanda, no negatividad, precio y desagregación fue $4.45\times10^{-16}$, y la diferencia entre el objetivo de CPLEX y el replay fue cero en el JSON. En el ejemplo los máximos fueron $4.45\times10^{-16}$ para factibilidad y $3.56\times10^{-15}$ para el objetivo. La verificación usa ventas y precios exportados, reconstruye el stock con un calendario propio y calcula el beneficio esperado ponderando la suma de cada trayectoria. [Comprobador independiente](../src/ato_pricing/verify.py)

## Resultados de datos, información y estado del solver

| Control | Resultado observado |
| --- | --- |
| V10, árbol exacto | Raíz previa única y dos hijos posteriores en $t=1$. Capas previas de tamaños 1 y 2, capas posteriores de tamaños 2 y 4, masa uno por capa. Un camino duplicado se fusionó. Las continuaciones del evento bajo tuvieron probabilidad 0.75 o 0.25 según el prefijo, conservando ambas leyes condicionales. |
| V10, información | Un mismo historial previo comparte una única decisión al cambiar el futuro. Se rechazó una decisión adicional etiquetada por hoja. Cambiar solo el shock futuro conservó la historia y el registro físico actual con las acciones fijadas. |
| V10, branching | Se rechazaron longitud corta o larga y factores inválidos. En un proceso determinista muestreado con branching `[2,3]`, los resultados duplicados se fusionaron en un único nodo posterior en cada periodo, con probabilidad condicional 1. |
| V11, validación y aleatoriedad | Se rechazaron probabilidades negativas, no finitas o con masa inconsistente, lead times no enteros o menores que 1, dimensiones incompatibles y grillas duplicadas o desordenadas. Cambiar la semilla de muestreo cambió el árbol manteniendo BOM, costos, precios, inventario inicial y pipeline. Los caminos de test se generaron sin construir un árbol y con un flujo diferente de planificación. El estado aleatorio global coincidió antes y después. |
| V11, dominio | Se inspeccionaron los tipos de CPLEX. Las cantidades fueron continuas con cota inferior cero y la selección fue binaria. CPLEX devolvió el pedido fraccionario de 1.5 en la fixture correspondiente. |
| Pruebas adversas de replay | Se detectaron errores de precio, ventas por encima de demanda, desagregación inconsistente, inventario negativo y corrupción del balance y del objetivo. Dos recepciones iniciales en $t=1$ se sumaron y una posterior al horizonte permaneció registrada como pendiente. |
| Infactibilidad y límite de tiempo | Una V01 con ambos selectores fijados a 0 obtuvo código 103, sin incumbente ni objetivo. En una prueba diagnóstica separada con límite $10^{-10}$ s, V01 devolvió código 108, sin incumbente ni certificado de óptimo, objetivo, cota utilizable o gap. La segunda observación depende de la temporización de la máquina. |

El diagnóstico de tiempo se reproduce construyendo la fixture V01 y pasando `SolveOptions(time_limit=1e-10)` al resolver. Los resultados con y sin incumbente llevan el estado original de CPLEX. Un tiempo límite se registra como tal y el certificado de óptimo exige código 101. Ninguna prueba requerida de H1–H2 quedó omitida. [Pruebas del núcleo](../tests/test_core.py) · [Pruebas CPLEX](../tests/test_baseline.py) · [Metadatos](../src/ato_pricing/baseline.py)

## Alcance y siguiente hito

La validación cubre los árboles finitos v0, con observación idealizada posterior al evento, horizonte finito y valor terminal cero. El ejemplo usa una sola discretización IID pequeña. La reproducción de campañas del legado, las conclusiones de desempeño fuera de muestra y la sensibilidad al tamaño del árbol requieren experimentos adicionales. [Auditoría](implementation_audit.md) · [Plan de investigación](research_plan.md)

El siguiente encargo H3 puede empezar por el simulador causal con inventario y pipeline propios por política. Las primeras políticas ejecutables serían MS-RH con árboles de continuación independientes del futuro de test y TS-COMMIT con un controlador causal de ensamblaje. Las pruebas deben fijar el prefijo y variar el futuro oculto para comprobar causalidad, y comparar por replay las acciones exportadas. Después corresponde cerrar la representación del selector de precio y sus empates antes de implementar E-LDR y SD-LDR. El piloto completo fuera de muestra y el estudio de escalabilidad quedan para H4 y H5. [Contrato operativo](evaluation_framework.md) · [Decisiones de LDR](decision_rules.md)
