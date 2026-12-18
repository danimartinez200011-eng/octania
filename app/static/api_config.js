// Configuración del frontend para despliegue externo (GitHub Pages + API remota).
// Si no hay API_BASE definido, el frontend sigue usando las rutas relativas y
// el servicio web lo sirve todo desde el mismo contenedor.
(function () {
  if (typeof API_BASE === "undefined" || !API_BASE) {
    return;
  }
  const base = API_BASE.replace(/\/+$/, "");
  const map = {
    "/api/scopes": base + "/api/scopes",
    "/api/forecast": base + "/api/forecast",
    "/api/stations": base + "/api/stations",
    "/api/nearby": base + "/api/nearby",
    "/api/regions": base + "/api/regions",
    "/api/accuracy": base + "/api/accuracy",
    "/api/news": base + "/api/news",
    "/api/live": base + "/api/live",
    "/api/market": base + "/api/market",
    "/api/refresh": base + "/api/refresh",
    "/api/health": base + "/api/health",
    "/api/status": base + "/api/status",
  };
  const stationPrefix = base + "/api/station/";
  const origFetch = window.fetch;
  window.fetch = function (url, init) {
    if (typeof url === "string" && url.startsWith("/api/")) {
      // La URL puede llevar parámetros (?fuel=...): se separa la ruta de la consulta.
      const qi = url.indexOf("?");
      const path = qi >= 0 ? url.slice(0, qi) : url;
      const query = qi >= 0 ? url.slice(qi) : "";
      if (map[path]) url = map[path] + query;
      else if (path.startsWith("/api/station/")) {
        url = stationPrefix + path.slice("/api/station/".length) + query;
      }
    }
    return origFetch.call(window, url, init);
  };
})();
