# c2: campaña H4 OFICIAL, relanzada con el arreglo C.6

Única fuente de resultados H4 para el paper. c1 y el piloto son históricos.

| Campo | Valor |
|---|---|
| Id en `campanas.py` | `c2` |
| Datos crudos | `campaign/h4-c2-e471a64/` (antes `campaign/production-v2/`). Fuera de Git, solo lectura, 6,2 GB |
| Código | commit `e471a64fc2724d6b955f2f20906d61c9b4755dad`: tolerancia de inventario C.6 en las reglas SD |
| Identidad de código (IS, validación y OOS) | `ad3226aabf7b50cbcf3abea3a6e5acba7afbb3ab09f350a21e4f5df109c7fb19`, igual en las 200 instancias |
| Entradas | `configs/h4_campaign.json`, `base_commit` `c1bba71`. Los `config.json` son idénticos byte a byte a los de c1 |
| Ejecución | 2026-12-23 16:23 a 2026-12-24 21:47 UTC. 12 workers, CPLEX 22.1.1.0 con 1 hilo, Python 3.10.12, DOcplex 2.31.254. i7-1260P con 31 GiB |
| Estado | **Completa:** 200 de 200 instancias con código de salida 0, 2400 de 2400 registros IS, 240 de 240 archivos OOS; 1.961 registros de políticas OOS disponibles y 199 no disponibles, sin abortos |

## Comandos históricos de ejecución y reproducción (no relanzar para consultar resultados)

```bash
python3 campaign/generate_instances.py --root campaign/production-v2
nohup python3 -W ignore campaign/run_campaign.py --root campaign/production-v2 --workers 12 \
  > campaign/production-v2/launch.log 2>&1 &
PYTHONPATH=src:campaign:examples python3 campaign/consolidate_results.py \
  --root campaign/h4-c2-e471a64 --out analisis/c2_relanzada/consolidado
```

La raíz se llamaba `campaign/production-v2` durante la ejecución; se renombró después. Las firmas usan hashes, no rutas, así que el cambio de nombre no las afecta.

## Contenido oficial

| Archivo | Origen |
|---|---|
| `consolidado/` | Salida de `consolidate_results.py`. `trajectories.csv` (73 MB) y `trajectories.json` (162 MB) se comprimieron con `gzip -n -9` por el límite de 100 MB de GitHub |
| `out/00_*`, `out/02_*`, `out/03_*` | Scripts `00`, `02` y `03` con `--campana c2` |
| `out/07_*` | `07_reporte_general.py --campana c2` |
| `REPORTE_GENERAL.md` | Reporte general de resultados (2026-12-29) |
