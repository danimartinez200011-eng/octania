/* Publicidad de Oraculitro (Google AdSense).
 *
 * Solo se carga si la web es pública, window.OCTANIA_ADS tiene un cliente
 * válido (ca-pub-...) y el usuario ha aceptado las cookies publicitarias en
 * el aviso de cookies (consent.js). Sin cliente o sin consentimiento no se
 * pide nada a Google ni se muestra nada.
 * Los bloques (top, mid, bottom) son opcionales: si no hay número de bloque,
 * ese hueco no se rellena.
 */
(function () {
  var cfg = window.OCTANIA_ADS || {};
  var client = String(cfg.client || "").trim();
  if (!/^ca-pub-\d{10,}$/.test(client)) return;
  if (window.OCTANIA_LOCKED) return;

  function hasConsent() {
    try {
      var raw = localStorage.getItem("octania-consent-v1");
      var c = raw ? JSON.parse(raw) : null;
      return !!(c && c.ads === true);
    } catch (e) { return false; }
  }

  var loaded = false;

  function makeSlot(slot) {
    var box = document.createElement("div");
    box.className = "ad-slot";
    box.setAttribute("role", "complementary");
    box.setAttribute("aria-label", "Publicidad");
    var label = document.createElement("span");
    label.className = "ad-label";
    label.textContent = "Publicidad";
    var ins = document.createElement("ins");
    ins.className = "adsbygoogle";
    ins.style.display = "block";
    ins.setAttribute("data-ad-client", client);
    ins.setAttribute("data-ad-slot", String(slot));
    ins.setAttribute("data-ad-format", "auto");
    ins.setAttribute("data-full-width-responsive", "true");
    box.appendChild(label);
    box.appendChild(ins);
    return box;
  }

  function add(slot, anchor, mode) {
    if (!/^\d{6,}$/.test(String(slot || ""))) return;
    var ref = document.querySelector(anchor);
    if (!ref || !ref.parentNode) return;
    var box = makeSlot(slot);
    if (mode === "before") ref.parentNode.insertBefore(box, ref);
    else ref.parentNode.insertBefore(box, ref.nextSibling);
    try { (window.adsbygoogle = window.adsbygoogle || []).push({}); } catch (e) { /* bloqueado */ }
  }

  function place() {
    add(cfg.top, ".lead", "after");
    add(cfg.mid, "#gasolinerasBlock", "after");
    add(cfg.bottom, "footer", "before");
  }

  function load() {
    if (loaded) return;
    loaded = true;
    var script = document.createElement("script");
    script.async = true;
    script.src = "https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=" +
      encodeURIComponent(client);
    script.crossOrigin = "anonymous";
    document.head.appendChild(script);
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", place);
    else place();
  }

  if (hasConsent()) load();
  window.addEventListener("octania-consent", function () {
    if (hasConsent()) load();
  });
})();
