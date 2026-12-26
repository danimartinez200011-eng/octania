const state = {
  fuel: "g95e5",
  scope: "nacional",
  zona: null,
  horizon: 14,
  data: null,
  zone: null,        // gasolineras o resumen de comunidades de la zona elegida
  zoneFor: null,     // "fuel|scope|zona" de esos datos
  shown: 0,
  search: "",
  sort: "price",
  only24h: false,
  stationId: null,
  status: null,
  accuracy: null,
  installPrompt: null,
  mapMode: "zone",   // "zone" = gasolineras de la zona; "nearby" = cerca de mí
  mapReady: false,
  map: null,
  markers: null,
  userMarker: null,
  mapFilterSig: "",
  nearby: null,
  nearbyPos: null,
};

let modalMap = null;

let loadSeq = 0;
let zoneSeq = 0;
let stationSeq = 0;
let lastFocus = null;

const $ = (id) => document.getElementById(id);
const eur = (v) => (v == null ? "—" : v.toFixed(3).replace(".", ",") + " €");
const num1 = (v) => (v == null ? "—" : v.toFixed(1).replace(".", ","));
const sign = (v) => {
  if (v == null || !isFinite(v)) return "—";
  const r = Math.abs(v) < 0.0005 ? 0 : v;
  return (r > 0 ? "+" : "") + r.toFixed(3).replace(".", ",");
};
const pctTxt = (v) => {
  if (v == null || !isFinite(v)) return "—";
  const r = Math.abs(v) < 0.05 ? 0 : v;
  return (r > 0 ? "+" : "") + r.toFixed(1).replace(".", ",");
};
const expPrice = (s) => (s.pred_expected != null ? s.pred_expected : s.pred);
const expChange = (s) => (s.expected_change != null ? s.expected_change : s.pred_change);
const PAGE = 150;
const norm = (s) => String(s == null ? "" : s)
  .normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
const TILES = "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png";
const TILES_ATTR = '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>';
const fmtDist = (km) => (km == null ? "—"
  : km < 1 ? Math.round(km * 1000) + " m" : km.toFixed(1).replace(".", ",") + " km");

const HLABEL = { 1: "Mañana", 2: "Pasado", 3: "En 3 días", 7: "En 1 semana", 14: "En 2 semanas" };
const SEGMENT = { abanderada: "Abanderada", low_cost: "Low-cost", hipermercado: "Hipermercado",
  cooperativa: "Cooperativa", independiente: "Independiente" };

const fmtDate = (iso, short = false) => {
  const d = new Date(iso + "T00:00:00");
  if (!iso || isNaN(d)) return "—";
  return d.toLocaleDateString("es-ES", short
    ? { day: "numeric", month: "short" }
    : { day: "numeric", month: "long", year: "numeric" });
};

const fmtNum = (v, digits = 2) => (v == null || !isFinite(v) ? "—"
  : Number(v).toLocaleString("es-ES", { minimumFractionDigits: digits, maximumFractionDigits: digits }));

const fmtWhen = (iso) => {
  if (!iso) return "—";
  const d = new Date(iso);
  if (isNaN(d)) return "—";
  return d.toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit" });
};

const zoneKey = () => `${state.fuel}|${state.scope}|${state.zona || ""}`;

const fmtAgo = (iso) => {
  if (!iso) return "—";
  const d = new Date(iso);
  if (isNaN(d)) return "—";
  const min = Math.max(0, Math.round((Date.now() - d.getTime()) / 60000));
  if (min < 1) return "ahora";
  if (min < 60) return `hace ${min} min`;
  const h = Math.round(min / 60);
  if (h < 24) return `hace ${h} h`;
  return `hace ${Math.round(h / 24)} d`;
};

/* Enlace directo: la vista actual queda en la barra de direcciones. */
function syncUrl() {
  try {
    const q = new URLSearchParams();
    if (state.fuel !== "g95e5") q.set("combustible", state.fuel);
    if (state.scope !== "nacional" && state.zona) q.set("zona", `${state.scope}:${state.zona}`);
    if (state.horizon !== 14) q.set("plazo", String(state.horizon));
    if (state.stationId) q.set("estacion", state.stationId);
    const qs = q.toString();
    history.replaceState(null, "", location.pathname + (qs ? "?" + qs : "") + (location.hash || ""));
  } catch (e) { /* sin historial */ }
}

function readUrl(scopes) {
  try {
    const q = new URLSearchParams(location.search);
    const fuel = q.get("combustible");
    if (fuel && scopes.fuels.some((f) => f.code === fuel)) state.fuel = fuel;
    const zona = q.get("zona");
    if (zona && zona.includes(":")) {
      const [kind, slug] = zona.split(":");
      if (kind === "ccaa" && scopes.ccaa.some((c) => c.slug === slug)) {
        state.scope = "ccaa"; state.zona = slug;
      }
      if (kind === "provincia" && scopes.provinces.some((p) => p.slug === slug)) {
        state.scope = "provincia"; state.zona = slug;
      }
    }
    const plazo = Number(q.get("plazo"));
    if ([1, 2, 3, 7, 14].includes(plazo)) state.horizon = plazo;
    const est = q.get("estacion");
    if (est) state.stationId = est;
  } catch (e) { /* URL limpia */ }
}

/* --------------------------------------------------------------- tema */
function currentTheme() {
  return document.documentElement.dataset.theme === "dark" ? "dark" : "light";
}

function applyTheme(theme, persist = true) {
  const isDark = theme === "dark";
  if (isDark) document.documentElement.dataset.theme = "dark";
  else delete document.documentElement.dataset.theme;
  try { if (persist) localStorage.setItem("octania-theme", theme); } catch (e) {}
  const btn = $("themeToggle");
  if (btn) {
    btn.setAttribute("aria-pressed", String(isDark));
    btn.setAttribute("aria-label", isDark ? "Activar modo día" : "Activar modo noche");
    const icon = btn.querySelector(".theme-icon");
    const label = btn.querySelector(".theme-label");
    if (icon) icon.textContent = isDark ? "☀" : "☾";
    if (label) label.textContent = isDark ? "Día" : "Noche";
  }
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", isDark ? "#0d1512" : "#f7f4ed");
  if (state.data) drawChart(state.data);
  applyMapTheme();
}

function initTheme() {
  applyTheme(currentTheme(), false);
  const btn = $("themeToggle");
  if (btn) btn.onclick = () => applyTheme(currentTheme() === "dark" ? "light" : "dark");
  if (window.matchMedia) {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    if (mq.addEventListener) {
      mq.addEventListener("change", (ev) => {
        let saved = null;
        try { saved = localStorage.getItem("octania-theme"); } catch (e) {}
        if (!saved) applyTheme(ev.matches ? "dark" : "light", false);
      });
    }
  }
}

/* ------------------------------------------------------------- arranque */
async function boot() {
  try {
    const s = await (await fetch("/api/scopes")).json();
    readUrl(s);
    const tabs = $("fuelTabs");
    tabs.innerHTML = "";
    s.fuels.forEach((f) => {
      const b = document.createElement("button");
      b.className = "tab";
      b.type = "button";
      b.role = "tab";
      b.textContent = f.label;
      b.setAttribute("aria-selected", String(f.code === state.fuel));
      b.onclick = () => {
        state.fuel = f.code;
        [...tabs.children].forEach((c) => c.setAttribute("aria-selected", "false"));
        b.setAttribute("aria-selected", "true");
        syncUrl();
        load();
        loadAccuracy();
      };
      tabs.appendChild(b);
    });

    const sel = $("scope");
    sel.innerHTML = '<option value="nacional">Toda España</option>';

    const gCcaa = document.createElement("optgroup");
    gCcaa.label = "Comunidades autónomas";
    (s.ccaa || []).forEach((c) => {
      const o = document.createElement("option");
      o.value = "ccaa:" + c.slug;
      o.textContent = c.name;
      gCcaa.appendChild(o);
    });
    sel.appendChild(gCcaa);

    const gProv = document.createElement("optgroup");
    gProv.label = "Provincias";
    (s.provinces || []).forEach((p) => {
      const o = document.createElement("option");
      o.value = "provincia:" + p.slug;
      o.textContent = p.name;
      gProv.appendChild(o);
    });
    sel.appendChild(gProv);

    sel.value = state.scope === "nacional" ? "nacional" : state.scope + ":" + state.zona;
    sel.onchange = () => {
      if (sel.value === "nacional") {
        state.scope = "nacional";
        state.zona = null;
      } else {
        const [kind, slug] = sel.value.split(":");
        state.scope = kind;
        state.zona = slug;
      }
      syncUrl();
      load();
    };

    $("stationSearch").oninput = (e) => {
      state.search = norm(e.target.value.trim());
      state.shown = PAGE;
      renderZone();
    };
    $("stationSort").onchange = (e) => {
      state.sort = e.target.value;
      state.shown = PAGE;
      renderZone();
    };
    $("only24h").onchange = (e) => {
      state.only24h = e.target.checked;
      state.shown = PAGE;
      renderZone();
    };
    $("moreStations").onclick = () => {
      state.shown += PAGE * 2;
      renderZone();
    };
    if ($("nearMe")) $("nearMe").onclick = findNearby;
    if ($("nearbyReset")) $("nearbyReset").onclick = () => {
      hideNearby();
      state.mapMode = "zone";
      state.mapFilterSig = "";
      renderZone();
    };
  } catch (e) {
    console.error(e);
  }
  await load();
  if (state.stationId) openStation(state.stationId);
  loadLive().then(loadStatus);
  loadAccuracy();
  startTimers();
}

let liveTimer = null;
let autoTimer = null;
let statusTimer = null;
let accuracyTimer = null;
let lastAuto = Date.now();

