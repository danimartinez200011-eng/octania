#!/bin/sh
set -eu

PORT=${PORT:-8077}

echo "octania: arrancando en el puerto ${PORT}"

# Ajuste de red más soportable en algunos entornos free.
export PYTHONUNBUFFERED=1

# Arranca uvicorn en segundo plano, sale al arrancar y sale al terminar.
python -m uvicorn app.server:app --host 0.0.0.0 --port "$PORT" &
UVICORN_PID=$!

# Esperar a que el endpoint de salud responda antes de declarar que está listo.
for i in $(seq 1 60); do
  if python -c "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:${PORT}/api/health', timeout=8); sys.exit(0)" 2>/dev/null; then
    echo "octania: servicio listo"
    break
  fi
  sleep 1
done

# Calentamiento sin bloquear la llegada de peticiones: la primera previsión
# de cada ámbito tarda algo y después queda en caché. Al hacerlo aquí, el
# despertar del servicio free no pone al primer usuario a esperar tanto.
python - "$PORT" <<'PY' || true
import urllib.request
import json
import sys
from urllib.error import URLError

BASE = f"http://127.0.0.1:{sys.argv[1]}"
QS = [
    "/api/scopes",
    "/api/forecast?fuel=g95e5&scope=nacional",
    "/api/forecast?fuel=gasoleo-a&scope=nacional",
    "/api/forecast?fuel=g95e5&scope=ccaa&ccaa=comunidad-de-madrid",
    "/api/stations?fuel=g95e5&scope=ccaa&ccaa=comunidad-de-madrid&horizon=14",
    "/api/regions?fuel=g95e5",
]

for path in QS:
    try:
        with urllib.request.urlopen(f"{BASE}{path}", timeout=120) as r:
            _ = r.read()
        print("octania: calentado", path)
    except Exception as exc:
        print("octania: calentado fallido", path, "-", exc, file=sys.stderr)

PY

# Espera al proceso principal.
wait "$UVICORN_PID"
