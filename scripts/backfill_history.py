"""Descarga los volcados diarios que falten del histórico de estaciones.

Uso: python -m scripts.backfill_history [días]
Guarda solo los campos que usa el modelo, comprimidos, en data/hist/.
"""
from __future__ import annotations

import gzip
import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from pathlib import Path

from app.station_model import HIST_DIR, HIST_URL, UA, _path, _trim

ROOT = Path(__file__).resolve().parent.parent
TMP = ROOT / "data" / "hist_tmp"
TMP.mkdir(parents=True, exist_ok=True)


def fetch(day: date) -> tuple[str, int]:
    path = _path(day)
    if path.exists():
        return day.isoformat(), -1
    url = HIST_URL.format(day.strftime("%d-%m-%Y"))
    for attempt in range(2):
        try:
            raw = urllib.request.urlopen(
                urllib.request.Request(url, headers=UA), timeout=240).read()
            data = _trim(json.loads(raw))
            if data:
                tmp = TMP / f"{day.isoformat()}.json.gz"
                with gzip.open(tmp, "wt", encoding="utf-8") as fh:
                    json.dump(data, fh)
                tmp.replace(path)
                return day.isoformat(), len(data)
        except Exception as exc:
            if attempt == 1:
                return day.isoformat(), f"ERR {exc}"  # type: ignore[return-value]
            time.sleep(1.5)
    return day.isoformat(), 0


def main() -> None:
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 365
    today = date.today()
    wanted = [today - timedelta(days=i) for i in range(1, days + 1)]
    todo = [d for d in wanted if not _path(d).exists()]
    print(f"Faltan {len(todo)} de {days} días", flush=True)
    t0 = time.time()
    done = 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(fetch, d) for d in todo]
        for fut in as_completed(futs):
            iso, n = fut.result()
            done += 1
            if done % 10 == 0 or done == len(todo):
                print(f"{done}/{len(todo)} · último {iso} ({n}) · "
                      f"{time.time()-t0:.0f} s", flush=True)
    print("Listo", flush=True)


if __name__ == "__main__":
    main()
