# 6 · Posicionamiento en buscadores (gratis)

## Hecho ya (25 de diciembre de 2026)

| Acción | Dónde se nota |
| --- | --- |
| Web pública e indexable (`robots.txt` con `Allow: /`) | Google, Bing y el resto pueden rastrear |
| `sitemap.xml` con las 4 URLs y `lastmod` | Lectura limpia del sitio |
| Título y descripción con las búsquedas reales: «precio de la gasolina y el diésel hoy en España», «gasolineras», «previsión» | Snippet en resultados |
| 5 preguntas frecuentes escritas en el HTML (gasolinera más barata, cuánto costará mañana, cuándo sube o baja, de dónde salen los datos, si es gratis) | Contenido original y búsquedas largas |
| Datos estructurados JSON-LD (`WebSite` + `WebApplication`, precio 0 €) | Mejor comprensión por buscadores |
| Open Graph, Twitter Card, canónica, `og:image` | Buen aspecto al compartir enlaces |
| `llms.txt` con resumen, fuentes y avisos | Buscadores con IA (ChatGPT, Perplexity…) |
| Clave pública de **IndexNow** (`/octania/octania-indexnow-8f3c2a7b5d8e4f10a6b2c9d7.txt`) y aviso enviado a `api.indexnow.org` | Bing, Yandex, Naver, Seznam, Yep, Internet Archive y Amazonbot reciben las URLs sin cuenta ni coste |
| Repositorio de GitHub con descripción, web y temas (`gasolina`, `gasolineras`, `open-data`, `precio-combustible`…) | Descubrimiento desde GitHub |
| Propiedad de **Google Search Console** `https://octania-app.github.io/octania/` verificada con archivo HTML (`googleb1ee19cf2a296f72.html`) | Google conoce el sitio y su propietario |
| `sitemap.xml` enviado en Search Console (25 dic 2026; Google lo marcó como «No se ha podido obtener» en la primera lectura: reintentar en unos días) | Descubrimiento de las 4 URLs |
| Inspección de URL de la portada con «Solicitar indexación» (cola prioritaria) | Primera visita de Google antes |
| Canal de YouTube **OctanIA · @octania_es** (`https://www.youtube.com/@octania_es`), correo de contacto, 2 Shorts públicos: `https://youtube.com/shorts/QKIWZLNBRaY` y `https://youtube.com/shorts/0knR7vHJQnw` | Búsqueda en YouTube y enlaces externos hacia la web |

Para reenviar los avisos cuando cambie algo importante:

```bash
python scripts/indexnow.py
```

## Lo que necesita tu cuenta (2 minutos cada uno, gratis)

1. **Google Search Console** (lo más importante para Google): **hecho** el 25/12/2026 con tu cuenta.
   - Propiedad «Prefijo de URL» `https://octania-app.github.io/octania/` verificada.
   - Sitemap enviado (revisar en unos días si pasa a «Correcto»).
   - Portada enviada a indexar. El archivo de verificación (`app/static/googleb1ee19cf2a296f72.html`)
     no se debe borrar.
   - Pendiente: releer «Cobertura» y «Rendimiento» cuando Google rastree el sitio.
2. **Bing Webmaster Tools** (`bing.com/webmasters`): puedes entrar con tu cuenta de Google o
   Microsoft e importar desde Search Console. IndexNow ya le está avisando sin cuenta, pero
   el panel enseña qué páginas están indexadas.
3. **Google Business Profile**: no aplica (no hay negocio con dirección física).
4. **Directorios de productos** (Product Hunt, Uneed, Microlaunch, BetaList, Indie Hackers,
   Hacker News «Show HN»): todos piden una cuenta de usuario y algunos un texto de presentación.
   Son gratis y traen visitas el primer día. Se hacen cuando existan las cuentas de redes.

## Los avisos importantes

- **Nadie puede garantizar el puesto 1.** Ni pagando. La palabra «gasolina» la pelean webs con
  años de historia y presupuesto. Lo que sí se puede hacer, y se ha hecho, es tener todo lo
  técnico perfecto y publicar contenido que busque la gente.
- **Google tarda días o semanas** en indexar un sitio nuevo. No es un fallo: es su forma de
  trabajar. Pedir la indexación en Search Console acelera la primera visita.
- **El contenido fresco ayuda:** la web recalcula precios cada 4 horas; los vídeos y las
  historias apuntan a la web, y los enlaces desde redes sociales (TikTok, Instagram, YouTube)
  empujan el posicionamiento.
- **La competencia es fuerte:** `dieselogasolina.com`, el propio Ministerio y medios de motor.
  La baza de OctanIA es la previsión por gasolinera y la transparencia (acierto medido). Los
  términos realistas por los que pelear primero: «gasolinera más barata [tu provincia]»,
  «precio gasolina mañana», «¿llenar hoy o esperar?», «previsión gasolina España».
- **Enlaces gratis que ayudan cuando existan las cuentas:** biografía de TikTok, Instagram,
  YouTube y X; foros de coches y comunidades de conductores (solo respondiendo con algo útil,
  sin spam); repositorios de proyectos open data.
