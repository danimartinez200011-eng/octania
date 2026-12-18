# Análisis del modelo de gasolineras (notas de trabajo)

Estas notas recogen lo que se midió antes de elegir el modelo nuevo y por qué se
eligió. Los resultados finales, por plazo y carburante, están en `experiments/GBM.md`
y en `data/gbm_metrics.json`.

## 1. Datos disponibles

- 366 volcados diarios del Ministerio (MITECO), del 2025-12-16 al 2026-12-16.
- 11.633 estaciones en la caché `data/station_cache.npz` (gasolina 95 y diésel A).
- Cobertura: 10.733 estaciones con gasolina el primer día y 10.995 el último;
  11.089 y 11.342 con diésel. Huecos: 6,6 % en gasolina 95 y 3,5 % en diésel A.
- Precio medio nacional: gasolina 95 de 1,455 a 1,437 €/L; diésel A de 1,407 a
  1,622 €/L en el año.
- Saltos diarios grandes en la media nacional (más de 4 céntimos):
  - Gasolina 95: 2026-03-22 (−18,9 c), 2026-07-01 (+8,6 c), 2026-09-01 (+4,2 c),
    2026-10-01 (−10,9 c).
  - Diésel A: subida de 4-6 c/día entre el 4 y el 9 de marzo, 2026-03-22 (−15,6 c),
    2026-07-01 (+4,3 c), 2026-09-01 (−7,9 c).
- Se excluyen del entrenamiento los orígenes cuyo objetivo cruza un salto diario
  mayor de 6 céntimos en la media nacional. Son cambios fiscales o de mercado que
  ningún modelo puede anticipar con los datos de ayer.

## 2. Qué se probó

- **Ancla nacional** (`app/zone_anchor.py`): previsión caminante del modelo
  nacional de 19 años, extendida con los volcados recientes (medias reales hasta
  el 2026-12-16). Error medio del ancla: 0,00345 €/L a 1 día y 0,0496 €/L a 14 días
  en gasolina; 0,00418 €/L y 0,0550 €/L en diésel.
- **162 variables por estación y día** (`app/station_features.py`), todas calculadas
  solo con datos hasta ese día (comprobado con una prueba que cambia el futuro y
  exige que el pasado no cambie). La versión 1 usaba 84; la versión 2 añade 78:
  huecos con provincia, comunidad, España, vecinas (< 5 km), low-cost y marca;
  cambios propios y de zona a 1, 2, 3, 4, 5, 7, 10, 14, 21, 28 y 60 días; días sin
  cambiar; días desde la última subida y desde la última bajada; tamaño de la última
  subida y bajada; frecuencia, proporción de subidas, dirección y tamaño típico de
  cambios a varios plazos; volatilidad, recorrido y posición en el recorrido de 60
  días; rachas; día de la semana, fin de semana, festivos, fin y principio de mes,
  verano, Navidad y época del año; Brent y euro-dólar a varios plazos y volatilidad
  del Brent; margen frente al crudo y su cambio; posición del precio en su
  provincia, comunidad y España; amplitud de subidas y bajadas de su comunidad;
  cambios de su marca; y la previsión nacional a ese plazo con su pendiente.
- **Modelo** (`scripts/gbm_lab.py`): regresión L1 del residuo sobre el ancla y
  clasificador de 3 clases (baja / igual / sube) con LightGBM. El clasificador se
  inclina hacia la dirección del ancla con un factor `beta` (ajustado solo en
  validación) y se marca como "igual" un cambio menor que un umbral por plazo
  (0,1 c a 1-2 días, 0,2 c a 3 días, 0,3 c a 7 días, 0,4 c a 14 días).
- **Estrategia de precio**: se elige por validación caminante entre combinar el
  ancla con 0, 25, 50, 75 o 100 % de la corrección propia y aplicar o no un umbral
  de precio quieto. Resultado: `w100_z50` a 1-2 días en gasolina, `w25_z50`/`w50_z50`
  a 2-3 días en diésel y `w25_z50` a 7 y 14 días en ambos. En los plazos largos se
  limita la corrección propia a ≤ 25 % y `beta` se fija en 1,5 para no arrastrar
  errores cuando cambia el régimen.
