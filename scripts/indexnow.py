"""Avisa a IndexNow (Bing, Yandex, Naver, Seznam...) de que la web está publicada.

Uso: python scripts/indexnow.py
Es gratis y no necesita cuenta: solo que exista el fichero de clave publicado
en https://octania-app.github.io/octania/<clave>.txt (lo genera build_static).
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

ENDPOINT = "https://api.indexnow.org/indexnow"
HOST = "octania-app.github.io"
SITE = "https://octania-app.github.io/octania/"
KEY = "octania-indexnow-8f3c2a7b5d8e4f10a6b2c9d7"
KEY_LOCATION = SITE + KEY + ".txt"
URLS = [
    SITE,
    SITE + "static/aviso-legal.html",
    SITE + "static/privacidad.html",
    SITE + "static/cookies.html",
    SITE + "static/contacto.html",
]


def main() -> int:
    # Comprueba que el fichero de clave ya está publicado.
    try:
        with urllib.request.urlopen(KEY_LOCATION, timeout=30) as r:
            body = r.read().decode("utf-8").strip()
        if body != KEY:
            print("La clave publicada no coincide:", repr(body[:80]))
            return 1
    except Exception as exc:  # noqa: BLE001
        print("No se pudo leer el fichero de clave:", exc)
        return 1

    payload = json.dumps({
        "host": HOST, "key": KEY, "keyLocation": KEY_LOCATION, "urlList": URLS,
    }).encode("utf-8")
    req = urllib.request.Request(
        ENDPOINT, data=payload, method="POST",
        headers={"Content-Type": "application/json; charset=utf-8"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print("IndexNow:", r.status, r.reason)
            return 0 if r.status in (200, 202) else 1
    except urllib.error.HTTPError as exc:
        print("IndexNow HTTP", exc.code, exc.reason)
        return 1
    except Exception as exc:  # noqa: BLE001
        print("IndexNow error:", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
