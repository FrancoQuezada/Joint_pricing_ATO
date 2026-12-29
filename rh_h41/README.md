# Piloto H4.1 de horizonte fijo

Desde la raíz, en Linux con CPLEX y DOcplex disponibles:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -p test_h41_fixed_rh.py -v
python3 rh_h41/run_pilot.py --workers 4
python3 rh_h41/probe_window.py
```

El comando ejecuta las cinco celdas diagnósticas explícitas de [la configuración](../configs/h4_1_pilot.json). La grilla provisional se usa para la estimación de esfuerzo. `--cell ID` selecciona una celda y se puede repetir. `--root RUTA` cambia la salida local sin afectar c2. Las versiones y hashes forman parte de la firma de cada corrida. Repetir el mismo comando recupera los trabajos completos y vuelve a calcular solo los trabajos ausentes. Cada trabajador procesa los tres métodos de una trayectoria secuencialmente con CPLEX de un hilo.

El resumen está en `output/summary.json`. En el archivo crudo por réplica y trayectoria se conservan ambos flujos de semillas, los hashes de árboles, precios y compras, ventas, demanda, inventarios, pipeline, costos, balances, tiempos, respaldos y los certificados de cada llamada. Las llamadas LP de REL-EVAL-RH tienen registros separados con un único presupuesto por fase. El archivo comprimido conserva las firmas de los insumos y la evidencia del replay. La verificación y el diseño para una campaña posterior se describen en el [informe H4.1](../docs/h4_1_rolling_horizon.md).

La evidencia ejecutada se conserva en [results/](results/), con el resumen, los archivos firmados por réplica y trayectoria y la prueba de apertura S4 a 2 y 10 s. Las tablas de beneficios enlazan cada trayectoria con su ledger y sus dos fases por periodo.