- **Banda de confianza**: cuantiles 5-95 de los errores fuera de muestra, ampliados
  con un factor común si al dejar un pliegue fuera no se llega al 89,5 % de
  cobertura. Cobertura medida: 84,8 %-90,6 %.
- **Validación**: 3 pliegues caminantes de 30 días (últimos 90 días), con hueco
  igual al plazo entre entrenamiento y prueba. Se probaron también modelos de 2, 3,
  7 y 14 días y ambos carburantes. El modelo se reentrena al guardar con todos los
  orígenes disponibles.

## 2 bis. Precio esperado y precio más probable

- El regresor L1 aprende el cambio típico (la mediana). A 1 día la mediana es
  cero para casi todas las estaciones: por eso el precio más probable coincide
  con el de hoy en la mayoría de los casos. Eso no es un fallo: 7 de cada 10
  gasolineras no cambian de un día para otro.
- Para que cada gasolinera tenga su propia previsión se añade el **precio
esperado**: probabilidad de bajada × tamaño medio de bajada + probabilidad de
  subida × tamaño medio de subida, con las probabilidades calibradas de cada
  estación (modelo de árboles) y los tamaños medios medidos en los 366 días
  (`move_sizes` en `data/station_gbm/meta.json`).
- El precio esperado varía de una estación a otra y se muestra en la tabla y en
  la ficha. El precio más probable (moda) y su banda se usan para el acierto
  exacto y para la cobertura del 90 %.
- En la ficha de una gasolinera se muestra su predicción a medida para los 5
  plazos, con precio esperado, precio más probable, banda y probabilidades.

## 3. Qué se midió y qué significa

- **A 1 día** el precio exacto sale el 68,5 % en gasolina (69,3 % si se supone que
  no cambia) y el 64,1 % en diésel (68,3 % sin cambio). No se puede superar de forma
  general el techo de "sin cambio" (~69 %) con exactitud: la mayoría de estaciones
  no cambia cada día y acertar el tamaño exacto de un cambio es muy difícil.
- **A 2 días** el error medio es algo peor que suponer que no cambia en ambos
  carburantes (gasolina −2,1 %, diésel −13,4 %). El modelo sigue sirviendo para la
  dirección (3 clases: 62,7 % frente a 53,2 % en gasolina; 61,0 % frente a 52,5 %
  en diésel) pero no para el precio exacto.
- **A 3 días** el error medio mejora un poco en gasolina (+6,2 %) y empeora un
  4,6 % en diésel. Las 3 clases ganan a la clase mayoritaria en ambos (61,3 % frente
  a 48,2 % y 56,2 % frente a 45,5 %).
- **A 7 y 14 días** el error medio mejora mucho: +21,5 % y +26,6 % en gasolina;
  +11,3 % y +9,2 % en diésel. Sin embargo, el clasificador de 3 clases queda por
  debajo de decir siempre "baja" en diésel 7 y 14 días (59,9 % frente a 63,2 %;
  66,8 % frente a 74,7 %), porque el tramo de prueba (últimos 90 días de 2026) fue
  claramente bajista; en gasolina 14 días empata con esa base (89,5 %). La
  probabilidad de bajada sí es útil, pero el acierto de las tres clases no se puede
  presentar como alto en esos plazos.
- **Confianza alta** (probabilidad ≥ 85 % de la clase elegida): a 1 día acierta el
  92,6 % en gasolina, pero solo en el 38,3 % de los casos. La web muestra las dos
  cifras juntas.
- **El 90 % exacto universal no existe** con datos públicos. Lo que se acerca al
  90 % es la banda de error (≈9 de cada 10 precios reales caen dentro) y la
  confianza alta cuando se cumple. Cualquier promesa de 90 % exacto para todas las
  gasolineras y todos los días es falsa.

## 3 bis. Techo medido del acierto exacto

