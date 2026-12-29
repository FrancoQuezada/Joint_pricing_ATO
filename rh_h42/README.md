# Piloto H4.2 de Rolling Horizon por subárbol

Desde la raíz, con CPLEX y DOcplex locales:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -p test_h42_subtree.py -v
python3 rh_h42/run_pilot.py --workers 6
python3 rh_h42/run_pilot.py --workers 6 --thirty-periods
```

La primera corrida usa una apertura por ambiente en S4. Compara ensamblaje directo ajustado y LP de subárbol en U00 y U11. También ejecuta la reoptimización completa H4.1 en U00. Las tres alternativas comparten la misma solución inicial de predecisión por método y ambiente. La segunda corrida ejecuta una trayectoria de 30 periodos por ambiente y los tres métodos con LP de subárbol. La [configuración](../configs/h4_2_pilot.json) fija H=8, W=1, B=256 antes del shock y 128 hojas después del shock.

La predecisión tiene un presupuesto acumulado de 900 s, ampliable con `--pre-seconds 1800`. La propiedad `lp_seconds` de la configuración controla el LP posdecisión, inicialmente 900 s. Cada llamada usa un hilo CPLEX. El piloto S4 usa un gap MIP relativo del 1 % como criterio de parada de CPLEX. Las pruebas analíticas usan gap cero y exigen óptimos certificados cuando comparan valores óptimos.

La escritura por defecto queda en `output/1p-900s/` o `output/30p-900s/`. `--root` permite escoger otra ruta. Los archivos firmados por ambiente y método permiten reanudar el piloto y contienen el árbol y plan de predecisión, la correspondencia de nodos, precios fijos, decisiones ejecutadas, balances y certificados. El [informe H4.2](../docs/h4_2_rolling_horizon.md) explica el método y resume la evidencia.

La evidencia se archiva en [results/](results/). La apertura incluye los seis archivos firmados y admite replay por firma. El piloto de 30 periodos incluye el resumen y las trazas de ejecución comprimidas. Los archivos con los planes completos de sus 30 ventanas por corrida quedan en la salida local del piloto.

La [campaña de producción H4.2](production/README.md) usa un manifiesto, checkpoints y resultados separados del piloto.
