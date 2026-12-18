# Modelo de gasolineras con árboles (LightGBM)

Entrenado con 366 días de volcados diarios del Ministerio (11.600 estaciones).
Cada variable de un día usa solo datos conocidos hasta ese día. El precio
previsto es la previsión nacional del modelo de 19 años (ancla) más una
corrección propia de la estación. Se excluyen del entrenamiento los días de
saltos fiscales enormes (> 6 céntimos en la media nacional en un día).

La prueba es caminante: últimos 90 días en 3 bloques de 30 días, con hueco
igual al plazo entre entrenamiento y prueba (el modelo se reajusta como en
producción). `exacto` = precio previsto igual al real al milésimo (€/L).
`±1c` y `±2c` = error de 1 o 2 céntimos o menos. `3 clases` = acierta si
baja, se queda igual o sube. `base igual` = decir siempre 'igual'.

## g95e5

| Plazo | MAE | MAE sin cambio | Mejora | Exacto | Exacto sin cambio | ±1 c | ±2 c | 3 clases | Base igual | Base mayoría | Banda |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 d | 0.0060 € | 0.0060 € | -0.2 % | 68.5 % | 69.3 % | 84.8 % | 93.2 % | 73.3 % | 69.3 % | 69.3 % (igual) | 89.7 % |
| 2 d | 0.0114 € | 0.0112 € | -2.1 % | 38.2 % | 53.2 % | 68.3 % | 84.6 % | 62.7 % | 53.2 % | 53.2 % (igual) | 90.6 % |
| 3 d | 0.0153 € | 0.0163 € | +6.2 % | 22.4 % | 41.6 % | 55.4 % | 78.6 % | 61.3 % | 41.6 % | 48.2 % (baja) | 90.7 % |
| 7 d | 0.0286 € | 0.0364 € | +21.5 % | 2.5 % | 19.0 % | 25.5 % | 49.5 % | 73.7 % | 19.0 % | 70.5 % (baja) | 90.1 % |
| 14 d | 0.0566 € | 0.0772 € | +26.6 % | 1.0 % | 6.3 % | 11.7 % | 23.7 % | 89.5 % | 6.3 % | 89.5 % (baja) | 89.9 % |

- **1 d** · acierto/precisión · down: 26.0 % / 66.2 % · stay: 96.1 % / 74.7 % · up: 6.2 % / 30.6 % · top 10 % movimiento: 60.2 % (dir. 78.9 %) · confianza alta (38 % de casos): 92.6 %.
- **2 d** · acierto/precisión · down: 38.4 % / 71.8 % · stay: 85.4 % / 64.5 % · up: 30.3 % / 28.6 % · top 10 % movimiento: 65.1 % (dir. 79.0 %) · confianza alta (12 % de casos): 90.7 %.
- **3 d** · acierto/precisión · down: 58.1 % / 72.4 % · stay: 69.1 % / 60.8 % · up: 44.5 % / 32.3 % · top 10 % movimiento: 69.5 % (dir. 81.8 %) · confianza alta (2 % de casos): 90.3 %.
- **7 d** · acierto/precisión · down: 98.4 % / 75.5 % · stay: 0.1 % / 78.8 % · up: 41.2 % / 53.7 % · top 10 % movimiento: 83.7 % (dir. 93.4 %) · confianza alta (96 % de casos): 74.9 %.
- **14 d** · acierto/precisión · down: 100.0 % / 89.5 % · stay: 0.0 % / 69.2 % · up: 0.4 % / 53.0 % · top 10 % movimiento: 94.8 % (dir. 96.7 %) · confianza alta (98 % de casos): 89.9 %.

## gasoleo-a

| Plazo | MAE | MAE sin cambio | Mejora | Exacto | Exacto sin cambio | ±1 c | ±2 c | 3 clases | Base igual | Base mayoría | Banda |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 d | 0.0060 € | 0.0057 € | -4.4 % | 64.1 % | 68.3 % | 84.1 % | 93.0 % | 72.2 % | 68.3 % | 68.3 % (igual) | 91.1 % |
| 2 d | 0.0119 € | 0.0105 € | -13.4 % | 39.4 % | 52.5 % | 64.1 % | 82.4 % | 61.0 % | 52.5 % | 52.5 % (igual) | 90.0 % |
| 3 d | 0.0155 € | 0.0148 € | -4.6 % | 25.0 % | 41.6 % | 53.5 % | 75.0 % | 56.2 % | 41.6 % | 45.5 % (baja) | 90.7 % |
| 7 d | 0.0268 € | 0.0302 € | +11.3 % | 7.4 % | 21.4 % | 28.0 % | 48.8 % | 59.9 % | 21.4 % | 63.2 % (baja) | 89.9 % |
| 14 d | 0.0498 € | 0.0549 € | +9.2 % | 2.1 % | 10.1 % | 11.8 % | 22.9 % | 66.8 % | 10.1 % | 74.7 % (baja) | 90.0 % |