Para saber si el 90 % exacto es posible se calculó el mejor caso imaginable:
un oráculo que **siempre acierta si el precio sube, baja o se queda igual** y,
cuando cambia, elige el tamaño de cambio más frecuente. Se midió en los últimos
90 días con ~1 millón de pares estación-día por plazo.

| Plazo | Gasolina 95: igual / baja / sube | Techo aunque la dirección sea perfecta | Diésel A: techo |
| --- | --- | --- | --- |
| 1 día | 68,9 % / 24,7 % / 6,5 % | **78,7 %** | **79,3 %** |
| 2 días | 52,4 % / 38,3 % / 9,3 % | **63,5 %** | **64,1 %** |
| 3 días | 40,6 % / 48,0 % / 11,4 % | **52,2 %** | **53,7 %** |
| 7 días | 17,7 % / 66,7 % / 15,6 % | **27,8 %** | **30,9 %** |
| 14 días | 5,4 % / 76,8 % / 17,8 % | **11,2 %** | **16,2 %** |

A 1 día, cuando cambia, el tamaño más frecuente es ±0,010 €/L y solo acierta
el 30,5 % de las bajadas y el 36,1 % de las subidas. Ningún modelo puede saber
antes de que la estación publique su precio qué combinación exacta de
factores aplicará ese día. Por eso el 90 % de precio exacto no es alcanzable
al milésimo ni a 1 día; a 7 y 14 días el techo es mucho menor.

Lo que sí es medible y cercano al 90 %:
- la **banda del 90 %** (cobertura 89,7 %-91,1 %);
- el error a **±2 céntimos** a 1 día (93,2 % en gasolina) y a **±1 céntimo**
  (84,8 %);
- la **dirección** en el subconjunto de confianza alta (92,6 % a 1 día, pero
  solo en el 38,3 % de los casos);
- el **precio esperado** y la probabilidad de moverse, que es lo que usa la
  tabla nueva.

## 3 ter. Versión 2 con 162 variables: qué cambió de verdad

Se añadieron 78 variables (de 84 a 162) y se reentrenaron los 10 modelos con la
misma validación caminante. Resultados medidos, versión 1 → versión 2:

| Carburante | Plazo | Exacto | ±2 céntimos | 3 clases | MAE | Mejora vs sin cambio | Banda |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Gasolina 95 | 1 d | 68,4 → 68,5 % | 93,4 → 93,2 % | 73,4 → 73,3 % | 0,00598 → 0,00601 € | +0,2 → −0,2 % | 89,6 → 89,7 % |
| Gasolina 95 | 2 d | 40,0 → 38,2 % | 82,7 → 84,6 % | 64,0 → 62,7 % | 0,01181 → 0,01140 € | −5,4 → −2,1 % | 90,0 → 90,6 % |
| Gasolina 95 | 3 d | 19,1 → 22,4 % | 79,1 → 78,6 % | 59,5 → 61,3 % | 0,01530 → 0,01528 € | +6,0 → +6,2 % | 89,0 → 90,7 % |
| Gasolina 95 | 7 d | 3,0 → 2,5 % | 49,9 → 49,5 % | 73,9 → 73,7 % | 0,02830 → 0,02857 € | +22,2 → +21,5 % | 90,2 → 90,1 % |
| Gasolina 95 | 14 d | 1,2 → 1,0 % | 23,9 → 23,7 % | 89,1 → 89,5 % | 0,05564 → 0,05665 € | +27,9 → +26,6 % | 89,6 → 89,9 % |
| Diésel A | 1 d | 65,9 → 64,1 % | 92,9 → 93,0 % | 72,0 → 72,2 % | 0,00593 → 0,00598 € | −3,7 → −4,4 % | 90,6 → 91,1 % |
| Diésel A | 2 d | 32,3 → 39,4 % | 84,8 → 82,4 % | 59,6 → 61,0 % | 0,01134 → 0,01186 € | −8,4 → −13,4 % | 84,8 → 90,0 % |
| Diésel A | 3 d | 23,5 → 25,0 % | 75,7 → 75,0 % | 55,1 → 56,2 % | 0,01517 → 0,01549 € | −2,4 → −4,6 % | 85,4 → 90,7 % |
| Diésel A | 7 d | 7,5 → 7,4 % | 48,9 → 48,8 % | 59,6 → 59,9 % | 0,02710 → 0,02678 € | +10,2 → +11,3 % | 90,0 → 89,9 % |
| Diésel A | 14 d | 2,3 → 2,1 % | 23,2 → 22,9 % | 67,7 → 66,8 % | 0,05005 → 0,04982 € | +8,7 → +9,2 % | 89,8 → 90,0 % |

