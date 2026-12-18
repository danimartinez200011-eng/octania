# Publicar OctanIA gratis: sitio estático en GitHub Pages

Esta es la forma de tener OctanIA en una URL pública sin pagar nada, sin tarjeta
y sin claves de API.

## Por qué no se publica el servidor tal cual

El backend en Python (FastAPI + LightGBM) necesita **entre 1,8 y 2,2 GB de RAM**
para cargar el histórico de las dos gasolinas con modelo (medido en local).
Los planes gratuitos de Render, Railway, Koyeb, Back4App y similares dan
256–512 MB, y Docker Spaces de Hugging Face ya no es gratis. Las alternativas
con 2 GB piden tarjeta. Por eso el servidor completo no cabe en un plan free.

## Qué se publica en su lugar

Un **sitio estático** en GitHub Pages: HTML, CSS, JavaScript y ficheros JSON.
El cálculo pesado se hace una vez al día con GitHub Actions (gratis en repos
públicos) y el navegador del visitante lee los resultados ya calculados.

- `scripts/build_static.py`: descarga precios oficiales, prensa, Brent y
  euro-dólar, calcula las 288 previsiones (4 carburantes × 72 ámbitos), arma los
  paquetes de gasolineras (con sus previsiones por estación e histórico) y escribe
  todo en `dist/`.
- `app/static/static_api.js`: cuando la página es estática, responde a las
  llamadas `/api/...` con esos JSON y calcula en el navegador la ficha de cada
  gasolinera y las «gasolineras cerca de mí».
- `.github/workflows/pages.yml`: cada día a las 04:17 UTC reconstruye el sitio y
  lo publica en GitHub Pages. También se puede lanzar a mano desde la pestaña
  **Actions** del repositorio.

## Pasos (una sola vez)

1. Repositorio en GitHub (público). El flujo de trabajo está en
   `.github/workflows/pages.yml`.
2. En el repositorio: **Settings → Pages → Build and deployment → Source:
   GitHub Actions**.
3. En la pestaña **Actions**, abrir «Publicar OctanIA (sitio estático)» y pulsar
   **Run workflow**.
4. En unos 20–30 minutos el sitio queda en
   `https://<tu-usuario>.github.io/<nombre-del-repo>/`.

La primera vez que se ejecuta guarda en el repositorio un pequeño latido diario
(`data/.last-build`) y los volcados históricos nuevos. Así GitHub no desactiva
el horario por inactividad.

## Probar en local

```bash
python -m scripts.build_static --out dist --jobs 8
python -m http.server 8080 --directory dist
# abrir http://127.0.0.1:8080/
```

Para una prueba rápida de una sola zona o carburante se puede usar
`--skip-bundles` o `--fuels g95e5`, pero el sitio completo necesita todos los
ficheros.

## Qué cambia respecto al servidor completo

- Los datos se actualizan **una vez al día**, no cada 15 minutos. El mercado y la
  prensa son la foto del último cálculo.
- «Aprendizaje en vivo» sale vacío (no hay base de datos que acumule aciertos).
- No hay service worker: la app se puede instalar, pero no promete abrir sin
  conexión.
- Los carburantes sin modelo de estación (Gasolina 98 y Diésel Premium) usan la
  previsión de su zona; no tienen probabilidades por estación.
- El modelo de árboles se entrena aparte y sus ficheros van en
  `data/station_gbm/`; cada día se aplican a los datos nuevos de cada estación.

## Otras opciones de hosting estático

El contenido de `dist/` sirve en cualquier hosting estático (Netlify, Vercel,
Cloudflare Pages). En Netlify o Vercel habría que configurar el comando de
compilación `python -m scripts.build_static --out dist --jobs 2` y el directorio
de salida `dist`, con Python 3.12 y `requirements.txt`; GitHub Pages ya lo trae
hecho con el flujo incluido.
