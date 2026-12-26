/* Acceso privado del sitio estático de Oraculitro.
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

  const GATE_MARK = `<svg class="gate-mark" viewBox="0 0 512 512" aria-hidden="true">
    <rect width="512" height="512" rx="120" fill="#0F241C"/>
    <circle cx="244" cy="276" r="112" fill="none" stroke="#F5F1E6" stroke-width="54" stroke-dasharray="602.1 101.6"/>
    <line x1="252" y1="268" x2="344" y2="176" stroke="#D9FF3B" stroke-width="26" stroke-linecap="round"/>
    <circle cx="244" cy="276" r="20" fill="#F5F1E6"/>
    <path d="M388 68 Q395 123 450 130 Q395 137 388 192 Q381 137 326 130 Q381 123 388 68 Z" fill="#FFB52E"/>
    <path d="M388 101 Q391 127 417 130 Q391 133 388 159 Q385 133 359 130 Q385 127 388 101 Z" fill="#F5F1E6" fill-opacity=".92"/>
    <circle cx="438" cy="84" r="9" fill="#FFB52E"/>
  </svg>`;

  function buildGate() {
    const el = document.createElement("div");
    el.id = "octaniaGate";
    el.className = "octania-gate";
    el.setAttribute("role", "dialog");
    el.setAttribute("aria-modal", "true");
    el.setAttribute("aria-labelledby", "gateTitle");
    el.innerHTML = `
      <div class="gate-card">
        <div class="gate-brand">
          ${GATE_MARK}
          <div>
            <span class="gate-word">Oracu<span>litro</span></span>
            <span class="gate-sub">gasolina con vista al futuro</span>
          </div>
        </div>
        <p class="gate-kicker">Acceso privado</p>
        <p class="gate-title" id="gateTitle">Tu gasolina,<br><em>solo para ti.</em></p>
        <p class="gate-text">Esta previsión es privada. Escribe la clave que te han enviado por correo o abre el enlace completo. La clave queda guardada en este navegador para la próxima vez.</p>
        <form id="gateForm" autocomplete="off">
          <label for="gateKey">Clave de acceso</label>
          <input id="gateKey" class="gate-input" type="password" autocomplete="current-password" autocapitalize="off" spellcheck="false" placeholder="Escribe tu clave" />
          <button id="gateBtn" class="gate-btn" type="submit">Entrar y ver mi precio</button>
        </form>
        <p id="gateMsg" class="gate-msg" role="alert" aria-live="polite"></p>
        <p class="gate-help">Si no tienes clave, pídesela a quien te mandó el correo.</p>
        <div class="gate-foot"><span class="gate-dot"></span>Datos cifrados · gratis · sin registro</div>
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
          .finally(() => { btn.disabled = false; btn.textContent = "Entrar y ver mi precio"; });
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
      msg.style.color = busy ? "#435249" : "#c2411f";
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

  window.OraculitroGate = {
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
