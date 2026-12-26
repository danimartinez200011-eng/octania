# Auditoría forense · Oraculitro

Datos: 2026-09-16 a 2026-12-15 (91 días).
Prueba: últimos días fuera de muestra, con margen igual al plazo entre
entrenamiento y prueba. No hay solapamiento de objetivos.

**Cómo leerlo:** «±2 c» es el porcentaje de previsiones que caen a menos de
2 céntimos del precio real. «Zona» aísla la corrección de la estación usando
el cambio realizado de su comunidad; no es una previsión end-to-end.

## Gasolina 95

| Plazo | Método | MAE | RMSE | Sesgo | ±1 c | ±2 c | Cobertura banda | Pruebas |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 d | naive | 0.0058 € | 0.0149 € | +0.0047 € | 85.9 % | 93.6 % | — | 252270 |
| 1 d | zona | 0.0073 € | 0.0138 € | -0.0001 € | 80.5 % | 94.1 % | — | 252270 |
| 1 d | estacion | 0.0073 € | 0.0138 € | -0.0001 € | 80.5 % | 94.1 % | 95.4 % | 252270 |

**Gasolina 95 a 1 días · peores comunidades por ±2 c:** Navarra 92.9 %, Comunitat Valenciana 93.2 %, Región de Murcia 93.3 %, Aragón 93.4 %, Canarias 93.7 %, Castilla-La Mancha 93.9 %, Andalucía 94.1 %, Cantabria 94.1 %.
**Por segmento:** Abanderada 95.6 %, Cooperativa 92.4 %, Hipermercado 89.8 %, Independiente 92.3 %, Low-cost 92.5 %.
**Por volatilidad:** baja 94.6 %, media 94.2 %, alta 93.6 %.
**Tipos de fallo:** inercia 5906, dirección 11235, valor atípico 4608, plano 170744.

| 2 d | naive | 0.0108 € | 0.0216 € | +0.0094 € | 70.2 % | 85.6 % | — | 252079 |
| 2 d | zona | 0.0111 € | 0.0185 € | -0.0002 € | 64.0 % | 86.8 % | — | 252079 |
| 2 d | estacion | 0.0111 € | 0.0180 € | -0.0001 € | 62.2 % | 87.1 % | 96.4 % | 252079 |

**Gasolina 95 a 2 días · peores comunidades por ±2 c:** Aragón 84.8 %, Extremadura 84.8 %, Comunitat Valenciana 85.1 %, Cataluña 85.7 %, Región de Murcia 86.1 %, Cantabria 86.3 %, Castilla-La Mancha 86.3 %, Navarra 86.3 %.
**Por segmento:** Abanderada 90.3 %, Cooperativa 80.6 %, Hipermercado 80.2 %, Independiente 82.2 %, Low-cost 85.5 %.
**Por volatilidad:** baja 87.8 %, media 88.3 %, alta 85.1 %.
**Tipos de fallo:** inercia 6034, dirección 12870, valor atípico 10177, plano 127233.

| 3 d | naive | 0.0158 € | 0.0273 € | +0.0142 € | 57.2 % | 75.1 % | — | 251942 |
| 3 d | zona | 0.0137 € | 0.0217 € | -0.0002 € | 55.1 % | 80.2 % | — | 251942 |
| 3 d | estacion | 0.0136 € | 0.0210 € | +0.0002 € | 51.4 % | 80.8 % | 96.5 % | 251942 |

**Gasolina 95 a 3 días · peores comunidades por ±2 c:** Aragón 76.5 %, Extremadura 77.4 %, Región de Murcia 78.2 %, Comunitat Valenciana 78.5 %, Cataluña 78.8 %, Castilla-La Mancha 79.9 %, Andalucía 80.2 %, Navarra 80.4 %.
**Por segmento:** Abanderada 86.0 %, Cooperativa 70.9 %, Hipermercado 71.0 %, Independiente 73.2 %, Low-cost 77.0 %.
**Por volatilidad:** baja 81.8 %, media 82.7 %, alta 77.0 %.
**Tipos de fallo:** inercia 5376, dirección 13269, valor atípico 17172, plano 98774.

