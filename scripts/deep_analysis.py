"""Perfil del histórico por estación: cambios, inercia y techos de acierto."""
from __future__ import annotations

import numpy as np

from app.station_model import HISTORY_DAYS, Table, load_history, load_model, apply

FUELS = ("g95e5", "gasoleo-a")
HORIZONS = (1, 2, 3, 7, 14)


def main() -> None:
    hist = load_history(130)
    dates = list(hist)
    print("días", len(dates), dates[0], "→", dates[-1])
    for iso in dates[:3] + dates[-3:]:
        print(" ", iso, len(hist[iso]), "estaciones")
    for fuel in FUELS:
        table = Table(hist, fuel)
        P = np.array([table.rows[sid]["p"] for sid in table.sids], dtype=float)
        S, T = P.shape
        valid = np.isfinite(P)
        print(f"\n=== {fuel}: {S} estaciones × {T} días, "
              f"faltan {100*(1-valid.mean()):.2f} % ===")
        # cambios diarios
        d = P[:, 1:] - P[:, :-1]
        moved = np.abs(d) >= 5e-4
        ok = np.isfinite(d)
        print(f"cambia al día: {100*moved[ok].mean():.1f} % · "
              f"magnitud mediana del cambio: {np.median(np.abs(d[ok & moved]))*100:.2f} c · "
              f"p90: {np.percentile(np.abs(d[ok & moved]), 90)*100:.2f} c")
        ww = np.asarray(table.weekdays[1:])
        for wd in range(7):
            mask = ww == wd
            print(f"  dow {wd}: {100*moved[:, mask][ok[:, mask]].mean():.2f} %")
        for h in HORIZONS:
            chg = P[:, h:] - P[:, :-h]
            okh = np.isfinite(chg)
            dead = 0.001 if h <= 2 else (0.002 if h == 3 else (0.003 if h == 7 else 0.004))
            up = (chg > dead) & okh
            dn = (chg < -dead) & okh
            stay = okh & ~up & ~dn
            n = okh.sum()
            print(f"h={h:2d}: igual {100*stay.sum()/n:5.1f} % · sube {100*up.sum()/n:5.1f} % · "
                  f"baja {100*dn.sum()/n:5.1f} % · exacto (mismo €) "
                  f"{100*(np.abs(chg[okh]) < 5e-4).mean():5.1f} % · ±1c "
                  f"{100*(np.abs(chg[okh]) <= 0.010001).mean():5.1f} % · ±2c "
                  f"{100*(np.abs(chg[okh]) <= 0.020001).mean():5.1f} %")
        # estacionalidad: cambios por día de la semana
        # inercia: si no cambió ayer, ¿cambia hoy?
        prev_moved = np.abs(P[:, 1:-1] - P[:, :-2]) >= 5e-4
        next_moved = np.abs(P[:, 2:] - P[:, 1:-1]) >= 5e-4
        ok2 = np.isfinite(P[:, 2:]) & np.isfinite(P[:, 1:-1]) & np.isfinite(P[:, :-2])
        for flag, name in ((prev_moved, "cambió ayer"), (~prev_moved, "no cambió ayer")):
            m = flag & ok2
            print(f"  si {name}: cambia hoy {100*next_moved[m].mean():.1f} %")
        # persistencia de la dirección del cambio
        prev_sign = np.sign(P[:, 1:-1] - P[:, :-2])
        next_sign = np.sign(P[:, 2:] - P[:, 1:-1])
        m = (prev_moved) & ok2
        print(f"  tras subir, vuelve a subir: {100*((prev_sign > 0) & (next_sign > 0))[m].mean():.1f} % · "
              f"tras bajar, vuelve a bajar: {100*((prev_sign < 0) & (next_sign < 0))[m].mean():.1f} %")
        # cuántos cambios en 90 días por estación
        nchg = np.nansum(np.abs(np.diff(P, axis=1)) >= 5e-4, axis=1)
        print(f"  cambios por estación en {T-1} días: mediana {np.median(nchg):.0f}, "
              f"p10 {np.percentile(nchg,10):.0f}, p90 {np.percentile(nchg,90):.0f}, "
              f"máx {nchg.max():.0f}, 0 cambios: {int((nchg==0).sum())}")

    bundle = load_model()
    for fuel in FUELS:
        print(f"\nmodelo guardado {fuel}: "
              f"{sorted(bundle.get(fuel, {}).keys())} "
              f"usa_correccion={[bundle[fuel][h].get('usa_correccion') for h in sorted(bundle.get(fuel, {}), key=int)]}")


if __name__ == "__main__":
    main()
