"""Scan commun à tous les utilisateurs, lancé hors du serveur web.

    cd backend && .venv/bin/python -m app.daily_scan                 # scan immédiat
    cd backend && .venv/bin/python -m app.daily_scan --si-necessaire  # au plus un par jour de bourse

Avec --si-necessaire (appelé régulièrement par une tâche planifiée), le scan ne part qu'un jour
de bourse, après l'ouverture d'Euronext Paris, et seulement si aucun scan n'a encore réussi ce
jour-là ; un scan en échec est retenté au passage suivant.

Code de sortie 1 en cas d'échec, et l'administrateur est prévenu par e-mail.
"""

import argparse
import logging
import sys
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.config import get_settings
from app.db import SessionLocal, backup_database, init_db
from app.models import Scan
from app.services.alerts import try_send

log = logging.getLogger(__name__)
PARIS = ZoneInfo("Europe/Paris")
MARKET_OPEN = time(9, 0)  # Euronext Paris, heure de Paris
RUNNING_MAX = timedelta(hours=2)  # au-delà, un scan « en cours » est un processus mort


def _easter(year: int) -> date:
    """Dimanche de Pâques (algorithme de Meeus, calendrier grégorien)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month, day = divmod(h + m - 7 * n + 114, 31)
    return date(year, month, day + 1)


def is_trading_day(day: date) -> bool:
    """Jours de fermeture d'Euronext Paris : week-ends, 1er janvier, Vendredi saint,
    lundi de Pâques, 1er mai, 25 et 26 décembre."""
    if day.weekday() >= 5:
        return False
    easter = _easter(day.year)
    closed = {date(day.year, 1, 1), easter - timedelta(days=2), easter + timedelta(days=1),
              date(day.year, 5, 1), date(day.year, 12, 25), date(day.year, 12, 26)}
    return day not in closed


def _utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)  # SQLite rend des dates sans fuseau


def scan_due(now: datetime | None = None) -> bool:
    """Vrai si un scan doit partir maintenant : jour de bourse, marché ouvert depuis le matin,
    aucun scan réussi depuis l'ouverture et aucun scan en cours."""
    now = (now or datetime.now(UTC)).astimezone(PARIS)
    if not is_trading_day(now.date()) or now.time() < MARKET_OPEN:
        return False
    opening = datetime.combine(now.date(), MARKET_OPEN, PARIS).astimezone(UTC)
    with SessionLocal() as db:
        for scan in db.scalars(select(Scan).where(Scan.status.in_(("done", "pending", "running")))
                               .where(Scan.started_at >= opening - RUNNING_MAX)):
            started = _utc(scan.started_at)
            if scan.status == "done" and started >= opening:
                return False  # déjà fait aujourd'hui
            if scan.status != "done" and now.astimezone(UTC) - started < RUNNING_MAX:
                return False  # un scan tourne encore
    return True


def daily_scan() -> Scan:
    from app.services.scanner import run_scan  # pandas n'est chargé que si un scan part

    try:  # une sauvegarde ratée ne doit pas empêcher le scan
        if (saved := backup_database()) is not None:
            log.info("Base sauvegardée dans %s", saved)
    except OSError:
        log.exception("Sauvegarde de la base impossible")

    with SessionLocal() as db:
        for stale in db.scalars(select(Scan).where(Scan.status.in_(("pending", "running")))):
            stale.status, stale.error = "failed", "Scan interrompu"  # processus précédent tué
        scan = Scan(trigger="scheduled")
        db.add(scan)
        db.commit()
    run_scan(scan.id)
    with SessionLocal() as db:
        return db.get(Scan, scan.id)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--si-necessaire", action="store_true",
                        help="ne scanner qu'une fois par jour de bourse, après l'ouverture")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    init_db()
    if args.si_necessaire and not scan_due():
        log.info("Pas de scan à lancer (déjà fait aujourd'hui, en cours, ou marché fermé)")
        return 0
    scan = daily_scan()
    if scan.status == "done":
        return 0
    admin = get_settings().admin_email
    if admin:
        try_send(admin, "PEA Radar : le scan quotidien a échoué", scan.error or "Erreur inconnue")
    return 1


if __name__ == "__main__":
    sys.exit(main())
