# 4 · Monetización con anuncios: estado y plan

## Hecho el 25 de diciembre de 2026

- **Web pública:** `https://octania-app.github.io/octania/` ya no pide clave, es indexable
  (`robots.txt` permite y hay `sitemap.xml` con canónica y etiquetas para compartir).
- **Páginas legales:** aviso legal, privacidad y cookies publicadas y enlazadas en el pie.
- **AdSense preparado:** la web solo carga el script de Google si existe un código de editor
  válido (`ca-pub-…`). Sin código no se pide nada a Google ni se muestra publicidad.
- **`ads.txt` automático:** al poner el código, la compilación escribe `ads.txt` y la etiqueta
  de verificación de AdSense en la cabecera.
- **Huecos de anuncio:** tres, definidos en `app/static/ads.js`: debajo del bloque del precio,
  después de la tabla de gasolineras y antes del pie. Solo se crean si hay número de bloque.

## Lo que falta para cobrar (depende de ti)

1. **Crear la cuenta de AdSense** en `adsense.google.com` (18 años, datos fiscales y cuenta
   bancaria). Es gratis. Tarda unos minutos; la revisión del sitio, días o semanas.
2. **Añadir el sitio** en AdSense con `octania-app.github.io/octania` y copiar el código de
   editor (`ca-pub-…`). Con dármelo, lo pongo yo en el repositorio; si lo pones tú:
   Settings → Secrets and variables → Actions → **Variables** → `OCTANIA_ADSENSE_CLIENT`.
   Opcionalmente, los números de bloque en `OCTANIA_ADSENSE_SLOT_TOP`, `_MID` y `_BOTTOM`.
3. **Configurar el consentimiento (UE):** en AdSense → Privacidad y mensajes → crear un mensaje
   GDPR para el Espacio Económico Europeo. Así Google muestra el aviso de cookies antes de
   cargar anuncios personalizados. Mientras no esté, los anuncios no deben activarse en la UE.
   El texto de la página de cookies ya explica que se pedirá consentimiento.
4. **Completar la identificación del titular** del aviso legal y la privacidad (nombre o razón
   social, NIF y correo). Ahora el contacto es la sección de incidencias del repositorio.
   AdSense suele revisar que el titular esté identificado.

## Cuánto paga: la verdad en números

- Umbral de pago de AdSense en euros: **70 €**. Se cobra cuando se juntan.
- RPM medio estimado en España en 2026 (ingresos por cada 1.000 páginas vistas, ya descontada
  la parte de Google): **≈ 3,8–3,9 dólares**. Planifica con **≈ 4 € por 1.000 páginas vistas**;
  según nicho, estación, dispositivo y colocación puede variar bastante.

| Páginas vistas al mes | Ingresos estimados al mes |
| --- | --- |
| 1.000 | ~4 € |
| 10.000 | ~40 € |
| 50.000 | ~200 € |
| 100.000 | ~400 € |
| 300.000 | ~1.200 € |
| 1.000.000 | ~4.000 € |

- **Conclusión honesta:** el primer mes lo normal es **0 €** (aún se está aprobando y reuniendo
  tráfico). Primer cobro realista: **mes 2–3**, y solo si las visitas crecen. Las cifras son
  estimaciones, no promesas.
- **TikTok no paga por vistas en España:** su programa Creator Rewards (vídeos de más de 1
  minuto) solo está en Estados Unidos, Reino Unido, Alemania, Francia, Japón, Corea del Sur,
  México y Brasil, y pide 10.000 seguidores y 100.000 vistas en 30 días. En España quedan los
  regalos de los directos (LIVE, 18+). El dinero está en la web.

## Otras fuentes de ingresos (más fáciles al principio que los anuncios)

| Fuente | Cuánto y cuándo | Esfuerzo |
| --- | --- | --- |
| **Afiliados de coche** (seguros, comparadores, accesorios, mantenimiento) | Se cobra por clic o por alta; con pocos miles de visitas puede superar a AdSense. Enlaces marcados como publicidad. | Medio |
| **Patrocinio de una sección o de vídeos** (talleres, seguros, neumáticos, gasolineras low-cost) | Precio cerrado por mes o por vídeo. Hace falta enseñar cifras de audiencia. | Medio-alto |
| **Donaciones** (Ko-fi / Buy Me a Coffee / Bizum) | Poco dinero, pero inmediato y sin requisitos. | Mínimo |
| **YouTube** | Reparte ingresos de Shorts y vídeos largos cuando el canal entra en su programa de socios (requisitos altos para una cuenta nueva). | Largo plazo |
| **Contenido patrocinado en redes** | A partir de unos miles de seguidores reales y una audiencia clara (conductores). | Se da solo si crece |

Regla: **primero los anuncios y los afiliados, sin llenar la app de publicidad**. Un anuncio
que engaña o un enlace sin marcar puede costar la cuenta de AdSense.

## Impuestos y edad (importante)

- Para cobrar de AdSense hay que ser mayor de 18 años o que solicite un padre/madre/tutor.
- Los ingresos se declaran en Hacienda. Darse de alta como autónomo o facturar como empresa
  depende de tus circunstancias; no es asesoramiento legal: consúltalo con un gestor.
- AdSense pide datos fiscales (NIF) y bancarios.

## Calendario de monetización

| Semana | Hito |
| --- | --- |
| 1 | Audiencia: cuentas, 7 vídeos, primeras visitas. Crear AdSense cuando la web ya está publicada. |
| 2 | Añadir el código de editor; configurar el mensaje de consentimiento; publicar. |
| 3 | Solicitar la revisión de AdSense. Mientras: activar una vía de donación y buscar 2–3 programas de afiliados de coche. |
| 4 | Revisar visitas y RPM si ya hay anuncios. Ajustar colocación (máximo 3 bloques). |
| Mes 2–3 | Con 10.000–50.000 páginas vistas al mes, primeros ingresos (≈ 40–200 €). Si llega a 70 € acumulados, primer cobro. |
