# Plan del proyecto Oraculitro

Predecir el precio de la gasolina y el diésel en España a **1, 2, 3, 7 y 14 días**
con datos abiertos, sin coste y con una interfaz limpia. Este documento es el plan
completo: qué se construyó, con qué datos, cómo aprende, cómo se mide y qué falta.

---

## 1. Objetivo y límite honesto

**Lo pedido:** 90 % de acierto, gratis, interfaz limpia, que mejore sola.

**Todo lo que muestra la app es una estimación, no una seguridad del 100 %.**

**Lo que es verdad:** acertar el precio exacto a 14 días con un 90 % de acierto no
es posible. Ni con datos de pago. El precio depende de decisiones de las
petroleras, impuestos y noticias que cambian el mismo día.

**Cómo se cumple el 90 % de forma medible:** con una **banda de confianza**. El
modelo dice "el precio estará entre X e Y con un 90 % de probabilidad" y la app
comprueba, con datos que nunca vio, que el precio real cae dentro 9 de cada 10
veces. Ahora mismo: **89–90 % de cobertura en los cinco plazos**.

Resultados medidos hoy (validación caminante, 730 días, gasolina 95 nacional):

| Plazo | Acierto con el listón del 84 % (corte puesto en la 1ª mitad, medido en la 2ª) | Se moja en | ¿Llega al 84 %? |
| --- | --- | --- | --- |
| 1 día | 81–86 % | 53–80 % de los días | en 3 de 4 combustibles |
| 2 días | **84–88 %** | 80–92 % | sí, los 4 |
| 3 días | **84–88 %** | 83–98 % | sí, los 4 |
| 7 días | 80–84 % | 80–84 % | no, se queda a 1 punto |
| 14 días | 67–71 % | 50–66 % | no, ni de lejos |

Error medio: 0,15 % a 1 día, 0,27 % a 2, 0,41 % a 3, 1,00 % a 7 y 2,08 % a 14.
Banda del 90 %: 89–90 % de cobertura en los cinco plazos.

**Muchas pruebas a la vez.** `python scripts/validate.py` parte los 730 días en 5
ventanas seguidas y, en cada una, calibra el corte con los días anteriores y mide
después. Resultado: **26 de 80 comprobaciones** pasan el 84 % con al menos un 5 %
de días. Es decir, el 84 % se sostiene de media a 2 y 3 días, pero no en todas las
épocas del año: hay tramos en los que baja al 78–82 %. Quien prometa el 84 % todos
los meses con datos gratis está vendiendo humo.

**Qué significa "si se moja".** El precio se queda quieto muchos días (27 % de los
días en el plazo de 1 día). El modelo ordena los días por el tamaño del cambio que
prevé y solo da una dirección en el 60 % más claro; en el resto dice "igual". El
umbral sale del tamaño de la previsión, nunca del resultado. Por eso dos cifras
distintas: la de todos los días y la de los días en que se moja. Las dos son
honestas, pero la segunda es la que dice lo que acierta cuando apuesta.

**El techo del plazo de 14 días es real.** Ahí no llega al 80 %: probado con más
variables del crudo, con un clasificador de subida/bajada y con el desacuerdo entre
modelos como medida de seguridad, se queda entre el 70 y el 73 %. Subirlo por
encima de eso solo se consigue mirando el resultado, y eso es hacer trampa.

---

## 2. Arquitectura

```
Fuentes gratis ──► Descarga + caché ──► Variables ──► Modelo ──► API ──► Interfaz
   (4)               sources.py        features.py   model.py   server.py  static/
                                                         │
                                          SQLite: predicciones guardadas,
                                          aciertos comprobados, noticias
```

- Python 3.12, FastAPI, numpy, SQLite. Nada más.
- Sin base de datos externa, sin claves, sin servicios de pago.
- La interfaz es HTML, CSS y JavaScript sin frameworks: pesa 30 KB y carga al instante.

## 3. Fuentes de datos (todas gratis, sin registro)