function startTimers() {
  if (window.OCTANIA_STATIC) return; // sitio estático: los datos no cambian en caliente
  if (liveTimer) clearInterval(liveTimer);
  if (autoTimer) clearInterval(autoTimer);
  if (statusTimer) clearInterval(statusTimer);
  if (accuracyTimer) clearInterval(accuracyTimer);
  liveTimer = setInterval(loadLive, 60000);
  autoTimer = setInterval(autoRefresh, 10 * 60 * 1000);
  statusTimer = setInterval(loadStatus, 60000);
  accuracyTimer = setInterval(loadAccuracy, 5 * 60 * 1000);
}

async function loadStatus() {
  try {
    const r = await fetch("/api/status");
    if (!r.ok) return;
    state.status = await r.json();
    renderStatus();
  } catch (e) { /* se reintenta en el siguiente ciclo */ }
}

function renderStatus() {
  const host = $("statusBar");
  const s = state.status;
  if (!host || !s) return;
  const p = s.prices || {}, n = s.news || {}, m = s.market || {};
  const mod = s.model || {}, sch = s.scheduler || {};
  const chip = (label, value, cls = "") =>
    `<span class="status-chip ${cls}"><i class="status-dot" aria-hidden="true"></i><b>${esc(label)}</b> ${esc(value)}</span>`;
  const parts = [];
  parts.push(chip("Precios oficiales",
    p.fecha ? `${fmtDate(p.fecha, true)} · ${fmtNum(p.estaciones, 0)} estaciones` : "sin datos",
    p.disponible ? "ok" : "warn"));
  parts.push(chip("Prensa", `${n.n || 0} titulares · ${fmtAgo(n.fetched_at)}`, n.n ? "ok" : "warn"));
  const marketState = m.stale ? "respaldo diario" : (window.OCTANIA_STATIC ? "último cálculo" : "en vivo");
  parts.push(chip("Mercado",
    m.fetched_at ? `${marketState} · ${fmtAgo(m.fetched_at)}` : "sin conexión",
    m.ok ? "ok" : "warn"));
  const dias = (s.history && s.history.dias) || mod.dias || 0;
  parts.push(chip("Modelo", `${dias} días de historia · ${fmtAgo(mod.updated_at)}`,
    dias ? "ok" : "warn"));
  if (window.OCTANIA_STATIC) {
    const st = s.static || {};
    const built = st.built_at
      ? `${fmtDate(String(st.built_at).slice(0, 10), true)} · ${fmtWhen(st.built_at)}` : "—";
    parts.push(chip("Actualización", `cada 4 horas · versión del ${built}`, "ok"));
  } else {
    parts.push(chip("Actualización",
      sch.enabled ? `automática cada ${fmtNum(sch.interval_minutes, 0)} min` : "manual",
      sch.enabled ? "ok" : "warn"));
  }
  host.innerHTML = parts.join("");
}

async function loadAccuracy() {
  try {
    const r = await fetch("/api/accuracy");
    if (!r.ok) return;
    state.accuracy = await r.json();
    renderLiveLearn();
  } catch (e) { /* sin datos aún */ }
}

function renderLiveLearn() {
  const host = $("liveLearn");
  const a = state.accuracy;
  if (!host || !a) return;
  if (window.OCTANIA_STATIC) {
    host.innerHTML = `<h3>Aprendizaje</h3><p class="hint">En esta versión estática no se guardan predicciones propias. El acierto publicado arriba sale de la validación caminante con datos históricos.</p>`;
    return;
  }
  const f = a[state.fuel] || {};
  const n = f.n || 0;
  if (!n) {
    host.innerHTML = `<h3>Aprendizaje en vivo</h3><p class="hint">${esc(f.note || "Aún no hay predicciones comprobadas para este combustible.")}</p>`;
    return;
  }
  host.innerHTML = `<h3>Aprendizaje en vivo</h3>
    <div class="learn-grid">
      <div><b>${n}</b><span>previsiones ya comprobadas</span></div>
      <div><b>${num1(f.hit2)} %</b><span>a ±2 céntimos</span></div>
      <div><b>${eur(f.mae).replace(" €", "")} €</b><span>error medio por litro</span></div>
      <div><b>${f.direction_acc == null ? "—" : num1(f.direction_acc) + " %"}</b><span>dirección cuando se moja</span></div>
    </div>
    <p class="hint">Predicciones guardadas por esta app y comparadas con el precio real cuando llegó su fecha. Se actualiza sola.</p>`;
}

async function loadLive() {
  try {
    const r = await fetch("/api/live");
    if (!r.ok) throw new Error("sin mercado");
    renderLive(await r.json());
  } catch (e) {
    const t = $("ticker");
    const badge = window.OCTANIA_STATIC ? "ÚLTIMA ACTUALIZACIÓN" : "EN VIVO";
    if (t) t.innerHTML = `<span class="tape-live"><i class="live-dot" aria-hidden="true"></i>${badge}</span><span class="tape-item">Mercado sin conexión · reintentando</span>`;
  }
}

async function autoRefresh() {
  if (window.OCTANIA_STATIC) return;
  if (document.hidden) return;
  try {
    await fetch("/api/news?force=1");
    await load();
    await loadLive();
    await Promise.all([loadStatus(), loadAccuracy()]);
    lastAuto = Date.now();
  } catch (e) { /* se reintenta en el siguiente ciclo */ }
}

/* --------------------------------------------------------------- carga */
async function load() {
  const seq = ++loadSeq;
  document.body.classList.add("loading");
  state.zone = null;
  state.zoneFor = null;
  state.shown = PAGE;
  state.mapMode = "zone";
  state.mapFilterSig = "";
  hideNearby();
  $("stationsMeta").textContent = "Calculando la previsión de la zona…";
  const q = new URLSearchParams({ fuel: state.fuel, scope: state.scope });
  if (state.scope === "ccaa") q.set("ccaa", state.zona);
  if (state.scope === "provincia") q.set("provincia", state.zona);
  try {
    const r = await fetch("/api/forecast?" + q.toString());
    if (!r.ok) {
      const err = await r.json().catch(() => ({}));
      throw new Error(err.detail || "No se pudo calcular la previsión.");
    }
    const data = await r.json();
    if (seq !== loadSeq) return;
    state.data = data;
    render(state.data);
    await loadZone();
  } catch (e) {
    if (seq !== loadSeq) return;
    $("asof").textContent = "Error: " + e.message;
    $("stationsMeta").textContent = "No se pudo cargar la zona.";
  } finally {
    if (seq === loadSeq) document.body.classList.remove("loading");
  }
}

async function loadZone() {
  const seq = ++zoneSeq;
  const key = zoneKey();
  const q = new URLSearchParams({ fuel: state.fuel, scope: state.scope,
    horizon: String(state.horizon) });
  if (state.scope === "ccaa") q.set("ccaa", state.zona);
  if (state.scope === "provincia") q.set("provincia", state.zona);
  $("stationsMeta").textContent = "Cargando las gasolineras de la zona…";
  try {
    const url = state.scope === "nacional"
      ? "/api/regions?fuel=" + q.get("fuel")
      : "/api/stations?" + q.toString();
    const r = await fetch(url);
    if (!r.ok) throw new Error("sin gasolineras");
    const data = await r.json();
    if (seq !== zoneSeq || key !== zoneKey()) return;
    state.zone = data;
    state.zoneFor = key;
    state.shown = PAGE;
    renderZone();
  } catch (e) {
    if (seq !== zoneSeq || key !== zoneKey()) return;
    $("stationsMeta").textContent = "No se pudieron cargar las gasolineras de la zona.";
    $("stationsTable").hidden = true;
    $("regionsTable").hidden = true;
  }
}

/* --------------------------------------------------------------- render */
function render(d) {
  $("asof").innerHTML = `${esc(d.label)}<br>${esc(d.zona_nombre)} · datos del ${fmtDate(d.as_of)}`;

  $("current").textContent = eur(d.current);
  $("currentSub").textContent = "euros por litro · media de gasolineras";

  renderChips(d);
  renderHero(d);
  renderTable(d);
  drawChart(d);
  renderStats(d);
  renderDrivers(d.drivers);
  renderNews(d.news);
  renderSources(d.sources);
}

function renderChips(d) {
  const host = $("horizons");
  host.innerHTML = "";
  d.points.forEach((p) => {
    const b = document.createElement("button");
    b.className = "hchip";
    b.type = "button";
    b.textContent = HLABEL[p.horizon] || `${p.horizon} días`;
    b.setAttribute("aria-pressed", String(p.horizon === state.horizon));
    b.onclick = () => {
      state.horizon = p.horizon;
      syncUrl();
      render(d);
      renderZone();
    };
    host.appendChild(b);
  });
}

function renderHero(d) {
  const p = d.points.find((x) => x.horizon === state.horizon) || d.points[d.points.length - 1];
  $("f14label").textContent = `${HLABEL[p.horizon] || p.horizon + " días"} · ${fmtDate(p.date)}`;
  $("pred14").textContent = eur(p.yhat);

  const cls = p.direction === "sube" ? "up" : p.direction === "baja" ? "down" : "flat";
  const arrow = cls === "up" ? "▲" : cls === "down" ? "▼" : "■";
  const g = p.gate || {};
  $("delta14").className = "delta " + cls;
  $("delta14").textContent = `${arrow} ${sign(p.change)} € · ${pctTxt(p.change_pct)} %`
    + (cls === "flat" ? " · se queda igual" : "");
  $("band14").textContent = `Banda del 90 %: ${p.lo.toFixed(3).replace(".", ",")} – ${eur(p.hi)}`
    + (g.accuracy != null ? ` · acierto ${num1(g.accuracy)} %` : "");

  const reco = d.recommendation;
  $("recoCard").dataset.action = reco.action;
  $("recoLabel").textContent = reco.label;
  $("recoText").textContent = reco.text;
}

