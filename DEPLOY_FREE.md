# Publicar Oraculitro gratis: sitio estático privado en GitHub Pages

Esta es la forma de tener Oraculitro en una URL sin pagar hosting, sin claves de API
y sin que los datos estén abiertos a todo el mundo. El acceso se comparte con un
enlace que lleva la clave (`#k=...`).

## Por qué no se publica el servidor tal cual

El backend en Python (FastAPI + LightGBM) necesita **entre 1,8 y 2,2 GB de RAM**
para cargar el histórico de las dos gasolinas con modelo (medido en local).
Los planes gratuitos de Render, Railway, Koyeb, Back4App y similares dan
256–512 MB, y Docker Spaces de Hugging Face ya no es gratis. Las alternativas
con 2 GB piden tarjeta. Por eso el servidor completo no cabe en un plan free.

## Qué se publica en su lugar

Un **sitio estático** en GitHub Pages: HTML, CSS, JavaScript y ficheros JSON
cifrados. El cálculo pesado se hace con GitHub Actions (gratis en repos
públicos) y el navegador del visitante descifra los resultados con la clave.

- `scripts/build_static.py`: descarga precios oficiales, prensa, Brent y
  euro-dólar, calcula las 288 previsiones (4 carburantes × 72 ámbitos), arma los
  paquetes de gasolineras (con sus previsiones por estación e histórico), lo
  escribe todo en `dist/` y cifra los JSON con AES-256-GCM.
- Si el REST del Ministerio no responde desde Actions, usa la hoja oficial
  horaria del Geoportal de Precios de Carburantes (`app/geoportal.py`). La serie
  histórica se alarga con las medias diarias reales de `data/hist/`.
- `app/static/static_api.js`: cuando la página es estática, responde a las
  llamadas `/api/...` con esos JSON y calcula en el navegador la ficha de cada
  gasolinera y las «gasolineras cerca de mí».
- `app/static/access.js`: pantalla de acceso. La clave viaja en el enlace
  (`#k=...`), se comprueba contra `data/scopes.json.enc` y se guarda en el
  navegador para no pedirla otra vez.
- `app/static/sw.js`: service worker con rutas relativas (funciona en
  `/nombre-del-repo/`). Guarda la interfaz para instalar la app; los datos y la
  comprobación de la clave siempre se piden a la red.
- `.github/workflows/pages.yml`: cada 4 horas (04:17, 08:17, 12:17, 16:17,
  20:17 y 00:17 UTC) reconstruye el sitio y lo publica en GitHub Pages. También
  se puede lanzar a mano desde la pestaña **Actions**.

## Pasos (una sola vez)

1. Repositorio en GitHub (público). El flujo de trabajo está en
   `.github/workflows/pages.yml`.
2. En el repositorio: **Settings → Pages → Build and deployment → Source:
   GitHub Actions**.
3. En **Settings → Secrets and variables → Actions**, crea el secreto
   `OCTANIA_SITE_KEY` con una clave larga y difícil de adivinar. Sin este secreto
   la compilación falla y no se publica nada sin cifrar.
4. En la pestaña **Actions**, abre «Publicar Oraculitro (sitio estático)» y pulsa
   **Run workflow**.
5. En unos 15–25 minutos el sitio queda en
   `https://<tu-usuario>.github.io/<nombre-del-repo>/`.
   El enlace privado para compartir es
   `https://<tu-usuario>.github.io/<nombre-del-repo>/#k=<clave>`.
   Sin la clave solo se ve la pantalla de acceso; los JSON antiguos sin cifrar
   devuelven 404.

Cada ejecución guarda en el repositorio el latido (`data/.last-build`) y los
volcados históricos nuevos. Si el empuje del latido falla, se reintenta y nunca
bloquea la publicación del sitio.

Para cambiar la clave: actualiza el secreto `OCTANIA_SITE_KEY`, lanza
**Run workflow** y reparte el enlace nuevo. La clave anterior dejará de abrir los
datos nuevos.

## Probar en local

```bash
# Sitio abierto (solo para desarrollo)
python -m scripts.build_static --out dist --jobs 8
python -m http.server 8080 --directory dist

# Sitio con acceso privado, igual que en GitHub Pages
OCTANIA_SITE_KEY="mi-clave-larga" python -m scripts.build_static --out dist --jobs 8
# abrir http://127.0.0.1:8080/#k=mi-clave-larga
```

El servidor local de `http.server` no sirve para probar el service worker con
`OCTANIA_STATIC` en una subcarpeta, pero sí en la raíz (`127.0.0.1:8080` es un
origen seguro para service workers). Para una prueba rápida de una sola zona o
carburante se puede usar `--skip-bundles` o `--fuels g95e5`; el sitio completo
necesita todos los ficheros.

## Qué cambia respecto al servidor completo

- Los datos se actualizan **cada 4 horas**, no cada minuto. El mercado y la
  prensa son la foto del último cálculo; la web lo indica con «Última
  actualización» y «datos del último cálculo».
- «Aprendizaje» no acumula predicciones propias en una base de datos. El acierto
  que se muestra sale de la validación caminante con datos históricos.
- La app se puede instalar desde el navegador y la interfaz queda en caché, pero
  las previsiones y la comprobación de la clave necesitan conexión.
- Los carburantes sin modelo de estación (Gasolina 98 y Diésel Premium) usan la
  previsión de su zona; no tienen probabilidades por estación.
- El modelo de árboles se entrena aparte y sus ficheros van en
  `data/station_gbm/`; en cada compilación se aplican a los datos nuevos de cada
  estación.

## Otras opciones de hosting estático

El contenido de `dist/` sirve en cualquier hosting estático (Netlify, Vercel,
Cloudflare Pages). En Netlify o Vercel habría que configurar el comando de
compilación `python -m scripts.build_static --out dist --jobs 2` y el directorio
de salida `dist`, con Python 3.12, `requirements.txt` y la variable de entorno
`OCTANIA_SITE_KEY` con la clave; GitHub Pages ya lo trae hecho con el flujo
incluido.