| 7 d | naive | 0.0368 € | 0.0496 € | +0.0352 € | 24.8 % | 40.7 % | — | 229606 |
| 7 d | zona | 0.0190 € | 0.0294 € | -0.0003 € | 40.5 % | 67.6 % | — | 229606 |
| 7 d | estacion | 0.0187 € | 0.0290 € | -0.0003 € | 41.7 % | 68.3 % | 96.3 % | 229606 |

**Gasolina 95 a 7 días · peores comunidades por ±2 c:** Región de Murcia 61.6 %, Extremadura 64.3 %, Comunitat Valenciana 64.9 %, Navarra 65.2 %, Cataluña 66.2 %, Castilla y León 67.3 %, Andalucía 67.5 %, Cantabria 68.0 %.
**Por segmento:** Abanderada 78.4 %, Cooperativa 52.7 %, Hipermercado 52.9 %, Independiente 53.6 %, Low-cost 59.4 %.
**Por volatilidad:** baja 65.1 %, media 77.2 %, alta 63.0 %.
**Tipos de fallo:** inercia 0, dirección 8181, valor atípico 72685, plano 37855.

| 14 d | naive | 0.0823 € | 0.0954 € | +0.0813 € | 6.0 % | 9.4 % | — | 207147 |
| 14 d | zona | 0.0256 € | 0.0384 € | -0.0002 € | 34.1 % | 56.0 % | — | 207147 |
| 14 d | estacion | 0.0253 € | 0.0379 € | -0.0002 € | 34.4 % | 56.4 % | 92.8 % | 207147 |

**Gasolina 95 a 14 días · peores comunidades por ±2 c:** Cataluña 50.1 %, Región de Murcia 50.8 %, Comunitat Valenciana 50.9 %, Cantabria 52.6 %, Extremadura 53.4 %, La Rioja 55.0 %, Castilla-La Mancha 56.4 %, Andalucía 56.7 %.
**Por segmento:** Abanderada 68.2 %, Cooperativa 37.6 %, Hipermercado 46.1 %, Independiente 40.5 %, Low-cost 40.1 %.
**Por volatilidad:** baja 52.3 %, media 67.5 %, alta 48.5 %.
**Tipos de fallo:** inercia 0, dirección 3800, valor atípico 154199, plano 8388.


## Diésel A

| Plazo | Método | MAE | RMSE | Sesgo | ±1 c | ±2 c | Cobertura banda | Pruebas |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 d | naive | 0.0074 € | 0.0169 € | +0.0065 € | 81.0 % | 90.0 % | — | 260347 |
| 1 d | zona | 0.0092 € | 0.0151 € | -0.0001 € | 73.8 % | 91.6 % | — | 260347 |
| 1 d | estacion | 0.0088 € | 0.0148 € | +0.0004 € | 74.0 % | 91.8 % | 88.8 % | 260347 |

**Diésel A a 1 días · peores comunidades por ±2 c:** La Rioja 89.4 %, Navarra 90.1 %, Cataluña 90.2 %, Aragón 90.5 %, Illes Balears 90.9 %, Comunitat Valenciana 91.4 %, Castilla-La Mancha 91.5 %, Extremadura 91.6 %.
**Por segmento:** Abanderada 93.1 %, Cooperativa 90.0 %, Hipermercado 86.4 %, Independiente 90.0 %, Low-cost 91.7 %.
**Por volatilidad:** baja 88.8 %, media 94.1 %, alta 92.3 %.
**Tipos de fallo:** inercia 5645, dirección 9709, valor atípico 7000, plano 166362.

| 2 d | naive | 0.0137 € | 0.0242 € | +0.0126 € | 62.1 % | 78.5 % | — | 260147 |
| 2 d | zona | 0.0136 € | 0.0197 € | -0.0001 € | 49.6 % | 82.1 % | — | 260147 |
| 2 d | estacion | 0.0134 € | 0.0196 € | -0.0001 € | 50.7 % | 82.6 % | 89.4 % | 260147 |