- **1 d** · acierto/precisión · down: 30.2 % / 60.1 % · stay: 94.1 % / 75.3 % · up: 10.0 % / 29.1 % · top 10 % movimiento: 55.8 % (dir. 72.7 %) · confianza alta (34 % de casos): 93.6 %.
- **2 d** · acierto/precisión · down: 36.4 % / 67.3 % · stay: 82.7 % / 66.9 % · up: 38.6 % / 27.9 % · top 10 % movimiento: 58.2 % (dir. 66.6 %) · confianza alta (13 % de casos): 89.6 %.
- **3 d** · acierto/precisión · down: 40.4 % / 76.5 % · stay: 73.0 % / 60.5 % · up: 57.9 % / 28.8 % · top 10 % movimiento: 52.5 % (dir. 61.0 %) · confianza alta (5 % de casos): 67.0 %.
- **7 d** · acierto/precisión · down: 86.1 % / 68.0 % · stay: 0.9 % / 67.0 % · up: 34.3 % / 26.9 % · top 10 % movimiento: 54.2 % (dir. 63.8 %) · confianza alta (78 % de casos): 67.2 %.
- **14 d** · acierto/precisión · down: 84.3 % / 77.1 % · stay: 0.0 % / 100.0 % · up: 25.3 % / 21.0 % · top 10 % movimiento: 89.0 % (dir. 90.6 %) · confianza alta (91 % de casos): 68.6 %.

## Regla de honestidad

Estos números son los medidos. `Exacto` se compara con `Exacto sin cambio`
(suponer que el precio de hoy sigue igual, que ya acierta ~69 % a 1 día).
El precio exacto de una gasolinera depende de decisiones empresariales y
de impuestos que no se pueden saber con antelación.

- **1, 2 y 3 días**: el precio exacto no supera a suponer que no cambia (gasolina 68.5 % frente a 69.3 % a 1 día; 38.2 % frente a 53.2 % a 2 días; 22.4 % frente a 41.6 % a 3 días; diésel 64.1 % frente a 68.3 % a 1 día; 39.4 % frente a 52.5 % a 2 días; 25.0 % frente a 41.6 % a 3 días). La utilidad está en las probabilidades de baja/igual/sube: en esos plazos el clasificador gana a la clase mayoritaria (gasolina 73.3 % frente a 69.3 % a 1 día, 62.7 % frente a 53.2 % a 2 días, 61.3 % frente a 48.2 % a 3 días; diésel 72.2 % frente a 68.3 %, 61.0 % frente a 52.5 % y 56.2 % frente a 45.5 %). En diésel a 2-3 días el error medio también es algo peor que el de suponer que no cambia: no se recomienda para el número exacto.
- **7 y 14 días**: el error medio (MAE) mejora a suponer que no cambia en gasolina (+21.5 % y +26.6 %) y en diésel (+11.3 % y +9.2 %). En 3 clases el clasificador queda por debajo de decir siempre la clase mayoritaria (baja) en diésel 7 días (59.9 % frente a 63.2 %) y 14 días (66.8 % frente a 74.7 %). En esos plazos la probabilidad útil es la de bajada, no el acierto de las tres clases.
- **Banda**: la cobertura medida dejando un pliegue fuera va del 89.7 % al 91.1 % según carburante y plazo.
- **Confianza alta**: se mide en el propio tramo de prueba. A 1 día acierta el 92.6 % en gasolina, pero solo cubre el 38.3 % de los casos.
- `3 clases` se compara también con `Base igual` (decir siempre igual) y
  con `Base mayoría` (predecir siempre la clase más frecuente del tramo de
  prueba; sirve para no engañarse cuando una clase domina por la tendencia).
- No se publica ninguna cifra que no salga de esta validación fuera de
  muestra.
