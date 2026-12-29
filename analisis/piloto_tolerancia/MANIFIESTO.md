# Piloto del arreglo C.6 (tolerancia de inventario)

| Campo | Valor |
|---|---|
| Id en `campanas.py` | `piloto` |
| Datos crudos | `campaign/h4-piloto-tolerancia/` (antes `campaign/pilot-tolerance/`). Fuera de Git, solo lectura, 299 MB |
| Código | Árbol de trabajo con el arreglo C.6, luego guardado como commit `e471a64fc2724d6b955f2f20906d61c9b4755dad` |
| Identidad de código | `ad3226aabf7b50cbcf3abea3a6e5acba7afbb3ab09f350a21e4f5df109c7fb19`. Es la misma que en c2: el código es idéntico |
| Entradas | Las 200 entradas generadas, idénticas a las de c1 y c2. **Solo se ejecutaron 10**, listadas en `pilot_instances.txt` |
| Ejecución | 2026-12-23 11:27 a 14:04 UTC, 10 procesos simultáneos con `--workers 1` |

## Comando de ejecución

```bash
xargs -P 10 -L 1 sh -c 'PYTHONPATH=src python3 -W ignore campaign/run_campaign.py \
  --root campaign/pilot-tolerance --case "$0" --replica "$1" --workers 1' < pilot_instances.txt
```

La raíz se llamaba `campaign/pilot-tolerance` en el momento de la ejecución; se renombró después.

## Uso

Sirve para decidir el relanzamiento: comprueba que el arreglo no cambia resultados y estima tiempos. **No es fuente de resultados.** Sus 10 instancias se repitieron en c2.

## Contenido

| Archivo | Origen |
|---|---|
| `consolidado/` | `consolidate_results.py --root <raíz del piloto> --out .../consolidado` |
| `out/04_impacto_arreglo.json`, `out/04b_entradas_select.json` | Análisis de los **datos de c1** con el código corregido (sello `_fuentes` = c1) |
| `out/05_*` | Piloto frente a c1: reproducibilidad IS y OOS |
| `out/06_*` | Estimación del tiempo de relanzamiento |
| `out/pilot_launch.log` | Salida del lanzamiento |