function renderTable(d) {
  $("plazos").innerHTML = d.points.map((p) => {
    const m = d.metrics[String(p.horizon)] || {};
    const g = p.gate || {};
    const cls = p.change > 0.005 ? "up" : p.change < -0.005 ? "down" : "";
    const word = p.direction === "sube" ? "Sube" : p.direction === "baja" ? "Baja" : "Se queda igual";
    const acc = Math.round(g.coverage_pct || 0) + " % de días · " + num1(g.accuracy) + " %";
    return `<tr data-h="${p.horizon}" aria-selected="${p.horizon === state.horizon}">
      <td>${HLABEL[p.horizon] || p.horizon + " días"}</td>
      <td>${fmtDate(p.date, true)}</td>
      <td><b>${eur(p.yhat)}</b></td>
      <td class="${cls}">${sign(p.change)} €${p.direction === "igual" ? '<span class="flat-note">Se queda igual</span>' : ""}</td>
      <td>${p.lo.toFixed(3).replace(".", ",")} – ${p.hi.toFixed(3).replace(".", ",")}</td>
      <td>${num1(m.mape)} %</td>
      <td title="${esc(acc)}">${word}${p.direction === "igual" ? "" : " · " + num1(g.accuracy) + " %"}</td>
    </tr>`;
  }).join("");

  [...$("plazos").querySelectorAll("tr")].forEach((tr) => {
    tr.onclick = () => {
      state.horizon = Number(tr.dataset.h);
      syncUrl();
      render(d);
      renderZone();
    };
  });
}

/* ------------------------------------------------- gasolineras por zona */
function renderZone() {
  const z = state.zone;
  const d = state.data;
  if (!d) return;
  // Si está activo «cerca de mí» y cambia el plazo, se recalcula la lista cercana.
  if (state.mapMode === "nearby" && state.nearbyPos && state.nearby
      && state.nearby.horizon !== state.horizon) {
    loadNearby(state.nearbyPos.lat, state.nearbyPos.lng, true);
  }
  if (!z || state.zoneFor !== zoneKey()) return;
  if (!z.stations && !z.ccaa) { $("mapPanel").hidden = true; return; }

  if (z.scope === "nacional" || z.ccaa) {
    renderRegions(z);
    return;
  }
  // La corrección de cada gasolinera depende del plazo: se pide la del plazo elegido.
  if (z.horizon !== state.horizon) {
    $("stationsMeta").textContent = "Calculando la previsión de cada gasolinera…";
    loadZone();
    return;
  }
  $("regionsTable").hidden = true;
  $("stationsTable").hidden = false;

  const point = d.points.find((p) => p.horizon === state.horizon) || d.points[d.points.length - 1];
  const change = point.change;
  $("predHead").textContent = `${HLABEL[point.horizon] || point.horizon + " días"} · ${fmtDate(point.date, true)}`;
  renderZoneFacts(z.stations, z, change);

  const find = state.search;
  let rows = z.stations.filter((s) => {
    if (state.only24h && !/24\s*h/i.test(s.horario || "")) return false;
    if (!find) return true;
    return norm(s.rotulo + " " + s.direccion + " " + s.localidad + " " + s.cp + " " + s.provincia)
      .includes(find);
  });
  if (state.mapMode !== "nearby") renderMap(rows, z);
  if (state.sort === "localidad") {
    rows = rows.slice().sort((a, b) => a.localidad.localeCompare(b.localidad, "es")
      || a.price - b.price);
  } else if (state.sort === "rotulo") {
    rows = rows.slice().sort((a, b) => a.rotulo.localeCompare(b.rotulo, "es")
      || a.price - b.price);
  } else if (state.sort === "drop") {
    rows = rows.slice().sort((a, b) => expChange(a) - expChange(b)
      || a.price - b.price);
  } else if (state.sort === "pred") {
    rows = rows.slice().sort((a, b) => expPrice(a) - expPrice(b) || a.price - b.price);
  } else if (state.sort === "pdown") {
    rows = rows.slice().sort((a, b) => (b.prob_down || 0) - (a.prob_down || 0) || a.price - b.price);
  } else if (state.sort === "pup") {
    rows = rows.slice().sort((a, b) => (b.prob_up || 0) - (a.prob_up || 0) || a.price - b.price);
  }

  const slice = rows.slice(0, state.shown);
  $("stations").innerHTML = slice.map((s) => {
    const pred = s.pred != null ? s.pred : s.price + change;
    const pexp = expPrice(s);
    const echange = expChange(s);
    const own = s.adj || 0;
    const pct = (pexp / s.price - 1) * 100;
    const cls = echange > 0.0005 ? "up" : echange < -0.0005 ? "down" : "";
    const propia = Math.abs(own) >= 0.0005
      ? ` · propia ${sign(own)} €` : "";
    const modeNote = Math.abs(pexp - pred) >= 0.0005
      ? `<span class="addr">más probable ${eur(pred)}</span>` : "";
    return `<tr data-id="${esc(s.id)}" tabindex="0" title="Pulsa para ver su predicción a medida">
      <td><b>${esc(s.rotulo || "Sin rótulo")}</b><span class="addr">${esc(s.direccion)}</span></td>
      <td>${esc(s.localidad)}
        <span class="addr">${esc(s.provincia)}${s.cp ? " · " + esc(s.cp) : ""}</span></td>
      <td><b>${eur(s.price)}</b></td>
      <td class="${cls}">${eur(pexp)}${modeNote}</td>
      <td class="${cls}">${sign(echange)} €<span class="addr">${pctTxt(pct)} %${propia}</span></td>
      <td>${probCell(s)}</td>
    </tr>`;
  }).join("");
  [...$("stations").querySelectorAll("tr")].forEach((tr) => {
    tr.onclick = () => openStation(tr.dataset.id);
    tr.onkeydown = (ev) => {
      if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); openStation(tr.dataset.id); }
    };
  });

  const acc = z.accuracy != null ? ` El listón acierta el ${num1(z.accuracy)} % de las veces.` : "";
  const sm = z.station_model || {};
  const conModelo = (z.stations || []).filter((s) => s.prob_up != null).length;
  const propio = sm.con_modelo && conModelo
    ? ` Cada una tiene su propio precio esperado, su precio más probable y sus probabilidades (baja / igual / sube); ${fmtNum(conModelo, 0)} con modelo.`
    : "";
  const acc3 = sm.accuracy3 != null
    ? ` En prueba acierta baja/igual/sube el ${num1(sm.accuracy3)} % de las veces`
      + (sm.base_majority != null ? ` (la clase más frecuente sola acierta el ${num1(sm.base_majority)} %).` : ".") : "";
  const alta = sm.alta_conf_accuracy != null
    ? ` El clasificador bruto daba 85 % o más en el ${num1(sm.alta_conf_pct)} % de los casos y su acierto medido era ${num1(sm.alta_conf_accuracy)} %; las probabilidades que se muestran ya están ajustadas a ese acierto real.` : "";
  const filtrado = !!(find || state.only24h);
  const cuenta = filtrado
    ? `${fmtNum(rows.length, 0)} de ${fmtNum(z.stations.length, 0)}`
    : fmtNum(rows.length, 0);
  $("stationsMeta").innerHTML = `<b>${esc(z.zona_nombre)}</b> · ${cuenta} gasolineras con ${esc(z.label.toLowerCase())}`
    + ` · precio oficial del ${fmtDate(z.updated)}`
    + (z.mean != null ? ` · media ${eur(z.mean)}` : "")
    + ` · cambio de la zona ${sign(change)} €/l. ${propio}${acc3}${alta}${acc}`;
  $("stationsHint").textContent = z.aviso;
  $("moreStations").hidden = rows.length <= state.shown;
  $("moreStations").textContent = `Ver más gasolineras (${state.shown} de ${rows.length})`;
}

function probCell(s) {
  if (s.prob_down == null) return '<span class="hint">—</span>';
  const d = Math.round(s.prob_down), e = Math.round(s.prob_stay), u = Math.round(s.prob_up);
  return `<div class="probs" title="Probabilidad estimada por el modelo de árboles. Confianza ${s.confidence || 0} % (${esc(s.confidence_label || "")})">
    <div class="pstack"><i class="pd" style="width:${d}%"></i><i class="pe" style="width:${e}%"></i><i class="pu" style="width:${u}%"></i></div>
    <div class="plabels"><span class="down">↓ ${d}%</span> <span class="flat">= ${e}%</span> <span class="up">↑ ${u}%</span></div>
  </div>`;
}

function renderZoneFacts(stations, z, change) {
  const host = $("zoneFacts");
  if (!host) return;
  if (!stations || !stations.length) { host.hidden = true; host.innerHTML = ""; return; }
  const sorted = stations.slice().sort((a, b) => a.price - b.price);
  const cheap = sorted[0], dear = sorted[sorted.length - 1];
  const save = (dear.price - cheap.price) * 50;
  const drop = stations.slice().sort((a, b) => expChange(a) - expChange(b))[0];
  host.hidden = false;
  host.innerHTML = `
    <div class="fact"><span>Más barata</span><b>${eur(cheap.price)}</b><em>${esc(cheap.rotulo || "Sin rótulo")} · ${esc(cheap.localidad)}</em></div>
    <div class="fact"><span>Más cara</span><b>${eur(dear.price)}</b><em>${esc(dear.rotulo || "Sin rótulo")} · ${esc(dear.localidad)}</em></div>
    <div class="fact"><span>Diferencia</span><b>${eur(dear.price - cheap.price)}</b><em>${fmtNum(save, 2)} € en un depósito de 50 L</em></div>
    <div class="fact"><span>Mayor bajada esperada</span><b>${sign(expChange(drop))} €</b><em>${esc(drop.rotulo || "Sin rótulo")} · ${esc(drop.localidad || drop.provincia)}</em></div>`;
}

