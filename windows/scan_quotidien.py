"""Scan quotidien lancé par le Planificateur de tâches Windows (pythonw, sans console).

Journal : %LOCALAPPDATA%\\PEA Radar\\scan.log
"""

import os
import sys
from datetime import datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
JOURNAUX = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "PEA Radar"


def main() -> int:
    JOURNAUX.mkdir(parents=True, exist_ok=True)
    sys.stdout = sys.stderr = open(JOURNAUX / "scan.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115
    print(f"--- Scan du {datetime.now():%d/%m/%Y %H:%M}")
    os.chdir(BACKEND)  # .env et base SQLite relatifs au dossier backend, comme le serveur
    sys.path.insert(0, str(BACKEND))
    from app.daily_scan import main as daily_scan

    return daily_scan()


if __name__ == "__main__":
    sys.exit(main())
