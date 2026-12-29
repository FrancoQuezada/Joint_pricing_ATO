# Piloto H4.1 de horizonte fijo

Los tres métodos usan **900 s por fase** de decisión en la configuración base. La opción `--phase-seconds 1800` aplica el nivel ampliado a los tres métodos y a todas las celdas seleccionadas. Cada periodo tiene un reloj para predecisión y otro para posdecisión. Los dos LP de REL-EVAL-RH comparten el reloj de su fase.

Desde la raíz, en Linux con CPLEX y DOcplex disponibles:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -p test_h41_fixed_rh.py -v
python3 rh_h41/run_pilot.py --workers 4
python3 rh_h41/run_pilot.py --workers 4 --phase-seconds 1800
```

Cada ejecución del piloto resuelve las cinco celdas explícitas de [la configuración](../configs/h4_1_pilot.json). `--cell ID` limita la ejecución a una celda y se puede repetir. Por ejemplo, para medir una sola predecisión S4 con H=8 y B=256 en el nivel base:

```bash
python3 rh_h41/probe_window.py --phase-seconds 900
```

Los resultados nuevos se guardan por defecto en `output/900s/` y `output/1800s/`. `--root RUTA` cambia la salida local del piloto. Las versiones y hashes forman parte de la firma de cada corrida. Repetir el mismo comando recupera los trabajos completos. Cada trabajador procesa los tres métodos de una trayectoria secuencialmente con CPLEX de un hilo.

El resumen por presupuesto está en `summary.json`. Los archivos firmados por réplica y trayectoria conservan semillas, hashes de árboles, precios, compras, ventas, demanda, inventarios, pipeline, costos, balances, tiempos, respaldos y los certificados de cada llamada.

La evidencia en [results/](results/) corresponde al diagnóstico histórico de 2 y 10 s con el código de `a6a8780`. La metodología, la validación y la estimación actualizada se describen en el [informe H4.1](../docs/h4_1_rolling_horizon.md).