async function openStation(id) {
  if (!id) return;
  const modal = $("stationModal");
  const body = $("modalBody");
  const seq = ++stationSeq;
  state.stationId = id;
  syncUrl();
  if (modal.hidden) lastFocus = document.activeElement;
  modal.hidden = false;
  document.body.classList.add("modal-open");
  body.innerHTML = '<p class="hint">Calculando el análisis de esta gasolinera…</p>';
  const closeBtn = $("modalClose");
  if (closeBtn) closeBtn.focus();
  const q = new URLSearchParams({ fuel: state.fuel, horizon: String(state.horizon), scope: state.scope });
  if (state.zona) q.set("zona", state.zona);
  try {
    const r = await fetch(`/api/station/${encodeURIComponent(id)}?` + q.toString());
    if (!r.ok) {
      const err = await r.json().catch(() => ({}));
      throw new Error(err.detail || "No se pudo cargar la gasolinera.");
    }
    const data = await r.json();
    if (seq !== stationSeq) return;
    renderStation(data);
  } catch (e) {
    if (seq !== stationSeq) return;
    body.innerHTML = `<p class="hint">Error: ${esc(e.message)}</p>`;
  }
}

function destroyModalMap() {
  if (modalMap) {
    try { modalMap.remove(); } catch (e) { /* ya estaba cerrado */ }
    modalMap = null;
  }
}

function closeStation() {
  stationSeq++;
  destroyModalMap();
  $("stationModal").hidden = true;
  document.body.classList.remove("modal-open");
  state.stationId = null;
  syncUrl();
  if (lastFocus && lastFocus.focus) { try { lastFocus.focus(); } catch (e) {} }
  lastFocus = null;
}

async function copyText(text) {
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await Promise.race([
        navigator.clipboard.writeText(text),
        new Promise((_, rej) => setTimeout(() => rej(new Error("sin respuesta")), 900)),
      ]);
      return true;
    }
  } catch (e) { /* se prueba el método clásico */ }
  try {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.top = "-1000px";
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(ta);
    return ok;
  } catch (e) {
    return false;
  }
}

async function shareStation(d) {
  const url = new URL(location.href);
  const q = new URLSearchParams();
  if (state.fuel !== "g95e5") q.set("combustible", state.fuel);
  if (state.scope !== "nacional" && state.zona) q.set("zona", `${state.scope}:${state.zona}`);
  if (state.horizon !== 14) q.set("plazo", String(state.horizon));
  q.set("estacion", d.station.id);
  url.search = q.toString();
  const title = `${d.station.rotulo || "Gasolinera"} · ${d.label} · Oraculitro`;
  const probs = d.station.prob_up != null
    ? ` Probabilidad: baja ${Math.round(d.station.prob_down)} %, igual ${Math.round(d.station.prob_stay)} %, sube ${Math.round(d.station.prob_up)} %.` : "";
  const htxt = d.horizon === 1 ? "mañana" : (HLABEL[d.horizon] || `en ${d.horizon} días`).toLowerCase();
  const text = `Precio hoy ${eur(d.station.price)} · esperado ${eur(expPrice(d.station))} ${htxt} · más probable ${eur(d.station.pred)}.${probs}`;
  const btn = $("shareStation");
  try {
    if (navigator.share) {
      await navigator.share({ title, text, url: url.toString() });
      return;
    }
  } catch (e) {
    if (e && e.name === "AbortError") return;
  }
  const ok = await copyText(url.toString());
  if (btn) {
    btn.textContent = ok ? "Enlace copiado ✓" : url.toString();
    if (ok) setTimeout(() => { btn.textContent = "Compartir ficha"; }, 2200);
  }
}

function renderStation(d) {
  const st = d.station;
  const pexp = expPrice(st);
  const echange = expChange(st);
  const cls = echange > 0 ? "up" : echange < 0 ? "down" : "flat";
  const hlab = HLABEL[d.horizon] || `${d.horizon} días`;
  const brandTxt = st.brand || "Independiente";
  const segTxt = SEGMENT[st.segment] || st.segment || "Independiente";
  const brandSeg = norm(brandTxt) === norm(segTxt)
    ? esc(brandTxt) : `${esc(brandTxt)} · ${esc(segTxt)}`;
  const nbCount = (d.neighbors || []).length;
  const nbHint = nbCount
    ? `Punto rojo: esta gasolinera. Puntos verdes: las ${nbCount} más cercanas. Toca un punto para ver su ficha.`
    : "Punto rojo: esta gasolinera.";
  const reco = st.recommendation || {};
  const hist = (d.history || []).map((x) => x.v);
  const hmin = hist.length ? Math.min(...hist) : 0;
  const hmax = hist.length ? Math.max(...hist) : 0.01;
  const coords = (d.history || []).map((x, i) => {
    const xw = hist.length > 1 ? (i / (hist.length - 1)) * 300 : 0;
    const y = 68 - ((x.v - hmin) / ((hmax - hmin) || 0.01)) * 56;
    return `${xw.toFixed(1)},${y.toFixed(1)}`;
  }).join(" ");
  const neighbors = (d.neighbors || []).map((n) => {
    const saving = n.saving_50l;
    const saveTxt = Math.abs(saving) < 0.01 ? "—"
      : saving > 0 ? `${saving.toFixed(2).replace(".", ",")} € más barata`
        : `${Math.abs(saving).toFixed(2).replace(".", ",")} € más cara`;
    const naddr = [n.direccion, n.localidad].filter(Boolean).join(" · ");
    return `<tr>
      <td><b>${esc(n.rotulo || "Sin rótulo")}</b><span class="addr">${esc(naddr)}</span></td>
      <td>${n.distance_km.toFixed(1).replace(".", ",")} km</td>
      <td><b>${eur(n.price)}</b></td>
      <td>${eur(n.pred)}</td>
      <td>${saveTxt}<span class="addr">depósito de 50 L</span></td>
    </tr>`;
  }).join("");
  const pct = Number(st.expected_pct != null ? st.expected_pct
    : (st.price ? (pexp / st.price - 1) * 100 : 0));
  const lo = st.pred_lo != null ? st.pred_lo.toFixed(3).replace(".", ",") : "—";
  const hi = st.pred_hi != null ? st.pred_hi.toFixed(3).replace(".", ",") : "—";
  const forecastRows = (d.forecast || []).map((f) => {
    const fchg = expChange(f);
    const fcls = fchg > 0 ? "up" : fchg < 0 ? "down" : "flat";
    const fp = f.prob_down != null
      ? `${Math.round(f.prob_down)} / ${Math.round(f.prob_stay)} / ${Math.round(f.prob_up)} %` : "—";
    return `<tr>
      <td>${esc(HLABEL[f.horizon] || `${f.horizon} días`)}</td>
      <td>${fmtDate(f.date, true)}</td>
      <td class="${fcls}"><b>${eur(expPrice(f))}</b><span class="addr">${sign(fchg)} €</span></td>
      <td>${eur(f.pred)}</td>
      <td>${f.pred_lo != null ? eur(f.pred_lo) + " – " + eur(f.pred_hi) : "—"}</td>
      <td>${fp}</td>
    </tr>`;
  }).join("");
  const map = (st.lat != null && st.lng != null)
    ? `<a class="morebtn" href="https://www.openstreetmap.org/?mlat=${encodeURIComponent(st.lat)}&mlon=${encodeURIComponent(st.lng)}#map=16/${encodeURIComponent(st.lat)}/${encodeURIComponent(st.lng)}" target="_blank" rel="noopener">Ver en OpenStreetMap</a>`
      + `<a class="morebtn" href="https://www.google.com/maps/dir/?api=1&amp;destination=${encodeURIComponent(st.lat + "," + st.lng)}" target="_blank" rel="noopener">Cómo llegar</a>`
    : "";
  const hasMap = st.lat != null && st.lng != null;
  const addrParts = [];
  if (st.direccion) addrParts.push(st.direccion);
  if (st.localidad) addrParts.push(st.localidad);
  if (st.provincia && st.provincia !== st.localidad) {
    addrParts.push(st.localidad ? `(${st.provincia})` : st.provincia);
  }
  if (st.horario) addrParts.push(st.horario);
  $("modalBody").innerHTML = `
    <p class="kicker">Ficha de gasolinera · ${esc(d.label)}</p>
    <h3 id="modalTitle" class="modal-title">${esc(st.rotulo || "Sin rótulo")}</h3>
    <p class="modal-addr">${esc(addrParts.join(" · "))}</p>
    <div class="modal-grid">
      <div><span class="label">Precio hoy</span><div class="big sm">${eur(st.price)}</div><span class="sub">${brandSeg}</span></div>
      <div><span class="label">${hlab} · precio esperado</span><div class="big sm" id="modalPred">${eur(pexp)}</div>
        <div class="delta ${cls}">${sign(echange)} € · ${pctTxt(pct)} %</div></div>
      <div><span class="label">Precio más probable</span><div class="big sm">${eur(st.pred)}</div>
        <span class="sub">${st.confidence || 0} % (${esc(st.confidence_label || "")}) · banda ${lo}–${hi} €</span></div>
    </div>
    ${st.prob_up != null ? `<div class="probbox" aria-label="Probabilidad de baja, igual o sube">
      <div class="probcol"><span>Baja</span><b class="down">${Math.round(st.prob_down)} %</b><div class="pbar"><i class="pd" style="width:${st.prob_down}%"></i></div></div>
      <div class="probcol"><span>Se queda igual</span><b>${Math.round(st.prob_stay)} %</b><div class="pbar"><i class="pe" style="width:${st.prob_stay}%"></i></div></div>
      <div class="probcol"><span>Sube</span><b class="up">${Math.round(st.prob_up)} %</b><div class="pbar"><i class="pu" style="width:${st.prob_up}%"></i></div></div>
    </div>
    ${st.scenario_down != null ? `<div class="scenario-grid" aria-label="Los tres casos posibles">
      <div class="scenario-card down"><span>Si baja · ${Math.round(st.prob_down)} %</span><b>${eur(st.scenario_down)}</b></div>
      <div class="scenario-card flat"><span>Si se queda igual · ${Math.round(st.prob_stay)} %</span><b>${eur(st.scenario_stay != null ? st.scenario_stay : st.price)}</b></div>
      <div class="scenario-card up"><span>Si sube · ${Math.round(st.prob_up)} %</span><b>${eur(st.scenario_up)}</b></div>
    </div>` : ""}
    <p class="hint">Probabilidades estimadas por el modelo de árboles con 162 variables y 366 días de histórico. Los tres casos usan el tamaño medio real de cada cambio. El precio esperado es la media ponderada por esas probabilidades. El precio más probable es la opción con más probabilidad; no es una certeza.</p>` : ""}
    ${forecastRows ? `<h4>Predicción a medida · todos los plazos</h4>
    <div class="tablewrap"><table class="plazos modal-table">
      <thead><tr><th>Plazo</th><th>Fecha</th><th>Precio esperado</th><th>Más probable</th><th>Banda</th><th>Baja / igual / sube</th></tr></thead>
      <tbody>${forecastRows}</tbody>
    </table></div>` : ""}
    <div class="modal-actions">
      <button id="shareStation" class="morebtn" type="button">Compartir ficha</button>
      ${map}
    </div>
    ${hasMap ? `<h4>Mapa · esta gasolinera y sus vecinas</h4>
    <div id="modalMap" class="map modal-map" role="application" aria-label="Mapa de esta gasolinera y sus competidoras cercanas"></div>
    <p class="hint">${nbHint}</p>` : ""}
    <div class="reco modal-reco" data-action="${esc(reco.action || "igual")}">
      <div class="reco-title">${esc(reco.label || "Se queda igual")}</div>
      <p class="reco-text">${esc(reco.text || "")}</p>
    </div>
    <h4>Por qué</h4>
    <ul class="reasons">${(d.reasons || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
    ${hist.length ? `<h4>Últimos 30 días</h4>
      <svg class="spark" viewBox="0 0 300 75" role="img" aria-label="Precio real de los últimos 30 días">
        <polyline points="${coords}" fill="none" stroke="var(--forest)" stroke-width="1.8" stroke-linejoin="round"/>
        <text x="0" y="74" font-size="9" fill="var(--muted)">${fmtDate(d.history[0].d, true)}</text>
        <text x="300" y="74" font-size="9" text-anchor="end" fill="var(--muted)">${fmtDate(d.history[d.history.length - 1].d, true)}</text>
      </svg>` : ""}
    ${neighbors ? `<h4>Competidoras más cercanas · mismo plazo</h4>
      <div class="tablewrap"><table class="plazos modal-table">
        <thead><tr><th>Gasolinera</th><th>Distancia</th><th>Precio hoy</th><th>Previsto</th><th>Ahorro</th></tr></thead>
        <tbody>${neighbors}</tbody></table></div>` : ""}
    <p class="hint">${esc(d.definition || "")} ${esc(d.aviso || "")}</p>`;
  const shareBtn = $("shareStation");
  if (shareBtn) shareBtn.onclick = () => shareStation(d);
  if (hasMap) renderStationMap(d);
}

