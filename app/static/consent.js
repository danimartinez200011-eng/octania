/* Oraculitro · Aviso de cookies y consentimiento (RGPD / LSSI).
 *
 * Guarda la decisión del usuario en localStorage ("octania-consent-v1") y
 * avisa a ads.js (evento "octania-consent") para que solo cargue los anuncios
 * de Google si el usuario ha aceptado las cookies publicitarias.
 * Categorías: "ads" (publicidad personalizada) y "measure" (medición).
 */
(function () {
  var KEY = "octania-consent-v1";

  function read() {
    try {
      var raw = localStorage.getItem(KEY);
      return raw ? JSON.parse(raw) : null;
    } catch (e) { return null; }
  }

  function save(c) {
    c.fecha = new Date().toISOString();
    try { localStorage.setItem(KEY, JSON.stringify(c)); } catch (e) { /* modo privado */ }
    window.dispatchEvent(new CustomEvent("octania-consent", { detail: c }));
  }

  window.octaniaConsent = function () {
    var c = read();
    return {
      ads: !!(c && c.ads),
      measure: !!(c && c.measure),
      decided: !!(c && c.decision)
    };
  };

  var css = document.createElement("style");
  css.textContent = [
    ".oc-banner{position:fixed;left:0;right:0;bottom:0;z-index:9999;background:#0F241C;color:#f6f2e7;font-family:\"Instrument Sans\",\"Segoe UI\",system-ui,Arial,sans-serif;box-shadow:0 -8px 30px rgba(0,0,0,.28);padding:16px 18px}",
    ".oc-banner[hidden]{display:none}",
    ".oc-banner-in{max-width:1040px;margin:0 auto;display:flex;flex-wrap:wrap;gap:12px 20px;align-items:center;justify-content:space-between}",
    ".oc-banner p{margin:0;font-size:13.5px;line-height:1.5;color:#f6f2e7;max-width:640px}",
    ".oc-banner a{color:#D9FF3B;text-decoration:underline;text-underline-offset:2px}",
    ".oc-banner-btns{display:flex;flex-wrap:wrap;gap:8px}",
    ".oc-b-btn{font:inherit;font-size:13.5px;font-weight:650;border-radius:999px;padding:9px 16px;cursor:pointer;border:1px solid #f6f2e7;background:transparent;color:#f6f2e7}",
    ".oc-b-btn.accept{background:#D9FF3B;border-color:#D9FF3B;color:#0F241C}",
    ".oc-b-btn:focus-visible{outline:3px solid #FFB52E;outline-offset:2px}",
    ".oc-panel{max-width:1040px;margin:12px auto 0;border-top:1px solid rgba(246,242,231,.2);padding-top:12px;font-size:13.5px}",
    ".oc-panel label{display:flex;gap:8px;align-items:flex-start;margin:8px 0;cursor:pointer}",
    ".oc-panel input{width:18px;height:18px;margin-top:1px;flex:none}",
    ".oc-panel .oc-b-btn{margin-top:10px}"
  ].join("");
  document.head.appendChild(css);

  function el(tag, attrs, text) {
    var n = document.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    if (text) n.textContent = text;
    return n;
  }

  function build() {
    var banner = el("div", {
      class: "oc-banner", id: "cookieBanner", role: "region",
      "aria-label": "Aviso de cookies"
    });
    var inner = el("div", { class: "oc-banner-in" });
    var text = el("p");
    text.appendChild(document.createTextNode("Usamos almacenamiento técnico para recordar tus preferencias. Solo si lo aceptas, Google AdSense podrá usar cookies para mostrar y medir anuncios. Puedes rechazarlo y seguir usando la web. "));
    var cookieHref = /\/static\//.test(location.pathname) ? "cookies.html" : "static/cookies.html";
    var a = el("a", { href: cookieHref }, "Más información");
    text.appendChild(a);
    inner.appendChild(text);

    var btns = el("div", { class: "oc-banner-btns" });
    var bAccept = el("button", { type: "button", class: "oc-b-btn accept" }, "Aceptar todas");
    var bReject = el("button", { type: "button", class: "oc-b-btn" }, "Rechazar todas");
    var bConfig = el("button", { type: "button", class: "oc-b-btn", "aria-expanded": "false" }, "Configurar");
    btns.appendChild(bAccept);
    btns.appendChild(bReject);
    btns.appendChild(bConfig);
    inner.appendChild(btns);
    banner.appendChild(inner);

    var panel = el("div", { class: "oc-panel", id: "cookiePanel", hidden: "" });
    var l1 = el("label");
    var c1 = el("input", { type: "checkbox", id: "ocAds" });
    var s1 = el("span");
    s1.appendChild(el("strong", null, "Publicidad personalizada. "));
    s1.appendChild(document.createTextNode("Permite a Google mostrar anuncios según tus intereses (cookies de AdSense)."));
    l1.appendChild(c1); l1.appendChild(s1);
    var l2 = el("label");
    var c2 = el("input", { type: "checkbox", id: "ocMeasure" });
    var s2 = el("span");
    s2.appendChild(el("strong", null, "Medición de anuncios. "));
    s2.appendChild(document.createTextNode("Permite medir el rendimiento de los anuncios. Sin él solo se muestran anuncios no personalizados."));
    l2.appendChild(c2); l2.appendChild(s2);
    var bSave = el("button", { type: "button", class: "oc-b-btn accept" }, "Guardar selección");
    panel.appendChild(l1);
    panel.appendChild(l2);
    panel.appendChild(bSave);
    banner.appendChild(panel);
    document.body.appendChild(banner);

    function close() { banner.hidden = true; }

    bAccept.addEventListener("click", function () {
      save({ decision: "all", ads: true, measure: true });
      close();
    });
    bReject.addEventListener("click", function () {
      save({ decision: "rejected", ads: false, measure: false });
      close();
    });
    bConfig.addEventListener("click", function () {
      var open = panel.hidden;
      panel.hidden = !open;
      bConfig.setAttribute("aria-expanded", open ? "true" : "false");
      if (open) {
        var cur = read() || {};
        c1.checked = !!cur.ads;
        c2.checked = !!cur.measure;
      }
    });
    bSave.addEventListener("click", function () {
      var ads = c1.checked, measure = c2.checked;
      save({ decision: "custom", ads: ads, measure: measure });
      close();
    });

    window.octaniaOpenConsent = function () {
      var cur = read() || {};
      c1.checked = !!cur.ads;
      c2.checked = !!cur.measure;
      panel.hidden = false;
      bConfig.setAttribute("aria-expanded", "true");
      banner.hidden = false;
      bAccept.focus();
    };

    document.querySelectorAll("[data-cookie-settings]").forEach(function (n) {
      n.addEventListener("click", function (ev) {
        ev.preventDefault();
        window.octaniaOpenConsent();
      });
    });

    if (read() && read().decision) banner.hidden = true;
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", build);
  else build();
})();
