"""Scan automatique de l'appli de bureau : vérifié au démarrage puis toutes les 5 minutes,
tant que le serveur tourne. Rien ne tourne quand l'appli est fermée."""

import asyncio
import logging

log = logging.getLogger(__name__)
CHECK_SECONDS = 300


def check_and_scan() -> bool:
    """Lance le scan du jour s'il est dû ; retourne vrai si un scan a été lancé."""
    from app.daily_scan import daily_scan, scan_due

    if not scan_due():
        return False
    log.info("Scan automatique : aucun scan réussi depuis l'ouverture du marché, lancement")
    daily_scan()
    return True


async def auto_scan_loop() -> None:
    while True:
        try:
            await asyncio.to_thread(check_and_scan)
        except Exception:
            log.exception("Scan automatique en échec")
        await asyncio.sleep(CHECK_SECONDS)