| Fuente | Qué aporta | Frecuencia |
| --- | --- | --- |
| Geoportal de carburantes (MITECO) | Precio de hoy de las ~11.500 estaciones, provincia incluida | 30 min |
| puntomuerto.es `/api/gasolineras/serie` | Serie diaria agregada 2007–hoy, nacional y por provincia | 24 h de caché |
| FRED `DCOILBRENTEU` | Precio del barril de Brent, diario | 1 día |
| FRED `DEXUSEU` | Tipo de cambio euro-dólar, diario | 1 día |
| 12 medios abiertos con RSS (Expansión, El País, Europa Press, ABC, La Vanguardia, 20minutos, El Confidencial, elDiario.es, BolsaMania, Investing, OilPrice) | Titulares de economía y energía, sin repetir entre medios | 30 min |
| 12 búsquedas de Google News (gasolina, diésel, Brent, OPEP, huelga, impuestos…) | Titulares de carburante y crudo en español | 30 min |

En total: **unos 250 titulares de más de 30 medios** por actualización. El que habla
de carburante o crudo pesa hasta 3 veces más que el de economía general. La prensa
mueve la previsión desde el primer día, con un peso inicial de 0,02 € por unidad de
señal (tope 2 céntimos), que luego se aprende de las predicciones comprobadas.

La serie oficial va una semana por detrás. Para que el precio de hoy sea real, la
app calcula la media del día desde el volcado del Ministerio y rellena el hueco
con una recta entre el último dato publicado y hoy. Ese dato se marca como `nowcast`.

## 4. Variables del modelo (38)

- **Nivel**: precio de hoy.
- **Tendencia**: cambio a 7, 14 y 28 días; desvío frente a la media de 7 y 28 días;
  impulso relativo (%); cambio del día.
- **Coste**: Brent y su cambio a 7 y 14 días, impulso del Brent, desvío del Brent
  frente a su media de 28 días; EUR/USD y su impulso.
- **Margen**: precio menos coste teórico del crudo (barril / 158,987 litros × EUR/USD).
  Mide cuánto margen tiene la petrolera para subir o bajar.
- **Calendario**: semana del año (seno y coseno), día de la semana (seno y coseno),
  día del mes y cercanía a un festivo (Semana Santa se calcula).
- **Ritmo**: volatilidad a 7 y 28 días, rango de 14 días, aceleración del precio,
  proporción de días que subieron en 14 días y precio de hoy frente al de hace un año.
- **Escalón**: los precios cambian a saltos, no cada día. Se mide cuántos días
  lleva sin cambiar, de cuánto fue el último cambio y en qué día de la semana fue.

## 5. Modelo

1. **Cuatro modelos base** por plazo y combustible: cambio de precio (`delta`),
   nivel (`level`), cambio con pérdida robusta (`hub`, los días raros pesan menos)
   y cambio que olvida el pasado lejano (`reciente`, semivida de un año).
2. **Mezcla de los cuatro y de la deriva de 4 semanas**: los pesos suman 1 y se
   eligen en la validación caminante. Cada plazo usa los que de verdad ganan.
3. **Mezcla con la persistencia**: la predicción final es
   `w × mezcla + (1 − w) × precio de hoy`, con `w` elegido en la validación.
   Así el modelo nunca es peor que "el precio no cambia". Hoy `w` va de 0,60 a 0,90.
4. **Reajuste cada 7 o 28 días**, según lo que gane: con 7 días el modelo se
   adapta antes a un cambio de tendencia.
5. **Banda del 90 %**: percentiles 5 y 95 de los errores recientes. No es una
   fórmula teórica: sale de lo que el modelo falló de verdad.
5b. **Deriva de 4 semanas**: la tendencia del último mes como un modelo más, que
   entra en la mezcla con su propio peso. Antes no entraba por un fallo de
   dimensiones; corregido, sube el acierto entre 1 y 3 puntos en todos los plazos.
6. **Señal de noticias**: cada titular se puntúa con un diccionario de palabras
   (sube, baja, embargo, OPEP, huelga…). La señal entra en la previsión con un peso
   que se aprende de las predicciones ya comprobadas (empieza en 0 y se limita a
   3 céntimos por unidad de señal).

### Laboratorio de experimentos

`python -m experiments.lab` prueba **600 configuraciones** en unos 10 minutos:
5 conjuntos de variables (S1–S5) × 3 regularizaciones (1, 10, 60) × 2 ritmos de
reajuste (7 y 28 días) × 4 combustibles × 5 plazos, con cuatro modelos base en
cada una. Cada configuración se mide con la misma validación caminante. La mejor
por combustible y plazo se guarda en `data/model_config.json` y la app la usa sin
reiniciar.
El informe completo queda en `experiments/RESULTS.md`.

