"""Serveur PEA Radar sans console (lancé par pythonw.exe), journaux dans %LOCALAPPDATA%\\PEA Radar."""

import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
JOURNAUX = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "PEA Radar"


def main() -> None:
    JOURNAUX.mkdir(parents=True, exist_ok=True)
    sys.stdout = sys.stderr = open(JOURNAUX / "serveur.log", "w", encoding="utf-8", buffering=1)  # noqa: SIM115
    os.chdir(BACKEND)  # .env et base SQLite relatifs au dossier backend, comme en développement
    # Appli de bureau : le scan du jour part tout seul tant que l'appli est ouverte.
    os.environ.setdefault("AUTO_SCAN", "true")
    sys.path.insert(0, str(BACKEND))
    import uvicorn

    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    # 127.0.0.1 uniquement : l'appli n'est pas joignable depuis le réseau.
    uvicorn.run("app.main:app", host="127.0.0.1", port=port)


if __name__ == "__main__":
    main()
