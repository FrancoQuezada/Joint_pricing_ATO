# Análisis de las campañas H4

Cada campaña tiene su raíz de datos crudos, su carpeta de análisis y una identidad de código propia. Las carpetas no comparten archivos. Los scripts no tienen una campaña por defecto.

| Id | Campaña | Datos crudos (fuera de Git, solo lectura) | Análisis | Código |
|---|---|---|---|---|
| `c1` | H4 original. 175 de 200 instancias abortadas | `campaign/h4-c1-ce51d79/` | [`c1_original/`](c1_original/MANIFIESTO.md) | `ce51d79` |
| `piloto` | Piloto del arreglo C.6: 10 instancias | `campaign/h4-piloto-tolerancia/` | [`piloto_tolerancia/`](piloto_tolerancia/MANIFIESTO.md) | `e471a64` |
| `c2` | H4 relanzada con el arreglo C.6. 200 de 200 completas | `campaign/h4-c2-e471a64/` | [`c2_relanzada/`](c2_relanzada/MANIFIESTO.md) | `e471a64` |

**Los resultados de c1 y c2 no se combinan.** c1 está incompleta y se ejecutó con otro código. Sirve como evidencia del fallo y como control de reproducibilidad, no como fuente de resultados.

## Cómo se garantiza la separación

1. **Registro único.** [`campanas.py`](campanas.py) asocia cada id con su raíz de datos, su carpeta, su commit y el hash de identidad de código. Ese hash es el SHA-256 del campo `identity` de `state/<fase>-all.json`, sin la clave `input`, que es propia de cada instancia.
2. **Argumento obligatorio.** Los scripts de una sola campaña exigen `--campana c1|c2|piloto`; sin él se detienen. Los scripts 04 a 06 comparan campañas concretas y las nombran explícitamente en su código.
3. **Verificación de identidad.** Antes de calcular, `abrir()` comprueba que todos los estados de fase de la raíz tengan la identidad registrada. Si una raíz no corresponde a su campaña, el script se detiene.
4. **Sello en cada salida JSON.** Cada JSON lleva `_campana` (id, raíz, commit e identidad). Si el script leyó otras campañas, lleva además `_fuentes`.
5. **Datos crudos protegidos.** Las raíces están en solo lectura (`chmod -R a-w`); para volver a escribir en ellas, `chmod -R u+w <raíz>`. Además, la raíz por defecto de las herramientas de campaña (`campaign/production`) ya no existe: un comando lanzado sin `--root` crea una carpeta nueva en vez de escribir en una campaña existente.

## Scripts

Se ejecutan desde la raíz del repositorio.

| Script | Campaña | Qué hace |
|---|---|---|
| `00_inventario.py --campana X` | cualquiera | Corridas esperadas frente a encontradas, estados y tiempos |
| `01_fallos_is.py --campana X` | c1 (en c2 no hay fallos) | Diagnóstico de los fallos IS. Requiere `PYTHONPATH=src:campaign:examples` |
| `02_validacion_is.py --campana X` | cualquiera | Chequeos de cotas, gaps, tiempos y consistencia SD |
| `03_anomalias_is.py --campana X` | cualquiera | Igualdades entre métodos, candidatos SD y estados por sistema |
| `04_impacto_arreglo.py` | datos de c1, salida en el piloto | Valores de inventario en [−tol, 0) en los artefactos de c1 |
| `04b_entradas_select.py` | datos de c1, salida en el piloto | Entradas efectivas a `select` del código original |
| `05_piloto_vs_produccion.py` | c1 frente al piloto | Reproducibilidad IS y OOS con el arreglo |
| `06_estimacion_tiempos.py` | c1 y piloto | Estimación del tiempo para relanzar |
| `07_reporte_general.py --campana X` | campaña completa (c2) | Resultados IS y OOS, contrastes, ranking y tiempos |

Para consolidar una campaña, sin escribir en sus datos:

```bash
PYTHONPATH=src:campaign:examples python3 campaign/consolidate_results.py \
    --root <raíz de datos> --out <carpeta de análisis>/consolidado
```

Las tablas consolidadas de más de 50 MB se guardan comprimidas (`.csv.gz`, `.json.gz`) para respetar el límite de GitHub. `Campana.tabla()` lee los dos formatos.