/* --------------------------------------------------------------- mapas */
function applyMapTheme() {
  const dark = currentTheme() === "dark";
  [state.map, modalMap].forEach((m) => {
    if (!m) return;
    const pane = m.getPane("tilePane");
    if (pane) pane.classList.toggle("map-tiles-dark", dark);
  });
}

function initMap() {
  if (state.mapReady) return true;
  if (typeof L === "undefined") return false;
  const host = $("map");
  if (!host) return false;
  host.hidden = false;
  state.map = L.map(host, {
    preferCanvas: true, scrollWheelZoom: false, minZoom: 4, maxZoom: 18, zoomControl: true,
  }).setView([40.2, -3.6], 6);
  L.tileLayer(TILES, { maxZoom: 19, attribution: TILES_ATTR }).addTo(state.map);
  state.markers = L.layerGroup().addTo(state.map);
  state.mapReady = true;
  applyMapTheme();
  return true;
}

/* Verde = barata, ámbar = media, rojo = cara dentro de lo que se ve. */
function priceColor(p, lo, hi) {
  if (!(hi > lo)) return "#3b6ea5";
  const t = (p - lo) / (hi - lo);
  return t <= 0.34 ? "#1d8a5f" : t <= 0.67 ? "#c98a12" : "#c03a1e";
}

function popupHtml(s) {
  const pe = expPrice(s);
  const ec = expChange(s) || 0;
  const cls = ec > 0.0005 ? "up" : ec < -0.0005 ? "down" : "flat";
  const probs = s.prob_up != null
    ? `<div class="pop-probs"><span class="down">Baja ${Math.round(s.prob_down)} %</span><span class="flat">Igual ${Math.round(s.prob_stay)} %</span><span class="up">Sube ${Math.round(s.prob_up)} %</span></div>`
    : "";
  const dist = s.distance_km != null
    ? `<span class="pop-dist">${fmtDist(s.distance_km)}${s.bearing ? " · " + esc(s.bearing) : ""}</span>` : "";
  const howto = (s.lat != null && s.lng != null)
    ? `<a class="pop-link" href="https://www.google.com/maps/dir/?api=1&amp;destination=${encodeURIComponent(s.lat + "," + s.lng)}" target="_blank" rel="noopener">Cómo llegar</a>` : "";
  return `<div class="pop">
    <b>${esc(s.rotulo || "Sin rótulo")}</b>
    <span class="pop-addr">${esc([s.direccion, s.localidad].filter(Boolean).join(" · "))}</span>
    ${dist}
    <div class="pop-prices">
      <span>Hoy <b>${eur(s.price)}</b></span>
      <span>Esperado <b>${eur(pe)}</b> <em class="${cls}">${sign(ec)} €</em></span>
    </div>
    ${probs}
    <div class="pop-actions">
      <button type="button" class="morebtn small popup-open" data-id="${esc(s.id)}">Ver ficha</button>
      ${howto}
    </div>
  </div>`;
}

function renderMap(rows) {
  if (!initMap()) return;
  const panel = $("mapPanel");
  if (panel) panel.hidden = false;
  const host = $("map");
  if (host) host.hidden = false;
  const legend = $("mapLegend");
  if (legend) legend.hidden = false;
  state.markers.clearLayers();
  if (state.userMarker) { state.map.removeLayer(state.userMarker); state.userMarker = null; }
  const pts = (rows || []).filter((s) => s.lat != null && s.lng != null);
  const MAXM = 1500;
  const shown = pts.slice(0, MAXM);
  const prices = shown.map((s) => s.price);
  const lo = prices.length ? Math.min(...prices) : 0;
  const hi = prices.length ? Math.max(...prices) : 0;
  const latlngs = [];
  shown.forEach((s) => {
    const m = L.circleMarker([s.lat, s.lng], {
      radius: 6, color: "#ffffff", weight: 1.2,
      fillColor: priceColor(s.price, lo, hi), fillOpacity: 0.93,
    });
    m.bindPopup(popupHtml(s), { maxWidth: 280 });
    m.addTo(state.markers);
    latlngs.push([s.lat, s.lng]);
  });
  const hint = $("mapHint");
  if (hint) {
    const extra = pts.length > MAXM
      ? ` El mapa muestra ${MAXM} de ${pts.length}: usa Buscar para acotar.` : "";
    hint.textContent = pts.length
      ? `Toca un punto para ver su precio y abrir la ficha. Verde = más barata y rojo = más cara entre las ${shown.length} que se ven.${extra}`
      : (rows.length
        ? "No hay gasolineras con coordenadas para esta búsqueda."
        : "No hay gasolineras que coincidan con la búsqueda o el filtro.");
  }
  const sig = zoneKey() + "|" + state.horizon + "|" + state.only24h + "|" + state.search;
  if (latlngs.length && state.mapFilterSig !== sig) {
    state.mapFilterSig = sig;
    state.map.fitBounds(L.latLngBounds(latlngs), { padding: [26, 26], maxZoom: 14 });
  }
  setTimeout(() => { if (state.map) state.map.invalidateSize(); }, 60);
}

function hideNearby() {
  const box = $("nearbyBox");
  if (box) box.hidden = true;
  state.nearby = null;
  state.nearbyPos = null;
}

async function loadNearby(lat, lng, silent = false) {
  const btn = $("nearMe");
  if (!silent && btn) { btn.disabled = true; btn.textContent = "Buscando gasolineras…"; }
  const box = $("nearbyBox");
  if (box) box.hidden = false;
  const hint = $("nearbyHint");
  if (hint) hint.textContent = "Buscando las gasolineras más cercanas…";
  $("nearbyRows").innerHTML = "";
  $("nearbyTitle").textContent = "Gasolineras cerca de ti";
  try {
    const q = new URLSearchParams({
      fuel: state.fuel, horizon: String(state.horizon),
      lat: lat.toFixed(6), lng: lng.toFixed(6), limit: "25",
    });
    const r = await fetch("/api/nearby?" + q.toString());
    if (!r.ok) {
      const err = await r.json().catch(() => ({}));
      throw new Error(err.detail || "No se pudieron buscar las gasolineras cercanas.");
    }
    const data = await r.json();
    if (state.mapMode !== "nearby" && !silent) state.mapMode = "nearby";
    state.nearby = data;
    state.nearbyPos = { lat: lat, lng: lng };
    renderNearby(data, lat, lng);
  } catch (e) {
    const h = $("nearbyHint");
    if (h) h.textContent = "No se pudieron cargar las gasolineras cercanas: " + e.message;
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = "Gasolineras cerca de mí"; }
  }
}

