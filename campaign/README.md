# Ejecución local de la campaña ATO-Pricing

Se necesita Python con la API local de CPLEX y `docplex`. El generador utiliza NumPy y el análisis utiliza SciPy y Matplotlib. Las versiones comprobadas y las decisiones metodológicas están en el [informe H4](../docs/h4_experimental_campaign.md). Ejecuta los comandos desde la raíz del repositorio en Linux.

## Resultados oficiales H4 (ya ejecutada)

La única fuente oficial es [c2_relanzada](../analisis/c2_relanzada/MANIFIESTO.md), con [reporte general](../analisis/c2_relanzada/REPORTE_GENERAL.md) y [tablas consolidadas](../analisis/c2_relanzada/consolidado/). Los datos crudos locales de c2 están en `campaign/h4-c2-e471a64/` (antes `campaign/production-v2/`), protegidos y fuera de Git. Las raíces c1 y piloto son históricas, no fuentes de resultados del paper. No usar la raíz por defecto para consultar c2.

```bash
python3 campaign/campaign_status.py --root campaign/h4-c2-e471a64
```

## Producción (nuevas ejecuciones)

El generador es determinista. Crea archivos de entrada firmados y comprueba la integridad de los que ya existen.

```bash
python3 campaign/generate_instances.py
python3 campaign/run_campaign.py --dry-run
```

El comando de ejecución usa 12 procesos de instancia. Cada proceso utiliza un hilo CPLEX, fija a uno los hilos numéricos internos y ejecuta sus métodos secuencialmente.

```bash
python3 campaign/run_campaign.py
```

Por defecto, las entradas, registros y resultados de una **nueva ejecución** se guardan bajo `campaign/production/`. Esta raíz no es c2. Con `--root /ruta/campana` se puede manejar otra colección de entradas y resultados. Se puede seleccionar otra configuración generadora con `--config`. Usa un directorio diferente si cambian los datos, el código, el runtime o el protocolo de un resultado firmado que quieras conservar.

## Fases, filtros y recuperación

```bash
python3 campaign/run_campaign.py --phase is --case S4-B256-K10-U00 --replica 1
python3 campaign/run_campaign.py --phase validation --case S4-B256-K10-U00 --replica 1
python3 campaign/run_campaign.py --phase oos --case S4-B256-K10-U00 --replica 1
python3 campaign/run_campaign.py --phase is --method SD-LDR-V-AO --workers 4
python3 campaign/run_campaign.py --phase is --retry-failed
python3 campaign/campaign_status.py
python3 campaign/campaign_status.py --phase is --method SD-LDR-V-AO
```

El filtro por método incluye sus dependencias IS. Para ejecutar validación y OOS con un único método, utiliza el mismo filtro en ambas fases. Los nombres `MS-RH` y `REL-EVAL-RH` también se aceptan. La evaluación OOS exige un manifiesto de validación íntegro de la misma selección.

Para reanudar, vuelve a lanzar el comando original. Los resultados completos compatibles se leen del archivo, los métodos incompletos recuperan sus incumbentes y consumen el saldo persistido. Una secuencia interna de ajuste interrumpida puede reiniciarse dentro de ese saldo. El reloj se guarda una vez por segundo. Al recuperar una interrupción sin registro de cierre, se agrega un segundo al último tiempo persistido. `--retry-failed` selecciona estados fallidos o interrumpidos de las fases y el filtro solicitados. El bloqueo de instancia evita una segunda ejecución simultánea. El archivo `run.log` y los estados de fase están en `instances/<id>/`. El estado indica el pico de RSS observado por proceso en KiB en Linux.

La reutilización escalar importa únicamente archivos completos y compatibles de directorios vecinos. Si se ejecutan juntos dos catálogos y ambos necesitan un ajuste aún pendiente, ambos pueden calcularlo. La opción `--no-scalar-reuse` desactiva la importación entre instancias. Los tiempos reportan el costo íntegro del ajuste, incluido el costo de las referencias E empleadas por SD.

## Consolidación y figuras (nuevas ejecuciones)

Para c2 consultar las tablas ya publicadas. Para reconstruirlas, usar `python3 campaign/consolidate_results.py --root campaign/h4-c2-e471a64 --out analisis/c2_relanzada/consolidado`. No escribir resultados de otras campañas en esa carpeta.

```bash
python3 campaign/consolidate_results.py
python3 campaign/generate_figures.py
```

Los archivos JSON y CSV quedan en `analysis/` y las figuras PNG y PDF en `analysis/figures/`, ambos relativos al directorio de campaña. Con resultados incompletos se publica el mejor beneficio provisional disponible. El BKS definitivo de una instancia requiere registros terminales de los nueve métodos, con estados explícitos cuando una formulación o política carece de solución. Las cotas disponibles y las brechas certificadas se pueden consultar antes.

## Prueba rápida

Los siguientes comandos usan dos réplicas W4, dos hojas IS, dos trayectorias de validación y tres de test por ajuste.

```bash
python3 campaign/generate_instances.py --root campaign/smoke --smoke
python3 campaign/run_campaign.py --root campaign/smoke --workers 2
python3 campaign/campaign_status.py --root campaign/smoke
python3 campaign/consolidate_results.py --root campaign/smoke
python3 campaign/generate_figures.py --root campaign/smoke
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 tests/fixtures.py > /tmp/ato-pricing-h2.json
```
