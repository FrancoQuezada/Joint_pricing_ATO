# H4.2 — Campaña de producción

Resultados completos disponibles: 180/180. H=8, N=30, presupuestos 900 s predecisión y 900 s posdecisión. La unidad estadística es la trayectoria.

## Beneficios, servicio y esfuerzo

| Ambiente | B | Método | n | Beneficio/periodo | Beneficio total | Fill rate | Perdidas | Tiempo, s |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| U00 | 128 | MS-RH | 10 | 411.24 | 12337.29 | 0.37 | 1509.57 | 139.84 |
| U00 | 128 | REL-EVAL-RH | 10 | 406.16 | 12184.80 | 0.48 | 963.26 | 251.57 |
| U00 | 128 | TS-RH | 10 | 412.82 | 12384.74 | 0.36 | 1547.98 | 346.25 |
| U00 | 256 | MS-RH | 10 | 410.32 | 12309.47 | 0.37 | 1501.31 | 221.49 |
| U00 | 256 | REL-EVAL-RH | 10 | 405.99 | 12179.80 | 0.52 | 804.82 | 368.84 |
| U00 | 256 | TS-RH | 10 | 411.97 | 12359.11 | 0.36 | 1552.77 | 522.00 |
| U00 | 512 | MS-RH | 10 | 430.08 | 12902.51 | 0.38 | 1480.00 | 551.57 |
| U00 | 512 | REL-EVAL-RH | 10 | 427.14 | 12814.14 | 0.36 | 1596.83 | 810.13 |
| U00 | 512 | TS-RH | 10 | 430.90 | 12927.14 | 0.36 | 1592.51 | 2453.03 |
| U11 | 128 | MS-RH | 10 | 357.18 | 10715.33 | 0.38 | 1437.79 | 199.27 |
| U11 | 128 | REL-EVAL-RH | 10 | 352.96 | 10588.69 | 0.39 | 1332.34 | 288.42 |
| U11 | 128 | TS-RH | 10 | 364.46 | 10933.81 | 0.36 | 1472.03 | 313.33 |
| U11 | 256 | MS-RH | 10 | 356.02 | 10680.73 | 0.39 | 1359.26 | 277.19 |
| U11 | 256 | REL-EVAL-RH | 10 | 350.92 | 10527.51 | 0.42 | 1177.57 | 365.91 |
| U11 | 256 | TS-RH | 10 | 364.10 | 10922.88 | 0.36 | 1473.58 | 475.96 |
| U11 | 512 | MS-RH | 10 | 388.50 | 11654.90 | 0.42 | 1215.37 | 662.94 |
| U11 | 512 | REL-EVAL-RH | 10 | 386.46 | 11593.79 | 0.36 | 1522.24 | 564.72 |
| U11 | 512 | TS-RH | 10 | 387.09 | 11612.73 | 0.34 | 1559.99 | 2020.75 |

## Contrastes de beneficio pareados

