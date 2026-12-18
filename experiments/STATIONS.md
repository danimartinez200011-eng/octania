# Previsión por gasolinera · medida con datos reales

Cada día el Ministerio publica los precios de las ~11.500 estaciones a las 23:59.
Descargamos esos volcados y comparamos tres previsiones:

1. **Sin cambio**: el precio de hoy.
2. **Zona**: el precio de hoy más el cambio de su comunidad autónoma.
3. **Estación**: lo anterior más la corrección propia de esa estación, sacada de su
   hueco con la provincia, su comunidad, sus vecinas y las low-cost cercanas, su
   último cambio, los días sin tocar el precio, su volatilidad y su marca.

El modelo se ajusta con días anteriores y se prueba con los últimos días.
Hay un hueco igual al plazo entre entrenamiento y prueba: ninguna fila de
entrenamiento tiene su objetivo dentro del tramo de prueba.

Días usados: 2026-09-16 a 2026-12-15 (91 días).

**Aviso de método:** la columna Zona usa el cambio realizado de la comunidad
como referencia para aislar la corrección de la estación. No es una previsión
end-to-end. La auditoría de `scripts/audit.py` mide el conjunto completo.

## g95e5

| Plazo | Modelo | MAE sin cambio | MAE zona | MAE estación | Acierto ±2c sin cambio | Acierto ±2c estación | Sesgo | Corrección propia | Pruebas |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 d | ridge λ=10 | 0.0058 € | 0.0073 € | 0.0073 € | 93.6 % | 94.1 % | -0.0001 € | 97 % | 252270 |
| 2 d | ridge λ=10 | 0.0108 € | 0.0111 € | 0.0111 € | 85.6 % | 87.1 % | -0.0001 € | 98 % | 252079 |
| 3 d | ridge λ=10 | 0.0158 € | 0.0137 € | 0.0136 € | 75.1 % | 80.8 % | +0.0002 € | 98 % | 251942 |
| 7 d | ridge λ=10 | 0.0368 € | 0.0190 € | 0.0187 € | 40.7 % | 68.3 % | -0.0003 € | 97 % | 229606 |
| 14 d | ridge λ=10 | 0.0823 € | 0.0256 € | 0.0253 € | 9.4 % | 56.4 % | -0.0002 € | 96 % | 207147 |

## gasoleo-a

| Plazo | Modelo | MAE sin cambio | MAE zona | MAE estación | Acierto ±2c sin cambio | Acierto ±2c estación | Sesgo | Corrección propia | Pruebas |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 d | ridge λ=0.01 | 0.0074 € | 0.0092 € | 0.0088 € | 90.0 % | 91.8 % | +0.0004 € | 96 % | 260347 |
| 2 d | ridge λ=0.01 | 0.0137 € | 0.0136 € | 0.0134 € | 78.5 % | 82.6 % | -0.0001 € | 98 % | 260147 |
| 3 d | ridge λ=0.01 | 0.0197 € | 0.0161 € | 0.0151 € | 64.9 % | 75.5 % | +0.0017 € | 98 % | 259999 |
| 7 d | ridge λ=10 | 0.0436 € | 0.0200 € | 0.0194 € | 26.2 % | 64.1 % | +0.0042 € | 99 % | 236939 |
| 14 d | ridge λ=10 | 0.0872 € | 0.0234 € | 0.0232 € | 5.3 % | 58.4 % | -0.0001 € | 98 % | 213747 |

Error en euros por litro (MAE). Cuanto más bajo, mejor.
Entrenamiento ejecutado en 24.4 s.
