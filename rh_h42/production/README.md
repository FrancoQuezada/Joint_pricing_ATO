# Producción H4.2

Ejecutar desde la raíz con Python, CPLEX y DOcplex locales. SciPy calcula intervalos pareados y Matplotlib genera figuras y el reporte PDF. El manifiesto de 60 instancias y 180 ejecuciones ya está en [data/instances.json](data/instances.json). Regenerarlo es determinista.

## Lanzamiento manual y reanudación

```bash
python3 rh_h42/production/generate_instances.py
python3 rh_h42/production/run_campaign.py --dry-run
python3 rh_h42/production/run_campaign.py --workers 12
```

El tercer comando inicia el cálculo o continúa desde los checkpoints existentes. Cada trabajador lanza un proceso por instancia y ejecuta sus tres métodos secuencialmente. CPLEX y las bibliotecas numéricas usan un hilo por proceso. El monitor solo observa la memoria. Un bloqueo de campaña evita lanzadores simultáneos para una misma raíz y cada instancia tiene su propio bloqueo.

Los filtros `--cell C03` y `--replica 4` seleccionan instancias. `--dry-run` enumera las ejecuciones sin llamar al solver. Para iniciar una campaña independiente con 1800 s por fase:

```bash
python3 rh_h42/production/generate_instances.py --root rh_h42/production/data-1800 --phase-seconds 1800
python3 rh_h42/production/run_campaign.py --root rh_h42/production/data-1800 --workers 12
```

Todas las herramientas aceptan `--root`. La raíz predeterminada es `rh_h42/production/data`. Cada raíz conserva una configuración y una firma de ejecución. Si cambian las entradas, la versión del código de ejecución o el runtime, usar otra raíz para los nuevos resultados.

## Monitoreo y resultados

```bash
python3 rh_h42/production/campaign_status.py
python3 rh_h42/production/campaign_status.py --json
python3 rh_h42/production/consolidate_results.py
python3 rh_h42/production/analyze_results.py
python3 rh_h42/production/generate_report.py
```

El lanzador consolida las ejecuciones completas al terminar. La consolidación manual permite actualizar esa vista. En `analysis/` quedan CSV, JSON, 12 figuras en PNG y PDF y el reporte Markdown y PDF. La tabla `status.csv` identifica ejecuciones incompletas e incompatibles. Los contrastes usan únicamente trayectorias completas y pares disponibles con semillas compatibles. El monitor muestra progreso por celda y método, RSS en ejecución, pico RSS por proceso y el tiempo restante estimado.

En `runs/<instancia>/` están el log, los árboles originales por periodo y los checkpoints por método. Cada checkpoint preserva el ledger, los dos registros de fase, los hashes y el enlace al checkpoint anterior. Al reanudar, se verifica el prefijo archivado, se recupera su inventario y pipeline final y se optimiza desde el periodo siguiente. Si un proceso se interrumpe dentro de un periodo, se retoma la última frontera ya escrita. El estado financiero obtiene cada periodo de un único checkpoint.

## Smoke test y evidencia

```bash
python3 rh_h42/production/generate_instances.py --root /tmp/h42-smoke --smoke
python3 rh_h42/production/run_campaign.py --root /tmp/h42-smoke --workers 12
python3 rh_h42/production/analyze_results.py --root /tmp/h42-smoke
python3 rh_h42/production/generate_report.py --root /tmp/h42-smoke
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 tests/fixtures.py > /tmp/ato-h42-h2.json
```

El smoke usa semillas separadas, tres periodos y árboles de 2, 4 y 8 hojas. [Informe de preparación y validación](../../docs/h4_2_production_campaign.md)