function findNearby() {
  const box = $("nearbyBox");
  const fail = (msg) => {
    if (box) box.hidden = false;
    $("nearbyTitle").textContent = "Gasolineras cerca de ti";
    $("nearbyRows").innerHTML = "";
    const h = $("nearbyHint");
    if (h) h.textContent = msg;
  };
  if (!navigator.geolocation) {
    fail("Tu navegador no permite usar la ubicación. Busca tu municipio en el cuadro de búsqueda.");
    return;
  }
  const btn = $("nearMe");
  if (btn) { btn.disabled = true; btn.textContent = "Buscando tu ubicación…"; }
  navigator.geolocation.getCurrentPosition((pos) => {
    state.mapMode = "nearby";
    loadNearby(pos.coords.latitude, pos.coords.longitude, false);
  }, (err) => {
    if (btn) { btn.disabled = false; btn.textContent = "Gasolineras cerca de mí"; }
    const permiso = err && err.code === 1;
    let msg = permiso
      ? "No has dado permiso de ubicación. Actívalo en el navegador o busca tu municipio en el cuadro de búsqueda."
      : "No se pudo obtener tu ubicación. Busca tu municipio en el cuadro de búsqueda.";
    if (location.protocol === "http:" && !/^(localhost|127\.0\.0\.1)$/.test(location.hostname)) {
      msg += " La ubicación exige una conexión segura (https).";
    }
    fail(msg);
  }, { enableHighAccuracy: false, timeout: 15000, maximumAge: 300000 });
}

function renderNearby(data, lat, lng) {
  if (!initMap()) return;
  $("mapPanel").hidden = false;
  const hostMap = $("map");
  if (hostMap) hostMap.hidden = false;
  const legend = $("mapLegend");
  if (legend) legend.hidden = false;
  state.markers.clearLayers();
  if (state.userMarker) state.map.removeLayer(state.userMarker);
  state.userMarker = L.circleMarker([lat, lng], {
    radius: 8, color: "#ffffff", weight: 2, fillColor: "#1e66d0", fillOpacity: 1,
  }).bindPopup("<b>Estás aquí</b>").addTo(state.map);
  const rows = data.stations || [];
  const prices = rows.map((s) => s.price);
  const lo = prices.length ? Math.min(...prices) : 0;
  const hi = prices.length ? Math.max(...prices) : 0;
  const latlngs = [[lat, lng]];
  rows.forEach((s) => {
    if (s.lat == null || s.lng == null) return;
    const m = L.circleMarker([s.lat, s.lng], {
      radius: 6, color: "#ffffff", weight: 1.4,
      fillColor: priceColor(s.price, lo, hi), fillOpacity: 0.95,
    });
    m.bindPopup(popupHtml(s), { maxWidth: 280 });
    m.addTo(state.markers);
    latlngs.push([s.lat, s.lng]);
  });
  if (latlngs.length > 1) state.map.fitBounds(L.latLngBounds(latlngs), { padding: [30, 30], maxZoom: 15 });
  const mh = $("mapHint");
  if (mh) {
    mh.textContent = "Punto azul: tu ubicación. Las " + rows.length + " gasolineras más cercanas, de verde (más barata) "
      + "a rojo (más cara). Toca un punto para ver su precio y abrir su ficha.";
  }
  const hint = $("nearbyHint");
  if (hint) {
    const near = rows[0];
    const cheap = rows.slice().sort((a, b) => a.price - b.price)[0];
    hint.innerHTML = rows.length
      ? `Ordenadas por distancia. La más cercana es <b>${esc(near.rotulo || "Sin rótulo")}</b> a ${fmtDist(near.distance_km)}. `
        + `La más barata cerca es <b>${esc(cheap.rotulo || "Sin rótulo")}</b>, a ${eur(cheap.price)} y ${fmtDist(cheap.distance_km)}.`
      : "No hay gasolineras con ese combustible cerca de tu ubicación.";
  }
  $("nearbyRows").innerHTML = rows.map((s) => {
    const ec = expChange(s);
    const cls = ec > 0.0005 ? "up" : ec < -0.0005 ? "down" : "";
    const pe = expPrice(s);
    return `<tr data-id="${esc(s.id)}" tabindex="0" title="Pulsa para ver su ficha">
      <td><b>${esc(s.rotulo || "Sin rótulo")}</b><span class="addr">${esc([s.direccion, s.localidad].filter(Boolean).join(" · "))}</span></td>
      <td>${fmtDist(s.distance_km)}<span class="addr">${esc(s.bearing || "")}</span></td>
      <td><b>${eur(s.price)}</b></td>
      <td class="${cls}">${eur(pe)}<span class="addr">${sign(ec)} €</span></td>
      <td>${probCell(s)}</td>
    </tr>`;
  }).join("");
  [...$("nearbyRows").querySelectorAll("tr")].forEach((tr) => {
    tr.onclick = () => openStation(tr.dataset.id);
    tr.onkeydown = (ev) => {
      if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); openStation(tr.dataset.id); }
    };
  });
  setTimeout(() => { if (state.map) state.map.invalidateSize(); }, 60);
}

function renderStationMap(d) {
  const host = $("modalMap");
  if (!host || typeof L === "undefined") return;
  destroyModalMap();
  const st = d.station;
  modalMap = L.map(host, {
    preferCanvas: true, scrollWheelZoom: false, minZoom: 4, maxZoom: 18, zoomControl: true,
  }).setView([st.lat, st.lng], 14);
  L.tileLayer(TILES, { maxZoom: 19, attribution: TILES_ATTR }).addTo(modalMap);
  const pts = [[st.lat, st.lng]];
  L.circleMarker([st.lat, st.lng], {
    radius: 9, color: "#ffffff", weight: 2, fillColor: "#c03a1e", fillOpacity: 1,
  }).bindPopup(popupHtml(st), { maxWidth: 280 }).addTo(modalMap);
  (d.neighbors || []).forEach((n) => {
    if (n.lat == null || n.lng == null) return;
    const nb = Object.assign({}, n, {
      pred_expected: n.pred,
      expected_change: n.pred != null && n.price != null ? n.pred - n.price : 0,
      prob_up: null,
    });
    L.circleMarker([n.lat, n.lng], {
      radius: 7, color: "#ffffff", weight: 1.5, fillColor: "#1d8a5f", fillOpacity: 0.95,
    }).bindPopup(popupHtml(nb), { maxWidth: 280 }).addTo(modalMap);
    pts.push([n.lat, n.lng]);
  });
  if (pts.length > 1) modalMap.fitBounds(L.latLngBounds(pts), { padding: [32, 32], maxZoom: 15 });
  setTimeout(() => { if (modalMap) modalMap.invalidateSize(); }, 100);
}

function renderRegions(z) {
  $("stationsTable").hidden = true;
  $("regionsTable").hidden = false;
  const mp = $("mapPanel");
  if (mp) mp.hidden = false;
  if (state.mapMode !== "nearby") {
    if ($("map")) $("map").hidden = true;
    if ($("mapLegend")) $("mapLegend").hidden = true;
    if ($("nearbyBox")) $("nearbyBox").hidden = true;
    const mh = $("mapHint");
    if (mh) mh.textContent = "Elige una comunidad autónoma o una provincia para ver el mapa de la zona. "
      + "También puedes pulsar «Gasolineras cerca de mí».";
  }
  const d = state.data;
  const point = d.points.find((p) => p.horizon === state.horizon) || d.points[d.points.length - 1];
  $("regions").innerHTML = z.ccaa.map((c) => `<tr data-slug="${esc(c.slug)}">
      <td>${esc(c.name)}</td>
      <td><b>${eur(c.mean)}</b></td>
      <td>${eur(c.min)}</td>
      <td>${eur(c.max)}</td>
      <td>${c.n}</td>
      <td class="open">Ver previsión →</td>
    </tr>`).join("");
  [...$("regions").querySelectorAll("tr")].forEach((tr) => {
    tr.onclick = () => {
      const sel = $("scope");
      sel.value = "ccaa:" + tr.dataset.slug;
      state.scope = "ccaa";
      state.zona = tr.dataset.slug;
      syncUrl();
      load();
    };
  });
  const facts = $("zoneFacts");
  if (facts && (z.ccaa || []).length) {
    const cs = z.ccaa;
    const cheap = cs[0], dear = cs[cs.length - 1];
    facts.hidden = false;
    facts.innerHTML = `
      <div class="fact"><span>Comunidad más barata</span><b>${eur(cheap.mean)}</b><em>${esc(cheap.name)}</em></div>
      <div class="fact"><span>Comunidad más cara</span><b>${eur(dear.mean)}</b><em>${esc(dear.name)}</em></div>
      <div class="fact"><span>Diferencia</span><b>${eur(dear.mean - cheap.mean)}</b><em>entre comunidades</em></div>
      <div class="fact"><span>Gasolineras</span><b>${fmtNum(z.total, 0)}</b><em>con ${esc(z.label.toLowerCase())}</em></div>`;
  }
  $("stationsMeta").innerHTML = `<b>Toda España</b> · ${fmtNum(z.total, 0)} gasolineras con `
    + `${esc(z.label.toLowerCase())} · precio oficial del ${fmtDate(z.fecha)}. `
    + `Pulsa una comunidad para ver su previsión (${HLABEL[point.horizon] || point.horizon + " días"}) `
    + `y el precio de cada una de sus gasolineras.`;
  $("stationsHint").textContent = "Estas son las 19 comunidades autónomas. Cada una tiene su "
    + "propia serie de precios y su propio modelo entrenado. Los precios de hoy son los que "
    + "publica el Ministerio.";
  $("moreStations").hidden = true;
}