| Ambiente | B | Contraste | Pares | Media | Mediana | DE | IC 95 % | Dif. % | V/D/E |
|---|---:|---|---:|---:|---:|---:|---|---:|---|
| U00 | 128 | MS-RH − TS-RH | 10 | -1.58 | -1.10 | 10.23 | [-8.90, 5.73] | -0.41 | 5/5/0 |
| U00 | 128 | REL-EVAL-RH − MS-RH | 10 | -5.08 | -5.94 | 7.44 | [-10.40, 0.24] | -1.20 | 4/6/0 |
| U00 | 128 | REL-EVAL-RH − TS-RH | 10 | -6.66 | -6.40 | 9.40 | [-13.39, 0.06] | -1.63 | 3/7/0 |
| U00 | 256 | MS-RH − TS-RH | 10 | -1.65 | -3.56 | 7.40 | [-6.95, 3.64] | -0.44 | 4/6/0 |
| U00 | 256 | REL-EVAL-RH − MS-RH | 10 | -4.32 | -3.67 | 6.34 | [-8.86, 0.21] | -1.03 | 2/8/0 |
| U00 | 256 | REL-EVAL-RH − TS-RH | 10 | -5.98 | -7.28 | 7.74 | [-11.52, -0.44] | -1.48 | 3/7/0 |
| U00 | 512 | MS-RH − TS-RH | 10 | -0.82 | -2.18 | 8.38 | [-6.82, 5.17] | -0.21 | 4/6/0 |
| U00 | 512 | REL-EVAL-RH − MS-RH | 10 | -2.95 | -3.11 | 4.92 | [-6.46, 0.57] | -0.68 | 3/7/0 |
| U00 | 512 | REL-EVAL-RH − TS-RH | 10 | -3.77 | -3.36 | 6.57 | [-8.47, 0.94] | -0.90 | 3/7/0 |
| U11 | 128 | MS-RH − TS-RH | 10 | -7.28 | -7.44 | 17.27 | [-19.64, 5.07] | -2.23 | 3/7/0 |
| U11 | 128 | REL-EVAL-RH − MS-RH | 10 | -4.22 | -5.04 | 10.97 | [-12.07, 3.63] | -1.01 | 1/9/0 |
| U11 | 128 | REL-EVAL-RH − TS-RH | 10 | -11.50 | -12.13 | 20.26 | [-25.99, 2.99] | -3.20 | 1/9/0 |
| U11 | 256 | MS-RH − TS-RH | 10 | -8.07 | -6.64 | 12.80 | [-17.23, 1.08] | -2.42 | 1/9/0 |
| U11 | 256 | REL-EVAL-RH − MS-RH | 10 | -5.11 | -6.59 | 7.22 | [-10.27, 0.06] | -1.36 | 3/7/0 |
| U11 | 256 | REL-EVAL-RH − TS-RH | 10 | -13.18 | -10.20 | 11.63 | [-21.50, -4.86] | -3.75 | 0/10/0 |
| U11 | 512 | MS-RH − TS-RH | 10 | 1.41 | 2.88 | 11.95 | [-7.14, 9.95] | 0.32 | 6/4/0 |
| U11 | 512 | REL-EVAL-RH − MS-RH | 10 | -2.04 | 1.72 | 9.93 | [-9.14, 5.07] | -0.51 | 6/4/0 |
| U11 | 512 | REL-EVAL-RH − TS-RH | 10 | -0.63 | 1.05 | 11.22 | [-8.65, 7.39] | -0.23 | 6/4/0 |

## Efectos de B, ambiente y costo de REL-EVAL

Los archivos de análisis incluyen diferencias por trayectoria, intervalos y tamaños pareados para las transiciones entre tamaños, U11 frente a U00 y el ahorro computacional MS menos REL-EVAL. Los porcentajes se promedian sobre los pares con denominador distinto de cero. El ahorro relativo usa el tiempo MS como base. Los otros contrastes usan el valor absoluto de la política o condición de referencia.

## Actividad de CPLEX y efectos temporales

Los gaps nativos del MILP y los gaps certificados de REL-EVAL figuran por separado. Las ventanas económicas inicial y final usan 5 periodos por extremo. Los backups se contabilizan en el beneficio realizado. El inventario y los pedidos finales se reportan con sus cantidades y fechas.

## Proyección de capacidad

Proyección desde el piloto H4.2 para 12 procesos. Los tres escenarios son supuestos de escalamiento y no son intervalos estadísticos.

| Escenario | Horas-proceso | Horas de reloj ideales |
|---|---:|---:|
| optimistic | 9.93 | 0.83 |
| central | 14.47 | 1.21 |
| conservative | 27.84 | 2.32 |
| Nominal por límites | 2700.00 | 225.00 |

## Artefactos

- [Contrastes detallados](paired_contrasts.csv)
- [Trayectorias completas](trajectories.csv)
- [Estado e incidencias](status.csv)
- [Evidencia CPLEX por llamada](solves.csv)
- [Desglose de duración](duration_estimate.csv)
- [Figuras](figures/)
