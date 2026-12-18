"""Ejecuta la actualización completa. Pensado para el Programador de tareas.

Además de refrescar precios y noticias, guarda el volcado del día en el archivo
histórico: con esos días el modelo aprende cómo se mueve cada gasolinera.
"""

import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import service, station_model  # noqa: E402


if __name__ == "__main__":
    result = service.refresh(force=True)
    print(result)
    # Un volcado diario más para la serie de cada gasolinera.
    ayer = date.today() - timedelta(days=1)
    guardado = station_model.load_day(ayer)
    print(f"histórico de gasolineras: {ayer} · {len(guardado)} estaciones")
