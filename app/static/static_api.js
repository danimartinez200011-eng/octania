/* Modo estático de OctanIA (GitHub Pages y similares).
 *
 * Cuando la página se genera con `scripts/build_static.py`, se define
 * window.OCTANIA_STATIC = true y este archivo intercepta las llamadas a /api/*:
 * las previsiones, regiones, mercado y estado salen de ficheros JSON ya
 * calculados; las gasolineras, la ficha y las cercanas se montan en el
 * navegador con esos mismos datos. En el servidor normal no hace nada.
 */
(function () {
  if (!window.OCTANIA_STATIC) return;

  const DATA = new URL("data/", document.baseURI).href;
  const origFetch = window.fetch.bind(window);
  const cache = new Map();
  const HORIZONS = [1, 2, 3, 7, 14];
  const COMPASS = ["N", "NE", "E", "SE", "S", "SO", "O", "NO"];

  /* ------------------------------------------------------------------ red */
  function httpError(status, detail) {
    const e = new Error(detail);
    e.status = status;
    e.detail = detail;
    return e;
  }

  function jsonResponse(obj, status = 200) {
    return new Response(JSON.stringify(obj), {
      status,
      headers: { "Content-Type": "application/json; charset=utf-8" },
    });
  }

  async function fetchPlain(rel) {
    const r = await origFetch(DATA + rel);
    if (!r.ok) throw httpError(r.status, r.status === 404 ? "sin datos" : "HTTP " + r.status);
    return r.json();
  }

  async function fetchLocked(rel) {
    if (!window.OctaniaGate) throw httpError(503, "No se pudo abrir el acceso privado.");
    await window.OctaniaGate.ready;
    const r = await origFetch(DATA + rel + ".enc");
    if (!r.ok) throw httpError(r.status, r.status === 404 ? "sin datos" : "HTTP " + r.status);
    const plain = await window.OctaniaGate.decrypt(await r.arrayBuffer());
    return JSON.parse(new TextDecoder().decode(plain));
  }

  async function getJSON(rel) {
    if (!cache.has(rel)) {
      const p = (window.OCTANIA_LOCKED ? fetchLocked(rel) : fetchPlain(rel));
      cache.set(rel, p);
      p.catch(() => cache.delete(rel));
    }
    return cache.get(rel);
  }

  let scopesPromise = null;
  function loadScopes() {
    if (!scopesPromise) scopesPromise = getJSON("scopes.json");
    return scopesPromise;
  }

  async function loadBundle(fuel, scopes) {
    const known = scopes && scopes.fuels ? scopes.fuels.map((f) => f.code) : null;
    if (known && !known.includes(fuel)) throw httpError(400, "Combustible no válido: " + fuel);
    try {
      return await getJSON("stations/" + fuel + ".json");
    } catch (e) {
      throw httpError(404, "No hay datos de gasolineras para ese combustible.");
    }
  }

  async function loadForecast(fuel, scope, ccaa, provincia) {
    let key;
    if (scope === "nacional") key = "nacional";
    else if (scope === "ccaa") {
      if (!ccaa) throw httpError(400, "Comunidad no válida");
      key = "ccaa--" + ccaa;
    } else if (scope === "provincia") {
      if (!provincia) throw httpError(400, "Provincia no válida");
      key = "provincia--" + provincia;
    } else throw httpError(400, "Ámbito no válido");
    try {
      return await getJSON("forecast/" + fuel + "/" + key + ".json");
    } catch (e) {
      throw httpError(404, "No hay previsión publicada para esa zona.");
    }
  }

  async function forecastWithFallback(fuel, ccaaSlug, provSlug) {
    const tries = [];
    if (ccaaSlug) tries.push(["ccaa", ccaaSlug, null]);
    if (provSlug) tries.push(["provincia", null, provSlug]);
    tries.push(["nacional", null, null]);
    for (const [scope, ccaa, provincia] of tries) {
      if ((scope === "ccaa" && !ccaa) || (scope === "provincia" && !provincia)) continue;
      try {
        const fc = await loadForecast(fuel, scope, ccaa, provincia);
        return { fc, scope, zona: scope === "ccaa" ? ccaa : scope === "provincia" ? provincia : null };
      } catch (e) { /* se prueba la siguiente */ }
    }
    throw httpError(404, "No hay previsión publicada para esa zona.");
  }

  /* -------------------------------------------------------------- utilidades */
  const r = (v, d) => (v == null || !isFinite(v) ? null : Number(Number(v).toFixed(d)));
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  const mean = (a) => a.reduce((x, y) => x + y, 0) / a.length;
  const n3 = (v) => (v >= 0 ? "+" : "") + Number(v).toFixed(3).replace(".", ",");
  const n4 = (v) => (v >= 0 ? "+" : "") + Number(v).toFixed(4).replace(".", ",");
  const mag3 = (v) => Math.abs(Number(v)).toFixed(3).replace(".", ",");
  const pctSign = (v) => (v >= 0 ? "+" : "") + Number(v).toFixed(1).replace(".", ",");
  const addDays = (iso, n) => {
    const d = new Date(iso + "T00:00:00Z");
    d.setUTCDate(d.getUTCDate() + n);
    return d.toISOString().slice(0, 10);
  };
  const haversine = (lat1, lng1, lat2, lng2) => {
    const rad = Math.PI / 180, R = 6371.0088;
    const p1 = lat1 * rad, p2 = lat2 * rad;
    const dp = (lat2 - lat1) * rad, dl = (lng2 - lng1) * rad;
    const a = Math.sin(dp / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
    return 2 * R * Math.asin(Math.min(1, Math.sqrt(a)));
  };
  const bearing = (lat1, lng1, lat2, lng2) => {
    const rad = Math.PI / 180;
    const p1 = lat1 * rad, p2 = lat2 * rad, dl = (lng2 - lng1) * rad;
    const x = Math.sin(dl) * Math.cos(p2);
    const y = Math.cos(p1) * Math.sin(p2) - Math.sin(p1) * Math.cos(p2) * Math.cos(dl);
    const deg = (Math.atan2(x, y) * 180 / Math.PI + 360) % 360;
    return COMPASS[Math.floor((deg + 22.5) / 45) % 8];
  };

  /* --------------------------------------------------- fila de gasolinera */
  function recommendationFor(row) {
    if (row.prob_up == null) {
      if (row.direction === "sube")
        return { action: "reposta", label: "Reposta hoy", text: "Sin probabilidades: no hay modelo nuevo para esta estación." };
      if (row.direction === "baja")
        return { action: "espera", label: "Espera si puedes", text: "Sin probabilidades: no hay modelo nuevo para esta estación." };
      return { action: "igual", label: "Se queda igual", text: "Sin probabilidades: no hay modelo nuevo para esta estación." };
    }
    const expTxt = Math.abs(row.expected_change).toFixed(3).replace(".", ",");
    const saving = (Math.abs(row.expected_change) * 50).toFixed(2).replace(".", ",");
    if (row.direction === "sube") {
      return { action: "reposta", label: "Reposta hoy",
        text: `Probabilidad de subida ${row.prob_up.toFixed(0)} %. Precio esperado: +${expTxt} €/L (${saving} € en 50 L). Si puedes, llena hoy.` };
    }
    if (row.direction === "baja") {
      return { action: "espera", label: "Espera si puedes",
        text: `Probabilidad de bajada ${row.prob_down.toFixed(0)} %. Precio esperado: ${expTxt} €/L menos (${saving} € en 50 L). Si puedes, reposta más adelante.` };
    }
    return { action: "igual", label: "Se queda igual",
      text: `Probabilidad de que se quede igual ${row.prob_stay.toFixed(0)} %. Cambio esperado: ${expTxt} €/L; el precio se queda igual; no hay prisa.` };
  }

  function baseOf(st, bundle) {
    return {
      id: st.id, rotulo: st.rotulo || "", direccion: st.direccion || "",
      localidad: st.localidad || "", cp: st.cp || "", ine: st.ine || "",
      ccaa: st.ccaa || "", provincia: (bundle.prov_names || {})[st.ine] || st.ine || "",
      lat: st.lat, lng: st.lng, horario: st.horario || "", price: Number(st.price),
    };
  }

  function buildRow(st, bundle, horizon, change) {
    const price = Number(st.price);
    const hk = String(horizon);
    const meta = (bundle.horizons || {})[hk] || {};
    const model = bundle.modeled && st.h && st.h[hk];
    const row = Object.assign(baseOf(st, bundle), { brand: st.brand || null, segment: st.segment || null });
    if (model) {
      const [predRaw, expChangeRaw, pd, pe, pu, residRaw] = model;
      const pred = Math.max(0.3, predRaw);
      const exp = Math.max(0.3, price + expChangeRaw);
      const delta = pred - price;
      row.pred = r(pred, 4);
      row.pred_change = r(delta, 4);
      row.pred_pct = r((pred / price - 1) * 100, 2);
      row.pred_lo = r(Math.max(0.3, pred + (meta.q05 != null ? meta.q05 : -0.02)), 3);
      row.pred_hi = r(pred + (meta.q95 != null ? meta.q95 : 0.02), 3);
      row.band_width = r(row.pred_hi - row.pred_lo, 3);
      row.expected_change = r(expChangeRaw, 4);
      row.pred_expected = r(exp, 4);
      row.expected_pct = r((exp / price - 1) * 100, 2);
      row.scenario_down = r(Math.max(0.3, price - (meta.move_down != null ? meta.move_down : 0.02)), 4);
      row.scenario_stay = r(price, 4);
      row.scenario_up = r(price + (meta.move_up != null ? meta.move_up : 0.02), 4);
      row.anchor = meta.anchor != null ? meta.anchor : null;
      row.resid_part = residRaw;
      row.adj = r(clamp(delta - change, -(bundle.max_adj || 0.035), bundle.max_adj || 0.035), 4);
      row.prob_down = pd; row.prob_stay = pe; row.prob_up = pu;
      row.confidence = Math.round(Math.max(pd, pe, pu));
      row.confidence_label = row.confidence >= 85 ? "Alta" : (row.confidence >= 65 ? "Media" : "Baja");
      row.direction = (pd >= pe && pd >= pu) ? "baja" : ((pu >= pd && pu >= pe) ? "sube" : "igual");
      row.model = "gbm";
      row.brand = st.brand || "Independiente";
      row.segment = st.segment || "independiente";
    } else {
      const pred = Math.max(0.3, price + change);
      const width = horizon <= 1 ? 0.015 : horizon <= 3 ? 0.024 : horizon <= 7 ? 0.040 : 0.060;
      row.pred = r(pred, 4);
      row.pred_change = r(pred - price, 4);
      row.pred_pct = r((pred / price - 1) * 100, 2);
      row.pred_lo = r(Math.max(0.3, pred - width), 3);
      row.pred_hi = r(pred + width, 3);
      row.band_width = r(row.pred_hi - row.pred_lo, 3);
      row.expected_change = r(pred - price, 4);
      row.pred_expected = r(pred, 4);
      row.expected_pct = r((pred / price - 1) * 100, 2);
      row.scenario_down = null; row.scenario_stay = r(price, 4); row.scenario_up = null;
      row.anchor = null; row.resid_part = null; row.adj = 0;
      row.prob_down = null; row.prob_stay = null; row.prob_up = null;
      row.confidence = 70; row.confidence_label = "Media";
      row.direction = row.pred_change > 0.003 ? "sube" : (row.pred_change < -0.003 ? "baja" : "igual");
      row.brand = st.brand || "Independiente";
      row.segment = st.segment || "independiente";
    }
    row.recommendation = recommendationFor(row);
    return row;
  }

  function pointOf(fc, horizon) {
    return (fc.points || []).find((p) => p.horizon === horizon) || (fc.points || [])[(fc.points || []).length - 1];
  }

  const DEFINITION = "La previsión de cada estación parte de la previsión de su zona (modelo estadístico validado) " +
    "y añade una corrección propia calculada con un modelo de árboles entrenado con el histórico diario de esa " +
    "gasolinera: su hueco con la provincia, su último cambio, los días sin tocar el precio, su volatilidad, su " +
    "marca y sus vecinas.";
  const AVISO = "Previsión estadística, no una promesa. El precio real puede ser distinto.";

  /* -------------------------------------------------------------- endpoints */
  async function apiStations(q) {
    const fuel = q.get("fuel") || "g95e5";
    const scope = q.get("scope") || "ccaa";
    const ccaa = q.get("ccaa");
    const provincia = q.get("provincia");
    const horizon = Number(q.get("horizon") || 14);
    if (!HORIZONS.includes(horizon)) throw httpError(400, "Plazo no válido");
    if (!["nacional", "ccaa", "provincia"].includes(scope)) throw httpError(400, "Ámbito no válido");
    const scopes = await loadScopes();
    let cc = null, pv = null;
    if (scope === "ccaa") {
      cc = (scopes.ccaa || []).find((c) => c.slug === ccaa);
      if (!cc) throw httpError(400, "Comunidad no válida");
    } else if (scope === "provincia") {
      pv = (scopes.provinces || []).find((x) => x.slug === provincia);
      if (!pv) throw httpError(400, "Provincia no válida");
    }
    const fc = await loadForecast(fuel, scope, scope === "ccaa" ? ccaa : null, scope === "provincia" ? provincia : null);
    const bundle = await loadBundle(fuel, scopes);
    const point = pointOf(fc, horizon);
    const changes = {};
    (fc.points || []).forEach((p) => { changes[String(p.horizon)] = r(p.change, 4); });
    let list = bundle.stations || [];
    if (scope === "ccaa") list = list.filter((s) => s.ccaa === cc.code);
    if (scope === "provincia") list = list.filter((s) => s.ine === pv.ine);
    const rows = list.filter((s) => s.price != null).map((s) => buildRow(s, bundle, horizon, point.change));
    rows.sort((a, b) => a.price - b.price || String(a.localidad).localeCompare(String(b.localidad), "es"));
    const prices = rows.map((x) => x.price);
    const model = ((bundle.horizons || {})[String(horizon)] || {}).model || { con_modelo: false };
    return {
      fuel, label: fc.label, scope, zona: scope === "nacional" ? null : (scope === "ccaa" ? ccaa : provincia),
      zona_nombre: fc.zona_nombre, horizon: point.horizon, date: point.date,
      change: r(point.change, 4), changes, change_pct: r((point.change / fc.current) * 100, 2),
      direction: point.direction, accuracy: (point.gate || {}).accuracy,
      count: rows.length,
      mean: prices.length ? r(mean(prices), 4) : null,
      min: prices.length ? Math.min(...prices) : null,
      max: prices.length ? Math.max(...prices) : null,
      updated: fc.as_of,
      source: "MITECO · Geoportal de Precios de Carburantes",
      station_model: model, definition: DEFINITION, aviso: AVISO, stations: rows,
    };
  }

  async function apiNearby(q) {
    const fuel = q.get("fuel") || "g95e5";
    const horizon = Number(q.get("horizon") || 1);
    const lat = Number(q.get("lat"));
    const lng = Number(q.get("lng"));
    const limit = Number(q.get("limit") || 30);
    if (!HORIZONS.includes(horizon)) throw httpError(400, "Plazo no válido");
    if (!isFinite(lat) || !isFinite(lng) || Math.abs(lat) > 90 || Math.abs(lng) > 180)
      throw httpError(400, "Coordenadas no válidas");
    const scopes = await loadScopes();
    const bundle = await loadBundle(fuel, scopes);
    const fc = await loadForecast(fuel, "nacional", null, null);
    const point = pointOf(fc, horizon);
    const chg = point ? point.change : 0;
    const cand = [];
    for (const s of bundle.stations || []) {
      if (s.lat == null || s.lng == null || s.price == null) continue;
      const d = haversine(lat, lng, s.lat, s.lng);
      if (d > 200) continue;
      cand.push([d, s]);
    }
    cand.sort((a, b) => a[0] - b[0]);
    const top = cand.slice(0, Math.max(1, Math.min(60, limit || 30)));
    const rows = top.map(([d, s]) => {
      const row = buildRow(s, bundle, horizon, chg);
      row.distance_km = r(d, 2);
      row.bearing = bearing(lat, lng, s.lat, s.lng);
      return row;
    });
    const model = ((bundle.horizons || {})[String(horizon)] || {}).model || { con_modelo: false };
    return {
      fuel, label: fc.label, horizon, date: point ? point.date : addDays(fc.as_of, horizon),
      lat, lng, count: rows.length, station_model: model, definition: DEFINITION, stations: rows,
    };
  }

  async function apiStation(id, q) {
    const fuel = q.get("fuel") || "g95e5";
    const horizon = Number(q.get("horizon") || 14);
    if (!HORIZONS.includes(horizon)) throw httpError(400, "Plazo no válido");
    const scopes = await loadScopes();
    const bundle = await loadBundle(fuel, scopes);
    const st = (bundle.stations || []).find((s) => String(s.id) === String(id));
    if (!st) throw httpError(404, "Gasolinera no encontrada");
    if (st.price == null) throw httpError(400, "Esa gasolinera no vende el combustible elegido");
    const ccaaSlug = (bundle.ccaa_slug || {})[st.ccaa] || null;
    const provSlug = (bundle.prov_slug || {})[st.ine] || null;
    const pick = await forecastWithFallback(fuel, ccaaSlug, provSlug);
    const fc = pick.fc;
    const point = pointOf(fc, horizon);
    const chg = Number(point.change || 0);
    const changes = {};
    (fc.points || []).forEach((p) => { changes[String(p.horizon)] = Number(p.change || 0); });
    const row = buildRow(st, bundle, horizon, chg);
    const price = Number(st.price);
    const model = ((bundle.horizons || {})[String(horizon)] || {}).model || { con_modelo: false };
    if (!row.brand) row.brand = "Independiente";
    if (!row.segment) row.segment = "independiente";
    row.prov_mean = (bundle.prov_mean || {})[st.ine] != null ? r(bundle.prov_mean[st.ine], 4) : null;
    row.gap_prov = row.prov_mean != null ? r(row.prov_mean - price, 4) : null;

    /* Histórico de la estación */
    const dates = bundle.hist_dates || [];
    const vals = (bundle.hist || {})[st.id] || [];
    const historyAll = [];
    for (let i = Math.max(0, vals.length - 90); i < vals.length; i++) {
      if (vals[i] != null) historyAll.push({ d: dates[i], v: Number(vals[i]) });
    }
    const history = historyAll.slice(-30);

    /* Competidoras más cercanas (6) con su precio esperado al mismo plazo */
    const nearest = [];
    for (const s of bundle.stations || []) {
      if (String(s.id) === String(st.id) || s.lat == null || s.lng == null || s.price == null) continue;
      nearest.push([haversine(st.lat, st.lng, s.lat, s.lng), s]);
    }
    nearest.sort((a, b) => a[0] - b[0]);
    const near6 = nearest.slice(0, 6);
    const aim = row.pred_expected != null ? row.pred_expected : row.pred;
    const neighbors = near6.map(([dist, other]) => {
      const o = buildRow(other, bundle, horizon, chg);
      const pred = o.pred_expected != null ? o.pred_expected : o.pred;
      return {
        id: other.id, rotulo: other.rotulo, localidad: other.localidad,
        direccion: other.direccion, price: o.price, pred,
        distance_km: r(dist, 2), saving_50l: r((aim - pred) * 50, 2),
        lat: other.lat, lng: other.lng, brand: o.brand, segment: o.segment,
      };
    });

    /* Predicción de la estación en todos los plazos */
    const baseDate = fc.as_of;
    const forecast = HORIZONS.map((hh) => {
      const rh = hh === horizon ? row : buildRow(st, bundle, hh, changes[String(hh)] || 0);
      const pt = pointOf(fc, hh);
      const fecha = hh === horizon && point ? point.date : (pt && pt.date) || addDays(baseDate, hh);
      return {
        horizon: hh, date: fecha,
        pred_expected: rh.pred_expected != null ? rh.pred_expected : rh.pred,
        expected_change: rh.expected_change != null ? rh.expected_change : rh.pred_change,
        expected_pct: rh.expected_pct != null ? rh.expected_pct : rh.pred_pct,
        pred: rh.pred, pred_change: rh.pred_change, pred_lo: rh.pred_lo, pred_hi: rh.pred_hi,
        confidence: rh.confidence, confidence_label: rh.confidence_label,
        direction: rh.direction, prob_down: rh.prob_down, prob_stay: rh.prob_stay,
        prob_up: rh.prob_up, scenario_down: rh.scenario_down,
        scenario_stay: rh.scenario_stay, scenario_up: rh.scenario_up,
      };
    });

    /* Motivos (mismo texto que el servidor) */
    const reasons = [];
    const plazo_txt = horizon === 1 ? "1 día" : `${horizon} días`;
    reasons.push(`La previsión de ${fc.zona_nombre} para dentro de ${plazo_txt} es ${n3(chg)} €/L (${chg > 0 ? "sube" : chg < 0 ? "baja" : "se queda igual"}).`);
    if (row.pred_expected != null) {
      reasons.push(`Precio esperado de esta estación a ${plazo_txt}: ${mag3(row.pred_expected)} €/L (${n4(row.expected_change || 0)} €/L). El precio más probable (moda) es ${mag3(row.pred)} €/L, con un ${row.confidence || 0} % de confianza en esa opción.`);
    }
    if (row.anchor != null) {
      reasons.push(`El ancla nacional marca ${n3(row.anchor)} €/L a ${plazo_txt} y la corrección de esta estación suma ${n4(row.resid_part || 0)} €/L; el cambio del modelo final es ${n3(row.pred_change || 0)} €/L.`);
    }
    if (Math.abs(row.adj || 0) >= 0.00005) {
      reasons.push(`Respecto a la previsión de su zona, esta estación suma ${n4(row.adj)} €/L por su hueco con la zona y el comportamiento de sus vecinas.`);
    } else {
      reasons.push("No se separa de la previsión de su zona.");
    }
    if (row.prob_stay != null) {
      reasons.push(`El modelo de árboles da ${row.prob_down.toFixed(0)} % de probabilidad de que baje, ${row.prob_stay.toFixed(0)} % de que se quede igual y ${row.prob_up.toFixed(0)} % de que suba (confianza ${row.confidence_label || ""}, ${row.confidence || 0} %).`);
      if (row.scenario_down != null && row.scenario_up != null) {
        reasons.push(`Los tres casos posibles a ${plazo_txt}: si baja, ${mag3(row.scenario_down)} €/L; si se queda igual, ${mag3(row.scenario_stay)} €/L; si sube, ${mag3(row.scenario_up)} €/L. El precio esperado es la media ponderada de los tres.`);
      }
    }
    const lastPrice = historyAll.length ? historyAll[historyAll.length - 1].v : price;
    const pm = row.prov_mean;
    if (pm != null) {
      const gp = pm - lastPrice;
      if (gp > 0.00005) reasons.push(`Está ${mag3(gp)} €/L por debajo de la media de su provincia.`);
      else if (gp < -0.00005) reasons.push(`Está ${mag3(gp)} €/L por encima de la media de su provincia.`);
    }
    if (vals.length) {
      let sc = 0;
      for (let i = vals.length - 2; i >= 0; i--) {
        const v = vals[i];
        if (v == null) continue;
        if (Math.abs(Number(v) - lastPrice) >= 5e-4) break;
        sc += 1;
      }
      if (sc > 0) reasons.push(`Lleva ${sc} día${sc !== 1 ? "s" : ""} seguido${sc !== 1 ? "s" : ""} sin cambiar el precio.`);
    }
    /* Vecinas a menos de 5 km: precio medio y cambio de ayer */
    const near5 = [];
    for (const s of bundle.stations || []) {
      if (String(s.id) === String(st.id) || s.lat == null || s.lng == null) continue;
      const d = haversine(st.lat, st.lng, s.lat, s.lng);
      if (d <= 5) near5.push([d, s]);
    }
    near5.sort((a, b) => a[0] - b[0]);
    const nbPrices = [], nbPrev = [];
    near5.slice(0, 8).forEach(([, s]) => {
      const hv = (bundle.hist || {})[s.id] || [];
      const lp = hv.length ? hv[hv.length - 1] : null;
      const pp = hv.length > 1 ? hv[hv.length - 2] : null;
      if (lp != null) nbPrices.push(Number(lp));
      if (lp != null && pp != null) nbPrev.push(Number(lp) - Number(pp));
    });
    if (nbPrices.length) {
      const gn = lastPrice - mean(nbPrices);
      if (Math.abs(gn) > 0.00005) reasons.push(`Frente a sus gasolineras vecinas (menos de 5 km) está ${n3(gn)} €/L (positivo = más cara).`);
    }
    if (nbPrev.length) {
      const cn = mean(nbPrev);
      if (Math.abs(cn) > 0.0005) reasons.push(`Sus vecinas cambiaron ayer de media ${n3(cn)} €/L.`);
    }
    const seg = ({ abanderada: "abanderada", low_cost: "low-cost", hipermercado: "de hipermercado", cooperativa: "cooperativa", independiente: "independiente" })[row.segment] || "independiente";
    reasons.push(`Es una estación ${seg} de la marca ${row.brand || "Independiente"}.`);

    return {
      station: row, fuel, label: fc.label, horizon,
      date: point ? point.date : addDays(baseDate, horizon),
      as_of: fc.as_of, scope: pick.scope, zona: pick.zona,
      zona_nombre: fc.zona_nombre, zone_change: r(chg, 4),
      zone_direction: pick.scope === "nacional" ? fc.direction : ((fc.points || []).find((p) => p.horizon === horizon) || {}).direction || fc.direction,
      zone_accuracy: point ? (point.gate || {}).accuracy : fc.accuracy,
      history, neighbors, forecast, reasons,
      definition: DEFINITION, aviso: AVISO, station_model: model,
    };
  }

  /* ------------------------------------------------------ enrutador /api/* */
  async function route(path, q, init) {
    if (path === "/api/scopes") return getJSON("scopes.json");
    if (path === "/api/forecast") {
      const fuel = q.get("fuel") || "g95e5";
      const scope = q.get("scope") || "nacional";
      return loadForecast(fuel, scope, q.get("ccaa"), q.get("provincia"));
    }
    if (path === "/api/stations") return apiStations(q);
    if (path === "/api/nearby") return apiNearby(q);
    if (path.startsWith("/api/station/")) {
      return apiStation(decodeURIComponent(path.slice("/api/station/".length)), q);
    }
    if (path === "/api/regions") {
      const fuel = q.get("fuel") || "g95e5";
      try { return await getJSON("regions/" + fuel + ".json"); }
      catch (e) { throw httpError(404, "No hay regiones publicadas para ese combustible."); }
    }
    if (path === "/api/live") return getJSON("live.json");
    if (path === "/api/market") {
      const live = await getJSON("live.json");
      return live.market || { ok: false };
    }
    if (path === "/api/news") {
      const live = await getJSON("live.json");
      const n = live.news || {};
      return Object.assign({}, n, { changed: false });
    }
    if (path === "/api/status") return getJSON("status.json");
    if (path === "/api/accuracy") return getJSON("accuracy.json");
    if (path === "/api/refresh" && (init && String(init.method || "GET").toUpperCase() === "POST")) {
      return { ok: true, static: true, detail: "Versión estática: los datos se regeneran solos cada 4 horas." };
    }
    if (path === "/api/health") {
      const b = await getJSON("build.json").catch(() => ({}));
      return { ok: true, static: true, built_at: b.built_at || null };
    }
    throw httpError(404, "No encontrado");
  }

  window.fetch = function (input, init) {
    const url = typeof input === "string" ? input : (input && input.url) || "";
    if (!url.startsWith("/api/")) return origFetch(input, init);
    const qi = url.indexOf("?");
    const path = qi >= 0 ? url.slice(0, qi) : url;
    const q = new URLSearchParams(qi >= 0 ? url.slice(qi + 1) : "");
    return route(path, q, init).then(
      (obj) => jsonResponse(obj, 200),
      (err) => jsonResponse({ detail: err.detail || err.message || "Error" }, err.status || 500)
    );
  };
})();
