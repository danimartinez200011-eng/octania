"""Comprueba que las 19 comunidades devuelven previsión y gasolineras."""
import json, time
from app import config, service

out = []
for slug, (name, code) in config.CCAA.items():
    t = time.time()
    try:
        s = service.stations("g95e5", "ccaa", slug, 14)
        distintos = len({x["pred_change"] for x in s["stations"]})
        out.append({"ccaa": slug, "nombre": name, "ok": True, "n": s["count"],
                    "cambios": distintos, "seg": round(time.time() - t, 1),
                    "media": s["mean"], "cambio": s["change"]})
        print(f"OK   {name:24s} {s['count']:5d} est · {distintos:3d} cambios distintos · "
              f"{time.time()-t:.0f}s", flush=True)
    except Exception as exc:
        out.append({"ccaa": slug, "nombre": name, "ok": False, "error": str(exc)})
        print(f"FALLO {name}: {exc}", flush=True)
json.dump(out, open("data/ccaa_check.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("fallos:", sum(1 for r in out if not r["ok"]))
