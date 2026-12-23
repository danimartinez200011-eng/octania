/* Acceso privado del sitio estático de OctanIA.
 *
 * Cuando el sitio se genera con clave (window.OCTANIA_LOCKED = true), los
 * datos van cifrados con AES-GCM. La clave viaja en el enlace (#k=...) o se
 * escribe una vez en la pantalla de acceso y se recuerda en el navegador.
 * Sin la clave no se puede leer ningún JSON. En modo servidor no hace nada.
 */
(function () {
  if (!window.OCTANIA_LOCKED) return;

  const SALT = new TextEncoder().encode("octania-static-v1-key-salt");
  const ITERATIONS = 120000;
  const STORE = "octania-key";
  const DATA = new URL("data/", document.baseURI).href;

  let cryptoKey = null;
  let resolveReady = null;
  const ready = new Promise((resolve) => { resolveReady = resolve; });
  let gate = null;

  function hashKey() {
    try {
      const q = new URLSearchParams(String(location.hash || "").replace(/^#/, ""));
      return q.get("k") || q.get("clave") || "";
    } catch (e) {
      return "";
    }
  }

  function savedKey() {
    try { return localStorage.getItem(STORE) || ""; } catch (e) { return ""; }
  }

  function saveKey(key) {
    try { localStorage.setItem(STORE, key); } catch (e) { /* modo privado */ }
  }

  function writeHash(key) {
    try {
      const q = new URLSearchParams(String(location.hash || "").replace(/^#/, ""));
      q.set("k", key);
      history.replaceState(null, "", location.pathname + location.search + "#" + q.toString());
    } catch (e) { /* sin historial */ }
  }

  function buildGate() {
    const el = document.createElement("div");
    el.id = "octaniaGate";
    el.setAttribute("role", "dialog");
    el.setAttribute("aria-modal", "true");
    el.setAttribute("aria-labelledby", "gateTitle");
    el.style.cssText = "position:fixed;inset:0;z-index:99999;display:flex;align-items:center;justify-content:center;padding:24px;background:#f2ebdd;color:#1c1a17;font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;";
    el.innerHTML = `
      <div style="max-width:420px;width:100%;background:#fbf7ef;border:1px solid #d9cdb8;border-radius:14px;padding:28px 26px;box-shadow:0 18px 50px rgba(60,40,10,.14);">
        <p style="margin:0 0 4px;font-size:11px;letter-spacing:.14em;text-transform:uppercase;color:#8a5a2b;">Acceso privado</p>
        <h1 style="margin:0 0 12px;font-size:34px;line-height:1;font-weight:800;letter-spacing:-.02em;color:#1d4738;">Octan<span style="font-weight:300;">IA</span></h1>
        <p style="margin:0 0 18px;font-size:15px;line-height:1.45;color:#4a4339;">Esta previsión es privada. Escribe la clave que te han enviado o abre el enlace completo del correo.</p>
        <form id="gateForm" autocomplete="off">
          <label for="gateKey" style="display:block;font-size:12px;font-weight:600;letter-spacing:.04em;text-transform:uppercase;color:#6b6255;margin-bottom:6px;">Clave</label>
          <input id="gateKey" type="password" autocomplete="current-password" autocapitalize="off" spellcheck="false"
            style="width:100%;box-sizing:border-box;padding:11px 12px;border:1px solid #c9bca6;border-radius:8px;background:#fff;font-size:16px;color:#1c1a17;outline:none;" />
          <button id="gateBtn" type="submit"
            style="width:100%;margin-top:12px;padding:11px 14px;border:0;border-radius:8px;background:#1d4738;color:#fff;font-size:15px;font-weight:700;cursor:pointer;">Entrar</button>
        </form>
        <p id="gateMsg" role="alert" aria-live="polite" style="margin:12px 0 0;min-height:20px;font-size:13px;line-height:1.35;color:#b0472c;"></p>
        <p style="margin:14px 0 0;font-size:12px;line-height:1.4;color:#7b7062;">Si no tienes clave, pídesela a quien te mandó el correo. La clave queda guardada en este navegador.</p>
      </div>`;
    return el;
  }

  function showGate(message, busy) {
    if (!gate) {
      gate = buildGate();
      document.body.appendChild(gate);
      const form = gate.querySelector("#gateForm");
      form.addEventListener("submit", (ev) => {
        ev.preventDefault();
        const input = gate.querySelector("#gateKey");
        const btn = gate.querySelector("#gateBtn");
        const pass = String(input.value || "").trim();
        if (!pass) { setMsg("Escribe la clave."); return; }
        btn.disabled = true;
        btn.textContent = "Comprobando…";
        setMsg("Comprobando la clave…", false);
        unlock(pass)
          .then(() => { input.value = ""; })
          .catch((err) => {
            setMsg(err && err.name === "OperationError"
              ? "La clave no es correcta. Revisa el enlace o pide la clave otra vez."
              : (err && err.message === "sin-crypto"
                ? "Este navegador no permite abrir el acceso privado."
                : "No se pudo comprobar la clave. Revisa la conexión."), false);
            input.select();
          })
          .finally(() => { btn.disabled = false; btn.textContent = "Entrar"; });
      });
    }
    if (document.body.firstChild !== gate) document.body.insertBefore(gate, document.body.firstChild);
    gate.hidden = false;
    gate.style.display = "flex";
    document.body.style.overflow = "hidden";
    for (const child of Array.from(document.body.children)) {
      if (child !== gate) child.style.visibility = "hidden";
    }
    setMsg(message || "", busy);
    if (!busy) {
      setTimeout(() => {
        const input = gate && gate.querySelector("#gateKey");
        if (input && !input.value) input.focus();
      }, 30);
    }
  }

  function setMsg(text, busy) {
    if (!gate) return;
    const msg = gate.querySelector("#gateMsg");
    if (msg) {
      msg.textContent = text || "";
      msg.style.color = busy ? "#4a4339" : "#b0472c";
    }
  }

  function hideGate() {
    if (gate) {
      gate.hidden = true;
      gate.style.display = "none";
    }
    document.body.style.overflow = "";
    for (const child of Array.from(document.body.children)) {
      if (child !== gate) child.style.visibility = "";
    }
  }

  async function deriveKey(pass) {
    if (!window.crypto || !window.crypto.subtle) {
      const err = new Error("sin-crypto");
      throw err;
    }
    const base = await crypto.subtle.importKey(
      "raw", new TextEncoder().encode(pass), "PBKDF2", false, ["deriveKey"]);
    return crypto.subtle.deriveKey(
      { name: "PBKDF2", salt: SALT, iterations: ITERATIONS, hash: "SHA-256" },
      base, { name: "AES-GCM", length: 256 }, false, ["decrypt"]);
  }

  async function decryptWith(key, buf) {
    const bytes = new Uint8Array(buf);
    if (bytes.length < 13) throw new Error("datos incompletos");
    return crypto.subtle.decrypt(
      { name: "AES-GCM", iv: bytes.slice(0, 12) }, key, bytes.slice(12));
  }

  async function unlock(pass) {
    const key = await deriveKey(pass);
    // Comprueba la clave contra el primer fichero; si descifra, es válida.
    const r = await fetch(DATA + "scopes.json.enc", { cache: "no-store" });
    if (!r.ok) throw new Error("sin datos");
    const plain = await decryptWith(key, await r.arrayBuffer());
    JSON.parse(new TextDecoder().decode(plain));
    cryptoKey = key;
    saveKey(pass);
    writeHash(pass);
    hideGate();
    if (resolveReady) { resolveReady(); resolveReady = null; }
  }

  window.OctaniaGate = {
    ready,
    decrypt(buf) {
      if (!cryptoKey) return Promise.reject(new Error("bloqueado"));
      return decryptWith(cryptoKey, buf);
    },
  };

  async function init() {
    if (!window.crypto || !window.crypto.subtle) {
      showGate("Este navegador no permite abrir el acceso privado. Prueba con otro navegador o abre el enlace con https.", false);
      return;
    }
    // La clave del enlace no se guarda hasta comprobarla; así un enlace
    // equivocado no borra la clave buena que ya hubiera en el navegador.
    let key = hashKey();
    if (!key) key = savedKey();
    if (!key) {
      showGate("Escribe la clave que te han enviado por correo.", false);
      return;
    }
    showGate("Comprobando la clave…", true);
    try {
      await unlock(key);
    } catch (err) {
      if (err && err.name === "OperationError") {
        try { if (localStorage.getItem(STORE) === key) localStorage.removeItem(STORE); } catch (e) { /* nada */ }
        showGate("La clave de este enlace no es correcta. Escribe la clave que te han enviado.", false);
      } else {
        showGate("No se pudo comprobar la clave. Revisa la conexión e inténtalo otra vez.", false);
      }
    }
  }

  init();
})();
