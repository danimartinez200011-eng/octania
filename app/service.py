"""Orquestación: descarga, entrena con la mejor configuración, predice y aprende."""
from __future__ import annotations

import json
import statistics
import threading
import time
from datetime import date, datetime, timedelta, timezone

import numpy as np

from . import db, features, market, model, sources, station_gbm, station_model, zone_anchor
from .config import (CCAA, DATA, DEAD_ZONE, FUELS, HORIZONS, NEWS_MAX_ITEMS,
                     NEWS_MIN_SAMPLES, NEWS_PRIOR, PROVINCES, REFIT_EVERY)

_CACHE: dict[tuple, tuple[float, dict]] = {}
_LAST_NEWS_SIGNAL: dict = {"score": None}
_LOCK = threading.Lock()
_AUTO: dict = {"last_run": None, "last_ok": None, "last_error": None,
               "runs": 0, "seconds": None}
_SCHEDULER: dict = {"enabled": False, "interval_minutes": None,
                    "next_run": None, "last_tick": None}
_TTL = 900
DEFAULT_SPEC = {
    "set": "S5", "family": "mezcla", "lam": 10.0, "refit": REFIT_EVERY,
    "stack": [{"family": "delta", "lam": 10.0, "weight": 1.0}],
}
_CONFIG_PATH = DATA / "model_config.json"


def _spec_for(fuel: str, horizon: int) -> dict:
    try:
        cfg = json.loads(_CONFIG_PATH.read_text(encoding="utf-8"))
        best = cfg["best"].get(fuel, {}).get(str(horizon))
        if best:
            stack = best.get("stack") or [{
                "family": best.get("family", "delta"),
                "lam": float(best.get("lam", 10.0)),
                "weight": float(best.get("weight", 0.5)),
            }]
            return {
                "set": best.get("set", DEFAULT_SPEC["set"]),
                "family": best.get("family", "mezcla"),
                "lam": float(best.get("lam", 10.0)),
                "refit": int(best.get("refit", REFIT_EVERY)),
                "stack": stack,
            }
    except Exception:
        pass
    return dict(DEFAULT_SPEC)


def _columns(set_name: str) -> tuple[list[str], list[int]]:
    names = features.SETS.get(set_name, features.SETS["S3"])
    idx = [features.ALL_FEATURES.index(n) for n in names]
    return names, idx


def _typical_move(p: np.ndarray, days: int = 14, window: int = 730) -> float:
    n = min(len(p) - 1, window)
    diffs = [abs(float(p[-i] - p[-i - days])) for i in range(1, n - days)]
    return statistics.median(diffs) if diffs else 0.02


def _value_at(dates: list[date], p: np.ndarray, target_iso: str) -> float | None:
    try:
        target = date.fromisoformat(target_iso)
    except (ValueError, TypeError):
        return None
    for i in range(len(dates) - 1, -1, -1):
        if dates[i] <= target:
            return float(p[i])
    return None


def _zone(scope: str, provincia: str | None = None, ccaa: str | None = None) -> str | None:
    """Comprueba el ámbito y devuelve su identificador (None si es toda España)."""
    if scope == "nacional":
        return None
    if scope == "provincia":
        if provincia not in PROVINCES:
            raise ValueError(f"Provincia no válida: {provincia}")
        return provincia
    if scope == "ccaa":
        if ccaa not in CCAA:
            raise ValueError(f"Comunidad no válida: {ccaa}")
        return ccaa
    raise ValueError(f"Ámbito no válido: {scope}")


def _zone_name(scope: str, zona: str | None) -> str:
    if scope == "nacional" or not zona:
        return "Toda España"
    if scope == "ccaa":
        return CCAA[zona][0]
    return PROVINCES[zona][0]


