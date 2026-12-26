# CocheIA · Lote 1 de vídeos (26 de diciembre de 2026)

Vídeos verticales 1080×1920 generados en local, sin coste: capturas reales de la web,
voz sintética (`es-ES-AlvaroNeural` de edge-tts) y montaje con Pillow + ffmpeg.

| Archivo | Duración | Formato | Datos reales |
| --- | --- | --- | --- |
| `marketing/assets/v3-duelo-sevilla.mp4` | 26,0 s | 1080×1920, 30 fps | Sevilla: PLENERGY 1,189 €/L vs REPSOL 1,611 €/L (3,26 km); 0,422 €/L; 21,10 € por 50 L; 506 € al año |
| `marketing/assets/v4-llenar-hoy-o-esperar.mp4` | 21,8 s | 1080×1920, 30 fps | Nacional: hoy 1,436 €; 14 días 1,426 €; «se queda igual»; banda 90 % 1,329–1,504 €; acierto 71,4 %; 10.971 gasolineras |
| `marketing/assets/v5-madrid-376-euros.mp4` | 23,0 s | 1080×1920, 30 fps | Madrid provincia: 858 gasolineras; BALLENOIL 1,185 €/L; mediana 1,499 €/L; 0,314 €/L; 15,70 € por 50 L; 376,80 € al año |

- Capturas de origen: `marketing/video/lote1/capturas/` (script `capturar_lote1.py`).
- Generador: `marketing/video/generar.py` + guiones en `marketing/video/guiones.py`.
- Regenerar con datos nuevos: `python marketing/video/capturar_lote1.py` y
  `python marketing/video/generar.py`.
- Etiqueta de contenido: los vídeos dicen «Voz generada · datos reales de CocheIA».
  Al subirlos, marca la casilla de contenido generado por IA (solo la voz).

## Cadencia recomendada

- **Primeros 14 días:** 1 vídeo al día en las tres redes (mismo archivo, TikTok +
  Reels + Shorts). Nunca más de 2 al día: más se lee como spam.
- **Después:** 5 vídeos por semana (lunes a viernes), 1 vídeo al día.
- **Producción por lotes:** 3 vídeos por lote (como este) y publicar en días
  distintos. Regenerar capturas y datos cada vez (la web cambia cada 4 horas).
- **Formato rotatorio semanal:** lunes duelo de proximidad · martes ventana
  temporal · miércoles radar de provincia · jueves calculadora de fuga ·
  viernes auditoría de aciertos o respuesta a comentario.
- Hora de publicación: 7:30–8:30 y 18:00–19:30 (antes y después de repostar).

## Primeros vídeos en cada canal

- **YouTube (`@cocheia`, ya existe):** fijar el vídeo 3 en la pestaña Inicio.
  Orden: «¿Llenar hoy o esperar?» (v4), «Duelo Sevilla» (v3), «Madrid 376 €» (v5).
- **TikTok e Instagram (desde cero):** nombre visible «CocheIA · ¿Llenar hoy o
  esperar?», usuario `cocheia.app` (o `octania.es`), avatar `assets/avatar-512.png`,
  bio con «Precio de la gasolina y el diésel, gasolinera por gasolinera. Gratis.»
  Subir v4 el día 1, v3 el día 2, v5 el día 3.
- **Comentario fijado** en cada vídeo: «¿De qué provincia quieres el próximo?
  Dime tu ciudad y la miro. Precio de tu gasolinera en CocheIA 👉
  https://octania-app.github.io/octania/».

## Paquetes de publicación

**v3 · Duelo Sevilla**
- Texto: «En Sevilla, 1,189 €/L a tres kilómetros de 1,611 €/L. Mira tu gasolinera en CocheIA.»
- Hashtags: `#gasolina #Sevilla #carburantes #CocheIA`
- Fijado: «¿Tu ciudad? Dime cuál y hago el duelo de tu zona.»

**v4 · ¿Llenar hoy o esperar?**
- Texto: «Hoy 1,436 € y en dos semanas 1,426 €. La previsión dice que se queda igual. Es una estimación, no una garantía.»
- Hashtags: `#gasolina #diésel #preciodelagasolina #CocheIA`
- Fijado: «¿A cuánto está en tu barrio? Lo miro en CocheIA y te digo.»

**v5 · Madrid 376 € al año**
- Texto: «En Madrid la más barata está a 1,185 €/L y la mediana a 1,499 €/L. 376,80 € al año de diferencia.»
- Hashtags: `#gasolina #Madrid #ahorro #CocheIA`
- Fijado: «¿Madrid o tu provincia? Pídela y la subo en el siguiente.»

## Auditoría anti-IA (antes de subir)

1. Si quito «CocheIA», ¿suena a una persona real o a un resumen leído? → frases
   cortas, cifras exactas, sin «descubre», «revolucionario» ni «en resumen».
2. ¿El segundo 0 muestra un dato? → sí: 1,189 € / 1,611 € / 1,436 € / 1,185 €.
3. ¿Adjetivos vacíos? → todos sustituidos por euros, kilómetros y fechas.
4. ¿Los cortes responden a un dato? → zoom lento sobre la captura real + rótulo
   por dato; sin partículas, sin neones, sin plantillas.
5. ¿Honestidad? → se dice «estimación, no una garantía» y «voz generada».

## Medición y siguiente iteración

| Señal | Umbral bueno | Qué hacer si falla |
| --- | --- | --- |
| Retención 3 s | > 65 % | cambiar solo el gancho del primer fotograma |
| % visto medio | > 40 % | acortar el cuerpo 2–3 s o adelantar el cierre |
| Guardados | > 1 % de vistas | más calculadora de euros al año |
| Compartidos | > 0,8 % | duelo de proximidad más extremo (misma calle) |
| Búsquedas «CocheIA» / visitas web | subida en Search Console y analítica | CTA dicho más despacio y en el rótulo final |
| Comentarios por ciudad | 10+ de una provincia | siguiente vídeo dedicado a esa provincia |

**Regla de escalado:** con 3 s > 65 % y % visto > 40 %, repetir el formato con otra
ciudad. **Regla de corte:** si se queda por debajo en 2 publicaciones seguidas,
matar ese formato y probar otro (auditoría de aciertos o respuesta a comentario).
Un solo cambio estructural por lote.