**Diésel A a 2 días · peores comunidades por ±2 c:** Illes Balears 75.7 %, Navarra 75.9 %, Cataluña 79.4 %, Extremadura 79.7 %, Comunitat Valenciana 80.3 %, Aragón 80.4 %, Región de Murcia 81.2 %, Castilla-La Mancha 82.1 %.
**Por segmento:** Abanderada 85.3 %, Cooperativa 76.0 %, Hipermercado 74.9 %, Independiente 78.3 %, Low-cost 83.3 %.
**Por volatilidad:** baja 77.9 %, media 86.6 %, alta 82.7 %.
**Tipos de fallo:** inercia 1328, dirección 10403, valor atípico 15453, plano 121053.

| 3 d | naive | 0.0197 € | 0.0303 € | +0.0185 € | 47.7 % | 64.9 % | — | 259999 |
| 3 d | zona | 0.0161 € | 0.0225 € | -0.0002 € | 39.9 % | 73.2 % | — | 259999 |
| 3 d | estacion | 0.0151 € | 0.0216 € | +0.0017 € | 45.0 % | 75.5 % | 89.7 % | 259999 |

**Diésel A a 3 días · peores comunidades por ±2 c:** Navarra 68.9 %, Illes Balears 69.6 %, Cataluña 70.3 %, Aragón 71.2 %, Extremadura 71.6 %, Comunitat Valenciana 72.3 %, Región de Murcia 75.1 %, Castilla-La Mancha 75.2 %.
**Por segmento:** Abanderada 81.7 %, Cooperativa 62.0 %, Hipermercado 61.6 %, Independiente 67.7 %, Low-cost 71.2 %.
**Por volatilidad:** baja 65.7 %, media 81.4 %, alta 79.2 %.
**Tipos de fallo:** inercia 1965, dirección 8851, valor atípico 26223, plano 90738.

| 7 d | naive | 0.0436 € | 0.0534 € | +0.0429 € | 17.5 % | 26.2 % | — | 236939 |
| 7 d | zona | 0.0200 € | 0.0282 € | -0.0003 € | 38.3 % | 61.2 % | — | 236939 |
| 7 d | estacion | 0.0194 € | 0.0271 € | +0.0042 € | 37.0 % | 64.1 % | 90.2 % | 236939 |

**Diésel A a 7 días · peores comunidades por ±2 c:** Navarra 58.6 %, Extremadura 59.1 %, Cataluña 59.2 %, Aragón 61.2 %, Comunitat Valenciana 62.5 %, Castilla-La Mancha 63.0 %, Andalucía 63.1 %, Región de Murcia 63.3 %.
**Por segmento:** Abanderada 74.0 %, Cooperativa 45.1 %, Hipermercado 54.4 %, Independiente 52.1 %, Low-cost 51.7 %.
**Por volatilidad:** baja 56.1 %, media 68.5 %, alta 68.8 %.
**Tipos de fallo:** inercia 268, dirección 3668, valor atípico 98307, plano 30310.

| 14 d | naive | 0.0872 € | 0.0951 € | +0.0871 € | 3.7 % | 5.3 % | — | 213747 |
| 14 d | zona | 0.0234 € | 0.0332 € | -0.0001 € | 34.0 % | 57.9 % | — | 213747 |
| 14 d | estacion | 0.0232 € | 0.0329 € | -0.0001 € | 34.5 % | 58.4 % | 87.0 % | 213747 |

**Diésel A a 14 días · peores comunidades por ±2 c:** Extremadura 53.4 %, Aragón 53.9 %, Navarra 55.2 %, Cataluña 55.5 %, Comunitat Valenciana 56.6 %, Castilla-La Mancha 56.7 %, Castilla y León 57.4 %, Canarias 58.0 %.
**Por segmento:** Abanderada 69.3 %, Cooperativa 39.9 %, Hipermercado 42.8 %, Independiente 45.7 %, Low-cost 43.7 %.
**Por volatilidad:** baja 51.0 %, media 62.7 %, alta 61.1 %.
**Tipos de fallo:** inercia 0, dirección 958, valor atípico 185601, plano 5922.


## Conclusión honesta

El acierto a ±2 céntimos se mantiene alto a 1–2 días y baja mucho a 7 y 14 días.
No se puede afirmar un 85 % único para todos los plazos con estos datos: la tabla
de arriba muestra el número real de cada plazo. Para llegar al 85 % en 7–14 días
haría falta más historia y fuentes de coste mayorista (refinados ARA), no cambiar
la cifra a mano.