function renderStats(d) {
  const m = d.metrics[String(state.horizon)] || {};
  $("statsTitle").textContent = `Plazo de ${state.horizon} día${state.horizon > 1 ? "s" : ""}`;
  const g = m.gate || {};
  const rows = [
    [num1(g.accuracy) + " %", `Acierto con el listón del ${num1(g.target)} %`],
    [Math.round(g.coverage_pct || 0) + " %", "Días en que se moja"],
    [num1(m.direction_acc) + " %", "Acierto de dirección, todos los días"],
    [num1(m.coverage90) + " %", "Dentro de la banda del 90 %"],
    [num1(m.mape) + " %", "Error medio (MAPE)"],
    [eur(m.mae).replace(" €", "") + " €", "Error medio por litro"],
    [num1(m.skill_vs_naive) + " %", "Mejora frente a “no cambia”"],
  ];
  $("stats").innerHTML = rows
    .map(([v, k]) => `<div class="stat"><span>${k}</span><b>${v}</b></div>`)
    .join("");
  const dh = $("definitionHint");
  if (dh) {
    dh.innerHTML = m.hit2 != null
      ? `<strong>Acierto verificado:</strong> ${num1(m.hit2)} % de los días en que el
         precio real quedó a ±0,02 €/L de la previsión, medido fuera de muestra. No es el
         precio exacto de una gasolinera.`
      : `<strong>Acierto verificado:</strong> porcentaje de días en que el precio real
         quedó a ±0,02 €/L de la previsión, medido fuera de muestra. No es el precio
         exacto de una gasolinera.`;
  }
  const hint = $("gateHint");
  if (hint && g.cut != null) {
    hint.innerHTML = g.met
      ? `El modelo solo da dirección cuando el cambio previsto pasa de
         <b>${g.cut.toFixed(3).replace(".", ",")} €</b>. Con ese corte acierta
         <b>${num1(g.accuracy)} %</b> de las veces y se moja en el
         <b>${Math.round(g.coverage_pct)} %</b> de los días. En el resto dice “igual”.
         El corte sale del pasado, nunca del resultado del día que se predice.`
      : `A este plazo el modelo <b>no llega al listón del ${num1(g.target)} %</b>.
         En sus mejores días acierta el <b>${num1(g.accuracy)} %</b>, mojándose en el
         <b>${Math.round(g.coverage_pct)} %</b> de los días. No se sube el número a mano.`;
  }
}

function renderDrivers(list) {
  if (!list || !list.length) { $("drivers").innerHTML = ""; return; }
  const max = Math.max(...list.map((x) => Math.abs(x.value))) || 1;
  $("drivers").innerHTML = list
    .map((x) => {
      const w = Math.round((Math.abs(x.value) / max) * 100);
      const neg = x.value < 0 ? " neg" : "";
      return `<li><span class="name">${esc(x.name)}</span>
        <span class="bar"><i class="${neg}" style="width:${w}%"></i></span>
        <span class="val">${x.value > 0 ? "+" : ""}${x.value.toFixed(3).replace(".", ",")}</span></li>`;
    })
    .join("");
}

function renderNews(n) {
  n = n || {};
  const s = Number(n.score || 0);
  const word = s > 0.12 ? "presión al alza" : s < -0.12 ? "presión a la baja" : "sin dirección clara";
  const medios = Object.keys(n.by_source || {}).length;
  $("signal").innerHTML = `<b>${(s * 100).toFixed(0).replace("-", "−")}</b><span>${word}<br>${n.n || 0} titulares de ${medios} medios · ${n.up || 0} al alza · ${n.down || 0} a la baja</span>`;
  const fill = $("meterFill");
  const w = Math.min(50, Math.abs(s) * 50);
  fill.style.width = w + "%";
  fill.className = s < 0 ? "neg" : "";
  fill.style.left = s < 0 ? 50 - w + "%" : "50%";
  const eff = n.effect_cents == null ? 0 : Number(n.effect_cents);
  const sg = eff >= 0 ? "+" : "−";
  const medio = n.weight_kind === "aprendido"
    ? "El peso sale de las predicciones ya comprobadas."
    : `Es un peso inicial provisional: el modelo lo ajustará solo cuando tenga 30 predicciones a 14 días comprobadas.`;
  const extra = n.breaking ? ` Ahora mismo hay <b>${n.breaking}</b> titular${n.breaking === 1 ? "" : "es"} de carburante o crudo con menos de 2 horas.` : "";
  $("newsHint").innerHTML = `La prensa mueve la previsión ahora mismo
    <b>${sg}${Math.abs(eff).toFixed(2).replace(".", ",")} céntimos</b> por litro.
    ${medio}${extra}`;

  const fuentes = Object.entries(n.by_source || {}).slice(0, 8)
    .map(([k, v]) => `${esc(k)} (${v})`).join(" · ");
  const hora = n.fetched_at ? ` · actualizado ${fmtWhen(n.fetched_at)}` : "";
  $("newsSourceLine").textContent = fuentes ? `Medios consultados: ${fuentes}${hora}` : "";

  $("news").innerHTML = (n.items || []).map((it) => {
    const sc = Number(it.score || 0);
    const cls = sc > 0 ? "pos" : sc < 0 ? "neg" : "";
    const sg = sc > 0 ? "+" : "";
    const live = it.is_breaking ? '<span class="tag-live">Última hora</span>' : "";
    return `<li${it.is_breaking ? ' class="breaking"' : ""}><span class="score ${cls}">${sg}${sc.toFixed(1).replace(".", ",")}</span>
      <div><a href="${esc(it.link)}" target="_blank" rel="noopener">${esc(it.title)}</a>${live}
      <div class="meta">${esc(it.source || "Google News")}${it.tags && it.tags.length ? " · " + esc(it.tags.join(", ")) : ""}</div></div></li>`;
  }).join("");
}

/* ------------------------------------------------------ mercado en vivo */
function renderLive(d) {
  const m = d.market || {};
  const n = d.news || {};
  const sig = n.signal || {};
  const ticker = $("ticker");
  if (!ticker) return;
  const liveBadge = window.OCTANIA_STATIC
    ? '<span class="tape-live"><i class="live-dot" aria-hidden="true"></i>ÚLTIMA ACTUALIZACIÓN</span>'
    : '<span class="tape-live"><i class="live-dot" aria-hidden="true"></i>EN VIVO</span>';
  if (!m.ok) {
    ticker.innerHTML = `${liveBadge}<span class="tape-item">Mercado sin conexión. Se usa el último cierre conocido.</span>`;
    return;
  }
  const arrow = (v) => (v > 0 ? "▲" : v < 0 ? "▼" : "■");
  const cls = (v) => (v > 0 ? "up" : v < 0 ? "down" : "flat");
  const pct = (v) => (v == null || !isFinite(v) ? "—" : `${v >= 0 ? "+" : ""}${fmtNum(v, 2)} %`);
  const b = m.brent || {}, e = m.eurusd || {};
  const pressure = m.pressure === "up" ? "up" : m.pressure === "down" ? "down" : "flat";
  const score = Number(sig.score || 0);
  const sWord = score > 0.12 ? "al alza" : score < -0.12 ? "a la baja" : "neutra";
  const sCls = score > 0.12 ? "up" : score < -0.12 ? "down" : "flat";
  ticker.innerHTML = `${liveBadge}
    <span class="tape-item">Brent <b>${fmtNum(b.value, 2)} $</b> <span class="${cls(b.change_pct)}">${arrow(b.change_pct)} ${pct(b.change_pct)}</span></span>
    <span class="tape-item">EUR/USD <b>${fmtNum(e.value, 4)}</b> <span class="${cls(e.change_pct)}">${arrow(e.change_pct)} ${pct(e.change_pct)}</span></span>
    <span class="tape-item">Coste crudo <b>${fmtNum(m.crude_cost_eur_l, 3)} €/L</b> <span class="${pressure}">${arrow(m.crude_cost_pct)} ${pct(m.crude_cost_pct)}</span></span>
    <span class="tape-item">Prensa <b class="${sCls}">${score > 0 ? "+" : ""}${fmtNum(score * 100, 0)}</b> ${sWord}</span>
    <span class="tape-item tape-right">${m.stale ? "Respaldo diario" : "Yahoo Finance"} · ${fmtWhen(m.fetched_at)}</span>`;

  const box = $("marketBox");
  if (box) box.innerHTML = `
    <div class="mcell"><span>Brent</span><b>${fmtNum(b.value, 2)} $</b><em class="${cls(b.change_pct)}">${arrow(b.change_pct)} ${pct(b.change_pct)}</em></div>
    <div class="mcell"><span>EUR/USD</span><b>${fmtNum(e.value, 4)}</b><em class="${cls(e.change_pct)}">${arrow(e.change_pct)} ${pct(e.change_pct)}</em></div>
    <div class="mcell"><span>Coste crudo</span><b>${fmtNum(m.crude_cost_eur_l, 3)} €/L</b><em class="${pressure}">${esc(m.pressure_label || "")}</em></div>`;

  const upd = $("liveUpdated");
  if (upd) upd.textContent = `Mercado ${m.stale ? "(respaldo diario FRED)" : "Yahoo Finance"} · ${fmtWhen(m.fetched_at)} · prensa ${fmtWhen(n.fetched_at)} · ${window.OCTANIA_STATIC ? "datos del último cálculo" : "se refresca solo"}`;
}