Lectura honesta: más variables no rompen el techo. El acierto exacto a 1 día
apenas cambia (gasolina +0,1 puntos; diésel −1,8) y sigue por debajo de suponer
que no cambia. Sube en gasolina a 3 días (+3,3) y en diésel a 2 días (+7,1) y 3
días (+1,5), y baja en gasolina a 2 días (−1,8). A 7 y 14 días el exacto sigue
muy bajo (1-7 %). La banda del 90 % queda más cerca del objetivo en todos los
plazos (89,7 %-91,1 %). La confianza alta a 1 día en gasolina cubre más casos
(38,3 % frente a 28,5 %) con un acierto algo menor (92,6 % frente a 94,3 %).

El cambio visible para el usuario es la ficha: muestra los tres casos posibles
(si baja, si se queda igual, si sube) con su probabilidad y su precio
(`scenario_down`, `scenario_stay`, `scenario_up`), calculados con el tamaño medio
real de bajadas y subidas de los 366 días. El precio esperado es la media
ponderada de los tres. Los datos de esta tabla salen de `data/gbm_metrics.json`;
la versión 1 quedó como respaldo en `/tmp/station_gbm_v1/`.

## Referencias externas revisadas

- Baumeister, Kilian y Lee (Reserva Federal de EE. UU., 2015): los cambios
  diarios del precio minorista de la gasolina son «prácticamente impredecibles»
  con información pública; los modelos mejoran el error medio y la dirección,
  no el precio exacto. https://www.eia.gov/workingpapers/pdf/bkl042015_eia_071515.pdf
- «Forecasting retail fuel prices with spatial interdependencies» (2025): en
  predicción por estación ayudan las interdependencias espaciales y los modelos
  de corrección de error; es justo lo que ya usan las variables de vecinas y
  comunidad. https://www.sciencedirect.com/science/article/abs/pii/S0165176524006128
- MDPI Energies (2024): un bosque aleatorio para distintos mercados de gasolina
  obtiene un error medio porcentual (MAPE) del 3,23 %-3,78 %, no un precio exacto.
  https://www.mdpi.com/1996-1073/17/6/1296
- GasBu Labs FuelCast (2026): con 23 señales predice la **probabilidad** de que
  una estación suba el precio en 3 días; en el 10 % de avisos más seguros
  acierta la subida en el 75 %-90 % de los casos. No predice el precio exacto.
  https://labs.gasbu.app/es

## 4. Límites conocidos y respaldos

- El modelo nuevo necesita LightGBM y los 10 ficheros de `data/station_gbm/`. Si
  falta algo, la app usa el modelo anterior (`app/station_model.py`) y lo indica.
- Si el Ministerio no publica el volcado del día (lista vacía o error de red), la
  app usa el último histórico guardado en `data/hist/` y muestra la fecha real del
  dato. No se inventa el precio de hoy.
- El ancla nacional se puede refrescar con `python -m app.zone_anchor`.
- Los plazos de 7 y 14 días dependen de la tendencia nacional; si cambia el régimen
  (por ejemplo, un salto fiscal), el modelo no lo puede anticipar y la banda lo
  refleja.

## 5. Cómo reproducirlo

```bash
python -m scripts.backfill_history          # descarga los 366 volcados diarios
python -m scripts.build_station_cache       # caché compacta
python -m app.zone_anchor                   # ancla nacional caminante
python -m scripts.gbm_lab --save            # entrena y guarda los 10 modelos
python -m unittest discover -s tests -t .   # pruebas
```