## 6. Validación (cómo se demuestra que no hay trampa)

Validación caminante: para cada día se entrena con datos **anteriores** a ese día
y se predice. Se recorre así 730 días, reajustando cada 28. Las métricas de la web
salen de ahí, no de entrenar y evaluar con los mismos datos.

Se mide: error medio (MAE y MAPE), acierto de dirección, cobertura de la banda y
mejora frente a suponer "el precio no cambia" (`skill_vs_naive`).

## 7. Mejora con el uso

- Cada actualización guarda las predicciones de los cinco plazos en SQLite.
- Cuando llega la fecha, la predicción se compara con el precio real.
- Con ese historial se ajusta el peso de las noticias y se vigila el acierto real
  en `/api/accuracy` (aún vacío: necesita días de uso).
- En cada pasada se vuelve a elegir la regularización y el peso de mezcla: el
  modelo cambia solo cuando el pasado lo justifica.

## 8. Interfaz

Una página, tres bloques de decisión: precio de hoy, precio previsto con su banda
y "¿repostar ahora?"; tabla con los cinco plazos clicables; gráfico con 120 días
de historia y la previsión; acierto medido; variables que empujan; noticias que
ha leído. Selector de combustible y de provincia. Sin registro y sin anuncios.

## 9. Coste

Cero euros. Todo corre en el ordenador del usuario. Para publicarlo:
`uvicorn` en un contenedor gratuito (Fly.io, Render, Railway) o un túnel. La
descarga diaria son unos 15 MB.

## 10. Hoja de ruta

**Hecho (v1)**
- Serie 2007–hoy, 5 plazos, 4 combustibles, las 19 comunidades y las 52 provincias
- Cada gasolinera de España con su precio de hoy y el previsto para su zona
- Validación caminante, banda calibrada, señal de noticias
- Interfaz, API, guardado de predicciones y aprendizaje

**v2 (siguientes pasos, por orden de impacto)**
1. **Futuros del gasóleo y la gasolina** (ICE/RBOB, gratis vía stooq o Yahoo):
   el mercado descuenta el precio futuro mejor que ninguna media.
2. **Precio mayorista antes de impuestos** del Boletín Petrolero: separa el efecto
   del crudo del margen de la petrolera.
3. **Festivos y puentes** (Puente de mayo, Semana Santa, agosto): la demanda sube
   y el precio con ella.
4. **Noticias con embeddings** en vez de palabras clave, y detección de eventos
   (huelga de transportistas, cierre de refinería, aranceles).
5. **Modelo de árboles** (LightGBM o HistGradientBoosting) comparado con el ridge,
   y quedarse con el que gane en validación.
6. **Alerta por correo o Telegram** cuando la subida prevista supere 2 céntimos.
7. **Publicación** en un dominio gratuito y panel público de acierto.

## 11. Riesgos y límites

- El 96 % del precio son impuestos y costes fijos: el modelo solo puede predecir
  la parte que se mueve (2–8 céntimos por litro en dos semanas).
- Un impuesto nuevo, una guerra o una huelga rompen cualquier modelo estadístico.
  La banda del 90 % fallará en esos días, y es normal.
- Los datos del Ministerio pueden publicarse tarde (hoy van con una semana de
  retraso); la app lo compensa y lo indica.
- No es asesoramiento financiero.

## 12. Cómo se comprueba que funciona

```bash
python -m unittest discover -s tests -t .   # 62 pruebas, todas en verde
python -m experiments.lab                   # 600 configuraciones, 10 min
python scripts/update.py                    # actualiza y guarda predicciones
curl localhost:8077/api/accuracy            # acierto real de lo comprobado
```

Las 62 pruebas cubren variables, modelo (incluida la mezcla y la pérdida robusta),
fuentes, servicio, laboratorio y la API (con el cliente de pruebas de FastAPI,
sin abrir el navegador).

Dentro de dos semanas el panel de acierto tendrá datos reales de esta instalación.
Esa es la prueba definitiva: predicciones guardadas antes de saber el resultado.