function renderSources(list) {
  $("sources").innerHTML = (list || [])
    .map((s) => `<li><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.name)}</a></li>`)
    .join("");
}

/* ---------------------------------------------------------------- chart */
function drawChart(d) {
  const host = $("chart");
  const cs = getComputedStyle(document.documentElement);
  const col = (name, fallback) => cs.getPropertyValue(name).trim() || fallback;
  const C = {
    grid: col("--chart-grid", "#e0d6c3"),
    muted: col("--muted", "#7b7062"),
    oxide: col("--chart-zone", "#b0472c"),
    forest: col("--forest", "#1d4738"),
    hatch: col("--chart-hatch", "#b0472c"),
  };
  const W = 900, H = 300, padL = 76, padR = 16, padT = 18, padB = 30;
  // El texto del SVG no debe encogerse en pantallas pequeñas.
  const k = W / Math.max(host.clientWidth || W, 240);
  const fs = (n) => (n * k).toFixed(1);
  const hist = d.history;
  const anchors = d.points.filter((p) => p.horizon <= state.horizon);
  const last = anchors[anchors.length - 1];
  const hEnd = hist.length; // posición de "hoy"

  // La zona de previsión ocupa el 20 % del ancho: así se ve aunque sea corta.
  const foreW = (W - padL - padR) * 0.20;
  const histW = (W - padL - padR) - foreW;
  const xHist = (i) => padL + (i / (hEnd - 1)) * histW;
  const xFore = (k) => padL + histW + ((k + 1) / anchors.length) * foreW;
  const x = (i) => (i < hEnd ? xHist(i) : xFore(i - hEnd));
  const n = hist.length + anchors.length;

  const vals = [...hist.map((h) => h.v), d.current, ...anchors.map((p) => p.lo), ...anchors.map((p) => p.hi)];
  let lo = Math.min(...vals), hi = Math.max(...vals);
  const padV = (hi - lo) * 0.12 || 0.02;
  lo -= padV; hi += padV;
  const y = (v) => padT + (1 - (v - lo) / (hi - lo)) * (H - padT - padB);

  const histPath = hist.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.v).toFixed(1)}`).join("");

  const fore = [`M${x(hEnd - 1).toFixed(1)},${y(d.current).toFixed(1)}`]
    .concat(anchors.map((p, k) => `L${x(hEnd + k).toFixed(1)},${y(p.yhat).toFixed(1)}`))
    .join("");

  const band = [`M${x(hEnd - 1).toFixed(1)},${y(d.current).toFixed(1)}`]
    .concat(anchors.map((p, k) => `L${x(hEnd + k).toFixed(1)},${y(p.lo).toFixed(1)}`))
    .concat(anchors.slice().reverse().map((p, k) => `L${x(hEnd + anchors.length - 1 - k).toFixed(1)},${y(p.hi).toFixed(1)}`))
    .join("") + "Z";

  const grid = [];
  for (let k = 0; k <= 4; k++) {
    const v = lo + ((hi - lo) * k) / 4;
    grid.push(`<line x1="${padL}" x2="${W - padR}" y1="${y(v).toFixed(1)}" y2="${y(v).toFixed(1)}" stroke="${C.grid}" stroke-width="1" stroke-dasharray="1 4"/>`);
    grid.push(`<text x="${padL - 8}" y="${(y(v) + 3.5).toFixed(1)}" text-anchor="end" font-size="${fs(11)}" font-family="'DM Mono',ui-monospace,Menlo,Consolas,monospace" fill="${C.muted}">${v.toFixed(2).replace(".", ",")}</text>`);
  }

  const ticks = [0, Math.floor((hEnd - 1) / 2), hEnd - 1, n - 1];
  const labels = ticks.map((i, k) => {
    const iso = i < hEnd ? hist[i].d : i === hEnd - 1 ? d.as_of : last.date;
    const anchor = k === 0 ? "start" : k === ticks.length - 1 ? "end" : "middle";
    return `<text x="${x(i).toFixed(1)}" y="${H - 8}" text-anchor="${anchor}" font-size="${fs(10)}" font-family="'Instrument Sans','Segoe UI',Helvetica,Arial,sans-serif" letter-spacing="1.2" fill="${C.muted}">${fmtDate(iso, true).toUpperCase()}</text>`;
  }).join("");

  host.innerHTML = `
  <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img"
       aria-label="Precio real de los últimos meses y previsión">
    <defs>
      <pattern id="hatch" width="5" height="5" patternTransform="rotate(45)" patternUnits="userSpaceOnUse">
        <line x1="0" y1="0" x2="0" y2="5" stroke="${C.hatch}" stroke-width="1" opacity="0.4"/>
      </pattern>
    </defs>
    ${grid.join("")}
    <rect x="${(padL + histW).toFixed(1)}" y="${padT}" width="${foreW.toFixed(1)}" height="${H - padT - padB}"
          fill="${C.oxide}" opacity="0.05"/>
    <path d="${band}" fill="url(#hatch)"/>
    <path d="${histPath}" fill="none" stroke="${C.forest}" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/>
    <line x1="${x(hEnd - 1).toFixed(1)}" x2="${x(hEnd - 1).toFixed(1)}" y1="${padT - 6}" y2="${H - padB}"
          stroke="${C.oxide}" stroke-width="1" stroke-dasharray="2 4" opacity="0.7"/>
    <text x="${(x(hEnd - 1) + 6).toFixed(1)}" y="${padT + 8}" font-size="${fs(9)}"
          letter-spacing="1.5" font-family="'Instrument Sans','Segoe UI',Helvetica,Arial,sans-serif" fill="${C.oxide}">HOY</text>
    <path d="${fore}" fill="none" stroke="${C.oxide}" stroke-width="1.8" stroke-dasharray="5 4" stroke-linecap="round"/>
    <circle cx="${x(n - 1).toFixed(1)}" cy="${y(last.yhat).toFixed(1)}" r="3.4" fill="${C.oxide}"/>
    ${labels}
  </svg>`;
}

/* --------------------------------------------------------------- helpers */
function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));
}

initTheme();
if ($("modalClose")) $("modalClose").onclick = closeStation;
if ($("stationModal")) $("stationModal").onclick = (e) => {
  if (e.target && e.target.dataset && e.target.dataset.close) closeStation();
};
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && $("stationModal") && !$("stationModal").hidden) closeStation();
  if (e.key === "Tab" && $("stationModal") && !$("stationModal").hidden) {
    // Foco atrapado dentro de la ficha mientras está abierta.
    const nodes = [...$("stationModal").querySelectorAll(
      'a[href], button:not([disabled]), input:not([disabled]), select, textarea, [tabindex]:not([tabindex="-1"])')]
      .filter((n) => n.offsetParent !== null);
    if (nodes.length) {
      const first = nodes[0], last = nodes[nodes.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  }
});
document.addEventListener("click", (e) => {
  const b = e.target && e.target.closest ? e.target.closest(".popup-open") : null;
  if (!b || !b.dataset.id) return;
  if (state.map) state.map.closePopup();
  if (modalMap) modalMap.closePopup();
  openStation(b.dataset.id);
});
document.addEventListener("visibilitychange", () => {
  if (window.OCTANIA_STATIC) return;
  if (!document.hidden && Date.now() - lastAuto > 10 * 60 * 1000) autoRefresh();
});

$("refresh").onclick = async (e) => {
  const b = e.currentTarget;
  if (window.OCTANIA_STATIC) {
    b.textContent = "Recargando…";
    location.reload();
    return;
  }
  b.disabled = true;
  b.textContent = "Actualizando…";
  try {
    const r = await fetch("/api/refresh", { method: "POST" });
    if (!r.ok) {
      const err = await r.json().catch(() => ({}));
      throw new Error(err.detail || "no se pudo actualizar");
    }
    await load();
    await loadLive();
    await Promise.all([loadStatus(), loadAccuracy()]);
    b.textContent = "Actualizado ✓";
    setTimeout(() => { b.textContent = "Actualizar datos"; }, 1800);
  } catch (err) {
    $("asof").textContent = "Error al actualizar: " + err.message;
    b.textContent = "Actualizar datos";
  } finally {
    b.disabled = false;
  }
};

/* App instalable: service worker y botón de instalación del navegador.
   En el sitio estático el service worker vive en la raíz de la web (junto a
   index.html) y usa rutas relativas para funcionar en /repo/ de GitHub Pages. */
if ("serviceWorker" in navigator && /^https?:/.test(location.protocol)) {
  window.addEventListener("load", () => {
    const swUrl = window.OCTANIA_STATIC ? "sw.js" : "/sw.js";
    navigator.serviceWorker.register(swUrl).catch(() => {});
  });
}
window.addEventListener("beforeinstallprompt", (e) => {
  e.preventDefault();
  state.installPrompt = e;
  const b = $("installBtn");
  if (b) b.hidden = false;
});
const installBtn = $("installBtn");
if (installBtn) installBtn.onclick = async () => {
  if (!state.installPrompt) return;
  state.installPrompt.prompt();
  try { await state.installPrompt.userChoice; } catch (e) { /* cancelado */ }
  state.installPrompt = null;
  installBtn.hidden = true;
};
window.addEventListener("appinstalled", () => {
  const b = $("installBtn");
  if (b) b.hidden = true;
});

let resizeTimer = null;
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => {
    if (state.data) drawChart(state.data);
  }, 150);
});

boot();