def analyse(fuel: str, scope: str = "nacional", provincia: str | None = None,
            force: bool = False, store: bool = False, ccaa: str | None = None) -> dict:
    if fuel not in FUELS:
        raise ValueError(f"Combustible no válido: {fuel}")
    zona = _zone(scope, provincia, ccaa)
    key = (fuel, scope, zona or "")
    hit = _CACHE.get(key)
    if hit and not force and time.time() - hit[0] < _TTL:
        return hit[1]

    payload = sources.load_series(scope, zona, force=force)
    brent_rows = sources.load_fred("DCOILBRENTEU", force=force)
    eur_rows = sources.load_fred("DEXUSEU", force=force)
    al = sources.align(payload, brent_rows, eur_rows)
    ine = PROVINCES[zona][1] if scope == "provincia" else None
    al = sources.extend_with_hist(al, scope, zona)
    al = sources.augment(al, sources.load_current(force=force), ine,
                         zona if scope == "ccaa" else None)
    if fuel not in al["prices"]:
        raise ValueError("No hay datos de ese combustible en este ámbito.")

    dates, p = al["dates"], al["prices"][fuel]
    b, e = al["brent"], al["eurusd"]
    if len(p) < features.MIN_HISTORY + 60:
        raise ValueError("Histórico insuficiente para este ámbito.")

    # La prensa se refresca aparte (force=True en /api/refresh): así cuatro
    # combustibles no descargan veinte medios cuatro veces.
    news_items = sources.load_news()
    signal = sources.news_signal(news_items)
    # Cada zona guarda su historial por separado: "provincia:madrid", "ccaa:galicia"…
    scope_key = scope if not zona else f"{scope}:{zona}"
    with db.conn() as c:
        k_news, learned = _learn_news_weight(c, scope_key, fuel)

    now_price = float(p[-1])
    typical = _typical_move(p)
    points, metrics_by_h, drivers_out = [], {}, []

    for h in HORIZONS:
        spec = _spec_for(fuel, h)
        names, cols = _columns(spec["set"])
        X, y, idx, base = features.build(p, b, e, dates, h, features.ALL_FEATURES)
        Xi = X[:, cols]
        comps = {f"m{i}": c for i, c in enumerate(spec["stack"])}
        drift_now = float((now_price - p[-29]) * (h / 28.0))
        drift_eval = (p[idx] - p[idx - 28]) * (h / 28.0)
        # La deriva se llama igual que su hueco en la mezcla, para que su peso cuente.
        extra = {name: drift_eval for name, c in comps.items()
                 if c["family"] == "deriva"}
        m, w, weights = model.evaluate_stack(
            comps, Xi, y, idx, base, refit=spec["refit"], extra=extra,
            dead=DEAD_ZONE.get(h, 5e-4))
        m["lambda"] = spec["lam"]
        m["set"] = spec["set"]
        m["family"] = spec["family"]
        m["blend"] = round(w, 2)
        metrics_by_h[h] = m

        fits = {
            name: model.Fitter(c["family"], float(c["lam"]),
                               float(c.get("weight", 0.5)),
                               float(c.get("halflife", 0.0))).fit(Xi, y, base)
            for name, c in comps.items() if c["family"] != "deriva"
        }
        x_now = features.row_now(p, b, e, dates, features.ALL_FEATURES)[cols]
        if not weights:
            weights = {name: (1.0 if i == 0 else 0.0) for i, name in enumerate(comps)}
        preds_now = {
            name: (now_price + drift_now if c["family"] == "deriva"
                   else float(fits[name].predict(x_now, [now_price])[0]))
            for name, c in comps.items()
        }
        total_w = sum(weights.get(name, 0.0) for name in comps)
        if total_w > 0:  # los pesos deben sumar 1: si no, la cifra se encoge
            weights = {name: weights.get(name, 0.0) / total_w for name in comps}
        raw = float(sum(weights.get(name, 0.0) * preds_now[name] for name in comps))
        if not np.isfinite(raw):  # nunca enseñar un número roto
            raw = now_price
        fit = next((f for name, f in fits.items()
                    if comps[name]["family"] in ("delta", "hub")), next(iter(fits.values())))
        adj = k_news * signal["score"]
        raw = w * raw + (1 - w) * now_price
        yhat = float(np.clip(raw + adj, now_price - 0.20, now_price + 0.20))
        lo = yhat + m.get("band_lo", -0.03)
        hi = yhat + m.get("band_hi", 0.03)
        change = yhat - now_price
        # Listón: solo se da dirección si el cambio supera el corte que en el
        # pasado acertaba el objetivo. Si no, la respuesta honesta es "igual".
        g = m.get("gate") or {}
        # Un cambio más pequeño que la zona muerta del plazo no es ni sube ni
        # baja: es "se queda igual". Se combina con el corte del listón.
        dead = DEAD_ZONE.get(h, 5e-4)
        cut = max(float(g.get("cut") or 0.0), dead)

        if h == 14:
            drivers_out = features.top_drivers(
                names, fit.contributions(x_now), 5)

        points.append({
            "horizon": h,
            "date": (dates[-1] + timedelta(days=h)).isoformat(),
            "yhat": round(yhat, 4),
            "lo": round(lo, 4),
            "hi": round(hi, 4),
            "change": round(change, 4),
            "change_pct": round(change / now_price * 100, 2),
            "direction": "sube" if change > cut else ("baja" if change < -cut else "igual"),
            "gate": g,
            "news_adj": round(adj, 4),
            "confidence": _confidence(m, change, typical),
            "model": (f"{spec['set']} · mezcla de {len(comps)} · λ {spec['lam']:.0f}"
                      if len(comps) > 1 else
                      f"{spec['set']} · {spec['family']} · λ {spec['lam']:.0f}"),
        })

        if store:
            _store_prediction(fuel, scope_key, h, dates[-1], dates[-1] + timedelta(days=h),
                              now_price, yhat, lo, hi, adj, signal["score"], spec, m)

    p14 = next((x for x in points if x["horizon"] == 14), points[-1])
    movido = f"{abs(p14['change']):.3f}".replace(".", ",")
    if p14["change"] > 0.6 * typical:
        rec = {"action": "reposta", "label": "Reposta ahora",
               "text": f"La previsión sube {movido} €/l en dos semanas. "
                       "Mejor llenar el depósito ahora que más adelante."}
    elif p14["change"] < -0.6 * typical:
        rec = {"action": "espera", "label": "Espera si puedes",
               "text": f"La previsión baja {movido} €/l en dos semanas. "
                       "Si no te urge, llenar el depósito más adelante puede salir mejor."}
    else:
        rec = {"action": "igual", "label": "Se queda igual",
               "text": f"La previsión apenas cambia ({movido} €/l en dos semanas): "
                       "el precio se quedará prácticamente igual. No merece la pena cambiar de plan."}

    with db.conn() as c:
        live = _live_accuracy(c, scope_key, fuel)

    result = {
        "fuel": fuel,
        "label": FUELS[fuel],
        "scope": scope,
        "zona": zona,
        "zona_nombre": _zone_name(scope, zona),
        "provincia": zona if scope == "provincia" else None,
        "ccaa": zona if scope == "ccaa" else None,
        "as_of": dates[-1].isoformat(),
        "nowcast": bool(al.get("live_date")),
        "current": round(now_price, 4),
        "typical_move_14d": round(typical, 4),
        "history": [
            {"d": dates[i].isoformat(), "v": round(float(p[i]), 4)}
            for i in range(max(0, len(p) - 120), len(p))
        ],
        "points": points,
        "metrics": {str(k): v for k, v in metrics_by_h.items()},
        "drivers": drivers_out,
        "news": {
            "score": signal["score"], "n": signal["n"],
            "up": signal["up"], "down": signal["down"],
            "energy": signal.get("energy", 0),
            "weight": round(k_news, 4),
            "weight_kind": "aprendido" if learned else "inicial",
            "effect": round(adj, 4),
            "effect_cents": round(adj * 100, 2),
            "by_source": _source_counts(news_items),
            "breaking": signal.get("breaking", 0),
            "latest_at": signal.get("latest_at"),
            "newest_hours": signal.get("newest_hours"),
            "fetched_at": sources.news_fetched_at() or datetime.now(timezone.utc).isoformat(timespec="seconds"),
            # Primero los que hablan de carburante o crudo: son los que pesan.
            "items": sorted(news_items,
                            key=lambda it: (sources._focus(it.get("title", "")) > 0,
                                            it.get("published_at", "")),
                            reverse=True)[:NEWS_MAX_ITEMS],
        },
        "recommendation": rec,
        "live": live,
        "sources": [
            {"name": "MITECO · Geoportal de Precios de Carburantes y serie histórica de puntomuerto.es",
             "url": "https://geoportalgasolineras.es/"},
            {"name": "Brent y EUR/USD · FRED (Reserva Federal de San Luis)",
             "url": "https://fred.stlouisfed.org/series/DCOILBRENTEU"},
            {"name": "Noticias · 12 medios abiertos (Expansión, El País, Europa Press, ABC, "
                     "La Vanguardia, 20minutos, El Confidencial, elDiario.es, BolsaMania, "
                     "Investing, OilPrice) y Google News",
             "url": "https://news.google.com/"},
        ],
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    _CACHE[key] = (time.time(), result)
    return result


_INE_NAME = {ine: name for name, ine, _c in PROVINCES.values()}


def stations(fuel: str = "g95e5", scope: str = "ccaa", zona: str | None = None,
             horizon: int = 14, force: bool = False) -> dict:
    """Precio de hoy y precio previsto de cada gasolinera de la zona.

    El precio de hoy es el que publica el Ministerio para esa estación. La
    previsión de cada gasolinera es su precio de hoy más el cambio previsto de su
    zona más su corrección propia: su hueco con la provincia, su último cambio,
    los días que lleva sin tocar el precio, su volatilidad y su marca.
    """
    if fuel not in FUELS:
        raise ValueError(f"Combustible no válido: {fuel}")
    if horizon not in HORIZONS:
        raise ValueError(f"Plazo no válido: {horizon}")
    ccaa = zona if scope == "ccaa" else None
    provincia = zona if scope == "provincia" else None
    res = analyse(fuel, scope, provincia, force=force, ccaa=ccaa)
    point = next((p for p in res["points"] if p["horizon"] == horizon), res["points"][-1])
    changes = {str(p["horizon"]): round(float(p["change"]), 4) for p in res["points"]}
    code_ccaa = CCAA[ccaa][1] if ccaa else None
    ine = PROVINCES[provincia][1] if provincia else None

    rows = []
    for st in sources.load_stations(force=force):
        if code_ccaa and st["ccaa"] != code_ccaa:
            continue
        if ine and st["provincia"] != ine:
            continue
        price = st["prices"].get(fuel)
        if not price:
            continue
        rows.append({
            "id": st["id"],
            "rotulo": st["rotulo"],
            "direccion": st["direccion"],
            "localidad": st["localidad"],
            "cp": st["cp"],
            "ine": st["provincia"],
            "ccaa": st["ccaa"],
            "provincia": _INE_NAME.get(st["provincia"], st["provincia"]),
            "lat": st["lat"],
            "lng": st["lng"],
            "horario": st["horario"],
            "price": price,
        })
    # Media de cada provincia con este carburante: sirve de referencia a la estación.
    acc: dict[str, list[float]] = {}
    for r in rows:
        acc.setdefault(r["ine"], []).append(r["price"])
    prov_mean = {k: sum(v) / len(v) for k, v in acc.items()}
    for r in rows:
        r["prov_mean"] = round(prov_mean[r["ine"]], 4)
        r["gap_prov"] = round(r["prov_mean"] - r["price"], 4)
    info = station_gbm.apply(fuel, horizon, float(point["change"]), rows)
    if info is None:
        # Respaldo: modelo anterior por estación (ridge).
        bundle = station_model.load_model()
        info = station_model.apply(bundle, fuel, horizon, float(point["change"]), rows)
        model_h = (bundle.get(fuel, {}) or {}).get(str(horizon), {}) or {}
        info.update({
            "hit2": model_h.get("hit2_estacion"),
            "mae_zona": model_h.get("mae_zona"),
            "mae_estacion": model_h.get("mae_estacion"),
            "banda_q05": model_h.get("resid_q05", model_h.get("resid_q10")),
            "banda_q95": model_h.get("resid_q95", model_h.get("resid_q90")),
            "probabilidades": False,
        })
    rows.sort(key=lambda r: (r["price"], r["localidad"]))
    prices = [r["price"] for r in rows]
    current = res.get("current")
    return {
        "fuel": fuel,
        "label": FUELS[fuel],
        "scope": scope,
        "zona": zona,
        "zona_nombre": res["zona_nombre"],
        "horizon": point["horizon"],
        "date": point["date"],
        "change": round(float(point["change"]), 4),
        "changes": changes,
        "change_pct": round(point["change"] / current * 100, 2) if current else point["change_pct"],
        "direction": point["direction"],
        "accuracy": (point.get("gate") or {}).get("accuracy"),
        "count": len(rows),
        "mean": round(sum(prices) / len(prices), 4) if prices else None,
        "min": min(prices) if prices else None,
        "max": max(prices) if prices else None,
        "updated": res["as_of"],
        "source": "MITECO · Geoportal de Precios de Carburantes",
        "station_model": info,
        "definition": ("Acierto verificado: porcentaje de días en que el precio real quedó "
                      "a ±0,02 €/L de la previsión, medido fuera de muestra. No es el precio "
                      "exacto de una gasolinera. El precio esperado es la media de lo que "
                      "puede pasar; el más probable es la opción con más probabilidad. "
                      "Baja / igual / sube son probabilidades estimadas, no certezas."),
        "aviso": ("El precio de hoy es el oficial de cada estación. El precio esperado "
                  "combina sus probabilidades de baja, igual o sube con el tamaño medio "
                  "real de cada cambio; el precio más probable (moda) es el que se usa "
                  "para medir el acierto exacto. Son estimaciones: no son una certeza."),
        "stations": rows,
    }


def station_detail(station_id: str, fuel: str = "g95e5", horizon: int = 14,
                   scope: str | None = None, zona: str | None = None,
                   force: bool = False) -> dict:
    """Ficha completa de una gasolinera: su previsión, sus motivos y su entorno."""
    if fuel not in FUELS:
        raise ValueError("Combustible no válido")
    if horizon not in HORIZONS:
        raise ValueError("Plazo no válido")
    all_rows = sources.load_stations(force=force)
    st = next((r for r in all_rows if r["id"] == station_id), None)
    if st is None:
        raise KeyError("Gasolinera no encontrada")
    if not st["prices"].get(fuel):
        raise ValueError("Esa gasolinera no vende el combustible elegido")
    ccaa_slug = next((s for s, (_n, c) in CCAA.items() if c == st["ccaa"]), None)
    prov_slug = next((s for s, (_n, ine, _c) in PROVINCES.items() if ine == st["provincia"]), None)
    if scope not in (None, "ccaa", "provincia", "nacional"):
        raise ValueError("Ámbito no válido")
    # La ficha se calcula siempre en la zona real de la estación. Así es rápida
    # (no recalcula toda España ni una comunidad equivocada) y usa el mismo
    # cambio de zona que el resto de sus gasolineras vecinas.
    if scope is None or scope == "nacional":
        scope = "ccaa" if ccaa_slug else "provincia"
    if scope == "ccaa":
        if not ccaa_slug:
            raise KeyError("Gasolinera sin comunidad")
        zona = ccaa_slug
    else:
        if not prov_slug:
            raise KeyError("Gasolinera sin provincia")
        zona = prov_slug
    res = stations(fuel, scope, zona, horizon, force=force)
    row = next((r for r in res["stations"] if r["id"] == station_id), None)
    if row is None and ccaa_slug:  # la zona pedida no era la suya: usar la suya
        scope, zona = "ccaa", ccaa_slug
        res = stations(fuel, scope, zona, horizon, force=force)
        row = next((r for r in res["stations"] if r["id"] == station_id), None)
    if row is None:
        raise KeyError("Gasolinera no encontrada en su zona")

    table = station_gbm.live_table(fuel) or station_model.table_for(fuel)
    reasons: list[str] = []

    def n3(v: float) -> str:
        return f"{v:+.3f}".replace(".", ",")

    def n4(v: float) -> str:
        return f"{v:+.4f}".replace(".", ",")

    plazo_txt = "1 día" if horizon == 1 else f"{horizon} días"
    chg = float(res["change"])
    reasons.append(
        f"La previsión de {res['zona_nombre']} para dentro de {plazo_txt} es "
        f"{n3(chg)} €/L ({'sube' if chg > 0 else 'baja' if chg < 0 else 'se queda igual'}).")
    if row.get("pred_expected") is not None:
        pe = f"{float(row['pred_expected']):.3f}".replace(".", ",")
        pc = f"{float(row['pred']):.3f}".replace(".", ",")
        reasons.append(
            f"Precio esperado de esta estación a {plazo_txt}: {pe} €/L "
            f"({n4(float(row.get('expected_change') or 0.0))} €/L). El precio más "
            f"probable (moda) es {pc} €/L, con un {row.get('confidence', 0)} % de "
            "confianza en esa opción.")
    if row.get("anchor") is not None:
        reasons.append(
            f"El ancla nacional marca {n3(row['anchor'])} €/L a {plazo_txt} y la "
            f"corrección de esta estación suma {n4(row.get('resid_part') or 0.0)} €/L; "
            f"el cambio del modelo final es {n3(row.get('pred_change', 0.0))} €/L.")
    if abs(row.get("adj", 0.0)) >= 0.00005:
        reasons.append(
            f"Respecto a la previsión de su zona, esta estación suma {n4(row['adj'])} €/L "
            "por su hueco con la zona y el comportamiento de sus vecinas.")
    else:
        reasons.append("No se separa de la previsión de su zona.")
    if row.get("prob_stay") is not None:
        reasons.append(
            f"El modelo de árboles da {row['prob_down']:.0f} % de probabilidad de que baje, "
            f"{row['prob_stay']:.0f} % de que se quede igual y {row['prob_up']:.0f} % de que suba "
            f"(confianza {row.get('confidence_label', '')}, {row.get('confidence', 0)} %).")
        if row.get("scenario_down") is not None and row.get("scenario_up") is not None:
            sd = f"{float(row['scenario_down']):.3f}".replace(".", ",")
            ss = f"{float(row['scenario_stay']):.3f}".replace(".", ",")
            su = f"{float(row['scenario_up']):.3f}".replace(".", ",")
            reasons.append(
                f"Los tres casos posibles a {plazo_txt}: si baja, {sd} €/L; si se queda "
                f"igual, {ss} €/L; si sube, {su} €/L. El precio esperado es la media "
                "ponderada de los tres.")
    if table is not None and station_id in table.rows:
        rdata = table.rows[station_id]
        last = table.n - 1
        vals = rdata["p"]
        last_price = next((v for v in reversed(vals) if v is not None), None)
        if last_price is not None:
            pm = table.prov_mean[last].get(rdata["prov"])
            if pm is not None:
                gp = pm - last_price
                gp_txt = f"{abs(gp):.3f}".replace(".", ",")
                if gp > 0.00005:
                    reasons.append(f"Está {gp_txt} €/L por debajo de la media de su provincia.")
                elif gp < -0.00005:
                    reasons.append(f"Está {gp_txt} €/L por encima de la media de su provincia.")
            sc = 0
            for v in reversed(vals[:-1]):
                if v is None:
                    continue
                if abs(v - last_price) >= 5e-4:
                    break
                sc += 1
            if sc > 0:
                reasons.append(f"Lleva {sc} día{'s' if sc != 1 else ''} seguido{'s' if sc != 1 else ''} sin cambiar el precio.")
            nbp = []
            nbp_prev = []
            for nid in table.neighbors.get(station_id, ()):
                nr = table.rows.get(nid)
                if not nr:
                    continue
                if nr["p"][last] is not None:
                    nbp.append(nr["p"][last])
                if last > 0 and nr["p"][last] is not None and nr["p"][last - 1] is not None:
                    nbp_prev.append(nr["p"][last] - nr["p"][last - 1])
            if nbp:
                gn = last_price - statistics.fmean(nbp)
                if abs(gn) > 0.00005:
                    reasons.append(
                        f"Frente a sus gasolineras vecinas (menos de 5 km) está "
                        f"{n3(gn)} €/L (positivo = más cara).")
            if nbp_prev:
                cn = statistics.fmean(nbp_prev)
                if abs(cn) > 0.0005:
                    reasons.append(f"Sus vecinas cambiaron ayer de media {n3(cn)} €/L.")
    seg = {"abanderada": "abanderada", "low_cost": "low-cost",
           "hipermercado": "de hipermercado", "cooperativa": "cooperativa",
           "independiente": "independiente"}.get(row.get("segment", ""), "independiente")
    reasons.append(f"Es una estación {seg} de la marca {row.get('brand', 'Independiente')}.")

    # Histórico reciente de esta estación (30 días).
    history = []
    if table is not None and station_id in table.rows:
        vals = table.rows[station_id]["p"][-30:]
        ds = table.dates[-30:]
        history = [{"d": d, "v": round(float(v), 3)}
                   for d, v in zip(ds, vals) if v is not None]

    # Predicción a medida de esta estación para todos los plazos.
    changes = res.get("changes") or {}
    base_date = date.fromisoformat(res["updated"])
    forecast = []
    for hh in HORIZONS:
        if hh == horizon:
            r_h, date_h = row, res["date"]
        else:
            ch = float(changes.get(str(hh), 0.0))
            rr = dict(row)
            info = station_gbm.apply(fuel, hh, ch, [rr])
            if info is None:
                station_model.apply(station_model.load_model(), fuel, hh, ch, [rr])
            r_h = rr
            date_h = (base_date + timedelta(days=hh)).isoformat()
        forecast.append({
            "horizon": hh,
            "date": date_h,
            "pred_expected": r_h.get("pred_expected", r_h["pred"]),
            "expected_change": r_h.get("expected_change", r_h["pred_change"]),
            "expected_pct": r_h.get("expected_pct", r_h["pred_pct"]),
            "pred": r_h["pred"],
            "pred_change": r_h["pred_change"],
            "pred_lo": r_h["pred_lo"],
            "pred_hi": r_h["pred_hi"],
            "confidence": r_h.get("confidence"),
            "confidence_label": r_h.get("confidence_label"),
            "direction": r_h.get("direction"),
            "prob_down": r_h.get("prob_down"),
            "prob_stay": r_h.get("prob_stay"),
            "prob_up": r_h.get("prob_up"),
            "scenario_down": r_h.get("scenario_down"),
            "scenario_stay": r_h.get("scenario_stay"),
            "scenario_up": r_h.get("scenario_up"),
        })

    # Competidoras más cercanas y ahorro para un depósito de 50 L.
    pred_by_id = {r["id"]: r for r in res["stations"]}
    by_id = {r["id"]: r for r in all_rows}
    neighbors = []
    if table is not None:
        for dist, nid in table.nearest(station_id, 6):
            other = by_id.get(nid)
            if other is None:
                continue
            price = other["prices"].get(fuel)
            if not price:
                continue
            if nid in pred_by_id:
                o = pred_by_id[nid]
                pred = o.get("pred_expected", o["pred"])
            else:
                pred = round(price + chg, 3)
            aim = row.get("pred_expected", row["pred"])
            neighbors.append({
                "id": nid,
                "rotulo": other["rotulo"],
                "localidad": other["localidad"],
                "direccion": other["direccion"],
                "price": price,
                "pred": pred,
                "distance_km": round(float(dist), 2),
                "saving_50l": round((aim - pred) * 50, 2),
                "lat": other.get("lat"),
                "lng": other.get("lng"),
                "brand": pred_by_id.get(nid, {}).get("brand"),
                "segment": pred_by_id.get(nid, {}).get("segment"),
            })

    return {
        "station": row,
        "fuel": fuel,
        "label": FUELS[fuel],
        "horizon": horizon,
        "date": res["date"],
        "as_of": res["updated"],
        "scope": res["scope"],
        "zona": res["zona"],
        "zona_nombre": res["zona_nombre"],
        "zone_change": chg,
        "zone_direction": res["direction"],
        "zone_accuracy": res.get("accuracy"),
        "history": history,
        "neighbors": neighbors,
        "forecast": forecast,
        "reasons": reasons,
        "definition": res.get("definition"),
        "aviso": res["aviso"],
        "station_model": res.get("station_model"),
    }


_CCAA_BY_CODE = {code: slug for slug, (_n, code) in CCAA.items()}
_PROV_BY_CODE = {ine: slug for slug, (_n, ine, _c) in PROVINCES.items()}
_COMPASS = ("N", "NE", "E", "SE", "S", "SO", "O", "NO")


def _bearing(lat1: float, lng1: float, lat2: float, lng2: float) -> str:
    """Punto cardinal aproximado desde el punto 1 hasta el punto 2."""
    import math
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lng2 - lng1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    deg = (math.degrees(math.atan2(x, y)) + 360.0) % 360.0
    return _COMPASS[int((deg + 22.5) // 45) % 8]


def nearby(fuel: str = "g95e5", lat: float = 0.0, lng: float = 0.0,
           horizon: int = 1, limit: int = 30, force: bool = False) -> dict:
    """Gasolineras más cercanas a un punto, con su precio de hoy y su previsión.

    No recalcula la previsión de ninguna comunidad: el modelo de árboles da a
    cada estación su propia corrección y sus probabilidades a partir de su
    histórico. Así responde aunque el punto esté lejos de la zona elegida.
    """
    if fuel not in FUELS:
        raise ValueError(f"Combustible no válido: {fuel}")
    if horizon not in HORIZONS:
        raise ValueError("Plazo no válido")
    try:
        lat, lng = float(lat), float(lng)
    except (TypeError, ValueError):
        raise ValueError("Coordenadas no válidas")
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
        raise ValueError("Coordenadas no válidas")
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 30
    limit = max(1, min(limit, 60))
    cand: list[tuple[float, dict]] = []
    for st in sources.load_stations(force=force):
        price = st["prices"].get(fuel)
        if not price or st.get("lat") is None or st.get("lng") is None:
            continue
        d = float(station_model._haversine_km(lat, lng, st["lat"], st["lng"]))
        if d > 200.0:  # más lejos que eso ya no es "cerca"
            continue
        cand.append((d, st))
    cand.sort(key=lambda x: x[0])
    cand = cand[:limit]
    rows: list[dict] = []
    for d, st in cand:
        rows.append({
            "id": st["id"],
            "rotulo": st["rotulo"],
            "direccion": st["direccion"],
            "localidad": st["localidad"],
            "cp": st["cp"],
            "ine": st["provincia"],
            "ccaa": st["ccaa"],
            "provincia": _INE_NAME.get(st["provincia"], st["provincia"]),
            "ccaa_slug": _CCAA_BY_CODE.get(st["ccaa"]),
            "provincia_slug": _PROV_BY_CODE.get(st["provincia"]),
            "lat": st["lat"],
            "lng": st["lng"],
            "horario": st["horario"],
            "price": price,
            "distance_km": round(d, 2),
            "bearing": _bearing(lat, lng, st["lat"], st["lng"]),
        })
    try:
        anchor_change = float(zone_anchor.latest_for(fuel, horizon))
    except Exception:
        anchor_change = 0.0
    info = station_gbm.apply(fuel, horizon, anchor_change, rows)
    if info is None:
        bundle = station_model.load_model()
        info = station_model.apply(bundle, fuel, horizon, anchor_change, rows)
        model_h = (bundle.get(fuel, {}) or {}).get(str(horizon), {}) or {}
        info.update({
            "hit2": model_h.get("hit2_estacion"),
            "mae_zona": model_h.get("mae_zona"),
            "mae_estacion": model_h.get("mae_estacion"),
            "banda_q05": model_h.get("resid_q05", model_h.get("resid_q10")),
            "banda_q95": model_h.get("resid_q95", model_h.get("resid_q90")),
            "probabilidades": False,
        })
    date_h = None
    try:
        cur = sources.load_current(force=False)
        if cur.get("fecha"):
            date_h = (date.fromisoformat(cur["fecha"]) + timedelta(days=horizon)).isoformat()
    except Exception:
        date_h = None
    return {
        "fuel": fuel,
        "label": FUELS[fuel],
        "horizon": horizon,
        "date": date_h,
        "lat": lat,
        "lng": lng,
        "count": len(rows),
        "station_model": info,
        "definition": ("El precio de hoy es el oficial del Ministerio. El precio esperado y "
                       "las probabilidades de baja, igual o sube salen del modelo de árboles "
                       "de cada estación; son estimaciones, no certezas."),
        "stations": rows,
    }


def regions(fuel: str = "g95e5", force: bool = False) -> dict:
    """Precio de hoy en cada comunidad autónoma y número de gasolineras."""
    if fuel not in FUELS:
        raise ValueError(f"Combustible no válido: {fuel}")
    rows = sources.load_stations(force=force)
    out = []
    for slug, (name, code) in CCAA.items():
        prices = [st["prices"][fuel] for st in rows
                  if st["ccaa"] == code and fuel in st["prices"]]
        if not prices:
            continue
        out.append({
            "slug": slug,
            "name": name,
            "n": len(prices),
            "mean": round(sum(prices) / len(prices), 4),
            "min": min(prices),
            "max": max(prices),
        })
    out.sort(key=lambda r: r["mean"])
    cur = sources.load_current(force=force)
    return {
        "fuel": fuel,
        "label": FUELS[fuel],
        "fecha": cur.get("fecha"),
        "total": sum(r["n"] for r in out),
        "ccaa": out,
    }


def _confidence(m: dict, change: float, typical: float) -> int:
    if not m:
        return 0
    ratio = m.get("mae", 0.03) / max(typical, 1e-6)
    base = 100 - min(ratio, 2.0) * 40
    if abs(change) < 0.3 * typical:
        base -= 10
    if m.get("direction_acc", 50) > 55:
        base += 5
    return int(max(5, min(95, round(base))))


def _store_prediction(fuel, scope, h, base_date, target, base_price,
                      yhat, lo, hi, adj, news_score, spec, m) -> None:
    direction = "sube" if yhat - base_price > 0.005 else ("baja" if yhat - base_price < -0.005 else "igual")
    version = f"{spec['set']}:{spec['family']}:{spec['lam']:.0f}"
    with db.conn() as c:
        c.execute(
            """INSERT OR REPLACE INTO predictions
               (created_at, scope, fuel, horizon, base_date, target_date, base_price,
                yhat, lo, hi, direction, news_adj, news_score, version)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (db.now(), scope, fuel, h, base_date.isoformat(), target.isoformat(),
             base_price, yhat, lo, hi, direction, adj, news_score, version),
        )
        c.execute(
            """INSERT INTO runs (created_at, scope, fuel, horizon, lam, mape, mae, dir_acc,
               coverage, skill, n, version) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (db.now(), scope, fuel, h, spec["lam"], m.get("mape"), m.get("mae"),
             m.get("direction_acc"), m.get("coverage90"), m.get("skill_vs_naive"),
             m.get("n"), version),
        )


def _learn_news_weight(c, scope: str, fuel: str) -> tuple[float, bool]:
    """Cuánto mueve la prensa. Empieza con un peso pequeño y luego se aprende."""
    rows = c.execute(
        """SELECT yhat, base_price, news_score, actual FROM predictions
           WHERE scope=? AND fuel=? AND horizon=14 AND actual IS NOT NULL
             AND news_score IS NOT NULL ORDER BY base_date DESC LIMIT 400""",
        (scope, fuel)).fetchall()
    if len(rows) < NEWS_MIN_SAMPLES:
        return NEWS_PRIOR, False
    x = np.asarray([r["news_score"] for r in rows], dtype=float)
    y = np.asarray([r["actual"] - r["yhat"] for r in rows], dtype=float)
    if np.std(x) < 1e-6:
        return NEWS_PRIOR, False
    k = float(np.dot(x, y) / (np.dot(x, x) + 1e-3))
    return max(-0.03, min(0.03, k)), True


def _news_items_view(items: list[dict], limit: int = 24) -> list[dict]:
    """Titulares con la marca de última hora puesta de forma explícita."""
    now = datetime.now(timezone.utc)
    out = []
    for it in sorted(items,
                     key=lambda x: (sources._focus(x.get("title", "")) > 0,
                                    x.get("published_at", "")),
                     reverse=True)[:limit]:
        row = dict(it)
        try:
            age_h = max((now - datetime.fromisoformat(row["published_at"])).total_seconds() / 3600, 0)
        except Exception:
            age_h = 99.0
        row["is_breaking"] = bool(
            age_h <= 2.0 and sources._focus(row.get("title", "")) > 0
            and abs(float(row.get("score", 0.0))) > 0)
        row["age_hours"] = round(age_h, 2)
        out.append(row)
    return out


def react_to_news(force: bool = True) -> dict:
    """Refresca la prensa y mueve la previsión solo si la señal cambia.

    La señal se calcula con los titulares. Si cambia de forma clara, se limpia
    la caché de previsiones para que el siguiente cálculo ya la tenga en cuenta.
    """
    items = sources.load_news(force=force)
    sig = sources.news_signal(items)
    prev = _LAST_NEWS_SIGNAL.get("score")
    changed = prev is None or abs(float(sig["score"]) - float(prev)) > 0.02
    if changed:
        _CACHE.clear()
    _LAST_NEWS_SIGNAL["score"] = float(sig["score"])
    return {"signal": sig, "items": _news_items_view(items, 24), "changed": changed,
            "fetched_at": sources.news_fetched_at()}


def live(force_news: bool = False) -> dict:
    """Mercado en vivo, prensa reciente y su efecto sobre la previsión."""
    if force_news:
        news_out = react_to_news(True)
    else:
        items = sources.load_news()
        news_out = {
            "signal": sources.news_signal(items),
            "items": _news_items_view(items, 24),
            "changed": False,
            "fetched_at": sources.news_fetched_at(),
        }
    return {
        "market": market.live_quotes(),
        "news": news_out,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "auto_refresh_seconds": 60,
    }


def _source_counts(items: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for it in items:
        name = it.get("source") or "Otros"
        out[name] = out.get(name, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def _live_accuracy(c, scope: str, fuel: str) -> dict:
    """Acierto real de las predicciones guardadas y ya comprobadas.

    El error se mide contra la previsión (`yhat`), no contra el precio de hoy.
    La dirección solo cuenta los días en que el modelo se mojó (sube o baja).
    """
    row = c.execute(
        """SELECT COUNT(*) n,
                  AVG(ABS(actual - yhat)) mae,
                  AVG(ABS(actual - yhat)/base_price)*100 mape,
                  AVG(CASE WHEN ABS(actual - yhat) <= 0.01 THEN 1.0 ELSE 0.0 END)*100 hit1,
                  AVG(CASE WHEN ABS(actual - yhat) <= 0.02 THEN 1.0 ELSE 0.0 END)*100 hit2,
                  AVG(CASE WHEN direction='igual' THEN NULL
                           WHEN (actual-base_price>0 AND direction='sube')
                             OR (actual-base_price<0 AND direction='baja')
                           THEN 1.0 ELSE 0.0 END)*100 hit,
                  MAX(resolved_at) last_resolved_at
           FROM predictions WHERE scope=? AND fuel=? AND actual IS NOT NULL""",
        (scope, fuel)).fetchone()
    n = int(row["n"] or 0)
    return {
        "n": n,
        "mae": round(row["mae"], 4) if row["mae"] is not None else None,
        "mape": round(row["mape"], 2) if row["mape"] is not None else None,
        "hit1": round(row["hit1"], 1) if row["hit1"] is not None else None,
        "hit2": round(row["hit2"], 1) if row["hit2"] is not None else None,
        "direction_acc": round(row["hit"], 1) if row["hit"] is not None else None,
        "last_resolved_at": row["last_resolved_at"],
        "note": ("Sin historial aún. Se rellena cuando maduran las predicciones guardadas."
                 if n == 0 else "Acierto medido con las predicciones guardadas por esta app."),
    }


def refresh(force: bool = True, store_news: bool = True) -> dict:
    with _LOCK:
        out: dict = {"updated": [], "resolved": 0, "news": 0, "sources": 0, "errors": []}
        try:
            payload = sources.load_series("nacional", None, force=force)
            brent_rows = sources.load_fred("DCOILBRENTEU", force=force)
            eur_rows = sources.load_fred("DEXUSEU", force=force)
            news_items = sources.load_news(force=True)
            al = sources.extend_with_hist(sources.align(payload, brent_rows, eur_rows))
            al = sources.augment(al, sources.load_current(force=force))
        except Exception as exc:
            out["errors"].append(str(exc))
            return out

        # La señal de prensa se actualiza antes de recalcular: si cambia de
        # forma clara, se tira la caché para que las previsiones la usen ya.
        sig = sources.news_signal(news_items)
        prev = _LAST_NEWS_SIGNAL.get("score")
        if prev is None or abs(float(sig["score"]) - float(prev)) > 0.02:
            _CACHE.clear()
        _LAST_NEWS_SIGNAL["score"] = float(sig["score"])

        dates = al["dates"]
        with db.conn() as c:
            pending = c.execute(
                "SELECT id, fuel, target_date, base_price, yhat FROM predictions WHERE actual IS NULL"
            ).fetchall()
        resolved = 0
        with db.conn() as c:
            for r in pending:
                series = al["prices"].get(r["fuel"])
                if series is None:
                    continue
                actual = _value_at(dates, series, r["target_date"])
                if actual is None:
                    continue
                c.execute(
                    "UPDATE predictions SET actual=?, err=?, resolved_at=? WHERE id=?",
                    (actual, actual - r["yhat"], db.now(), r["id"]))
                resolved += 1
            if store_news:
                for it in news_items:
                    c.execute(
                        """INSERT OR IGNORE INTO news
                           (fetched_at, published_at, title, link, source, score, tags)
                           VALUES (?,?,?,?,?,?,?)""",
                        (db.now(), it["published_at"], it["title"], it["link"],
                         it["source"], it["score"], ",".join(it["tags"])))
            db.set_meta(c, "last_refresh", db.now())
        out["resolved"] = resolved
        out["news"] = len(news_items)
        out["sources"] = len(_source_counts(news_items))
        for fuel in FUELS:
            if fuel not in al["prices"]:
                continue
            try:
                analyse(fuel, "nacional", None, force=False, store=True)
                out["updated"].append(fuel)
            except Exception as exc:
                out["errors"].append(f"{fuel}: {exc}")
        try:
            zone_anchor.refresh_latest()
        except Exception as exc:
            out["errors"].append(f"ancla: {exc}")
        station_gbm.clear_cache()
        return out


def auto_update_step() -> dict:
    """Un ciclo completo de actualización: precios, prensa, mercado e histórico.

    Lo llama el hilo de fondo del servidor cada pocos minutos. Si algo falla,
    se conserva la última copia buena y se anota el error; nunca rompe la web.
    """
    t0 = time.time()
    out: dict = {"ok": False, "errors": [],
                 "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    try:
        # Actualización ligera: prensa siempre; precios cada 30 min; serie y
        # crudo cada 6 h (lo marca la caché de cada fuente). El botón manual
        # "Actualizar datos" sí fuerza la descarga completa.
        res = refresh(force=False)
        out["refresh"] = res
        out["errors"].extend(res.get("errors") or [])
        items = sources.load_news()
        sig = sources.news_signal(items)
        prev = _LAST_NEWS_SIGNAL.get("score")
        if prev is None or abs(float(sig["score"]) - float(prev)) > 0.02:
            _CACHE.clear()
        _LAST_NEWS_SIGNAL["score"] = float(sig["score"])
        try:
            station_model.sync_today(force=True)
            station_gbm.clear_cache()
        except Exception as exc:
            out["errors"].append(f"histórico: {exc}")
        try:
            zone_anchor.refresh_latest()
        except Exception as exc:
            out["errors"].append(f"ancla: {exc}")
        try:
            mkt = market.live_quotes(force=True)
            out["market"] = {"ok": bool(mkt.get("ok")), "stale": bool(mkt.get("stale"))}
        except Exception as exc:
            out["errors"].append(f"mercado: {exc}")
        out["ok"] = not out["errors"]
    except Exception as exc:
        out["errors"].append(str(exc))
    secs = round(time.time() - t0, 1)
    out["seconds"] = secs
    _AUTO.update({
        "last_run": out["at"], "last_ok": out["ok"],
        "last_error": "; ".join(out["errors"])[:300] or None,
        "runs": int(_AUTO.get("runs") or 0) + 1, "seconds": secs,
    })
    try:
        with db.conn() as c:
            db.set_meta(c, "last_auto_update", out["at"])
            db.set_meta(c, "auto_update_ok", "1" if out["ok"] else "0")
            db.set_meta(c, "auto_update_error", _AUTO["last_error"] or "")
            db.set_meta(c, "auto_update_runs", str(_AUTO["runs"]))
    except Exception:
        pass
    return out


def _file_meta(path) -> dict:
    try:
        st = path.stat()
        return {
            "updated_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(timespec="seconds"),
            "age_minutes": round(max(time.time() - st.st_mtime, 0.0) / 60.0, 1),
            "bytes": st.st_size,
        }
    except Exception:
        return {"updated_at": None, "age_minutes": None, "bytes": None}


def status() -> dict:
    """Estado de frescura de todos los datos, sin descargar nada."""
    out: dict = {"ok": True, "time": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    cur: dict = {}
    try:
        cur = json.loads((DATA / "current.json").read_text(encoding="utf-8"))
    except Exception:
        pass
    prices = {"fecha": cur.get("fecha"), "estaciones": cur.get("estaciones"),
              "disponible": bool(cur.get("disponible"))}
    prices.update(_file_meta(DATA / "current.json"))
    out["prices"] = prices

    news = {"n": 0, "fetched_at": sources.news_fetched_at()}
    try:
        news["n"] = len(json.loads((DATA / "news.json").read_text(encoding="utf-8")))
    except Exception:
        pass
    news.update(_file_meta(DATA / "news.json"))
    out["news"] = news

    try:
        out["market"] = market.cache_info()
    except Exception:
        out["market"] = {"ok": False}

    cfg: dict = {}
    try:
        cfg = json.loads((DATA / "model_config.json").read_text(encoding="utf-8"))
    except Exception:
        pass
    model_info = {"config_updated_at": _file_meta(DATA / "model_config.json")["updated_at"],
                  "fuels": sorted((cfg.get("best") or {}).keys())}
    try:
        bundle = json.loads((DATA / "station_model.json").read_text(encoding="utf-8"))
        days = bundle.get("dias") or []
        model_info.update({
            "dias": len(days),
            "history_days": bundle.get("history_days"),
            "desde": days[0] if days else None,
            "hasta": days[-1] if days else None,
            "combustibles": sorted((bundle.get("combustibles") or {}).keys()),
        })
    except Exception:
        pass
    model_info.update(_file_meta(DATA / "station_model.json"))
    try:
        gmeta = json.loads((DATA / "station_gbm" / "meta.json").read_text(encoding="utf-8"))
        models = gmeta.get("models") or {}
        model_info["gbm"] = {
            "combustibles": sorted(models.keys()),
            "modelos": sum(len(v) for v in models.values()),
            "features": len(gmeta.get("features") or []),
            "actualizado": gmeta.get("updated"),
        }
    except Exception:
        pass
    out["model"] = model_info

    try:
        out["history"] = station_model.history_stats()
    except Exception:
        out["history"] = {"dias": 0}

    database = {"predictions": 0, "resolved": 0, "last_refresh": None,
                "last_auto_update": None, "auto_update_ok": None,
                "auto_update_error": None, "auto_update_runs": 0}
    try:
        with db.conn() as c:
            database["predictions"] = c.execute("SELECT COUNT(*) n FROM predictions").fetchone()["n"]
            database["resolved"] = c.execute(
                "SELECT COUNT(*) n FROM predictions WHERE actual IS NOT NULL").fetchone()["n"]
            database["last_refresh"] = db.get_meta(c, "last_refresh")
            database["last_auto_update"] = db.get_meta(c, "last_auto_update")
            ok = db.get_meta(c, "auto_update_ok")
            database["auto_update_ok"] = None if ok is None else ok == "1"
            database["auto_update_error"] = db.get_meta(c, "auto_update_error") or None
            database["auto_update_runs"] = int(db.get_meta(c, "auto_update_runs") or 0)
    except Exception:
        pass
    out["database"] = database
    out["auto"] = dict(_AUTO)
    out["scheduler"] = dict(_SCHEDULER)
    return out
