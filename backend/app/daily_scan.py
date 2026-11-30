"""Scan quotidien commun à tous les utilisateurs, lancé par une tâche planifiée :

    cd backend && .venv/bin/python -m app.daily_scan

Code de sortie 1 en cas d'échec, et l'administrateur est prévenu par e-mail.
"""

import logging
import sys

from sqlalchemy import select

from app.config import get_settings
from app.db import SessionLocal, init_db
from app.models import Scan
from app.services.alerts import send_email
from app.services.scanner import run_scan


def daily_scan() -> Scan:
    with SessionLocal() as db:
        for stale in db.scalars(select(Scan).where(Scan.status.in_(("pending", "running")))):
            stale.status, stale.error = "failed", "Scan interrompu"  # processus précédent tué
        scan = Scan(trigger="scheduled")
        db.add(scan)
        db.commit()
    run_scan(scan.id)
    with SessionLocal() as db:
        return db.get(Scan, scan.id)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    init_db()
    scan = daily_scan()
    if scan.status == "done":
        return 0
    admin = get_settings().admin_email
    if admin:
        send_email(admin, "PEA Radar : le scan quotidien a échoué", scan.error or "Erreur inconnue")
    return 1


if __name__ == "__main__":
    sys.exit(main())
