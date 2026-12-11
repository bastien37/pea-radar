import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import date
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


_url = get_settings().database_url
_is_sqlite = _url.startswith("sqlite")
engine = create_engine(_url, connect_args={"check_same_thread": False} if _is_sqlite else {})

if _is_sqlite:

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _):  # pragma: no cover
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


BACKUP_KEEP = 7


def backup_database() -> Path | None:
    """Copie datée de la base, en gardant les BACKUP_KEEP plus récentes.

    Rien à faire hors SQLite : un PostgreSQL se sauvegarde avec ses propres outils.
    """
    if not _is_sqlite or not engine.url.database:
        return None
    source = Path(engine.url.database)
    if not source.exists():
        return None
    folder = source.parent / "backups"
    folder.mkdir(exist_ok=True)
    target = folder / f"{source.stem}-{date.today():%Y-%m-%d}.db"
    with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(target)) as copy:
        src.backup(copy)  # cohérent même pendant une écriture, contrairement à une copie de fichier
    for old in sorted(folder.glob(f"{source.stem}-????-??-??.db"))[:-BACKUP_KEEP]:
        old.unlink()
    return target


def init_db() -> None:
    """Amène le schéma à la dernière version via les migrations Alembic."""
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect

    backend = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend / "migrations"))
    cfg.set_main_option("sqlalchemy.url", _url.replace("%", "%%"))
    tables = set(inspect(engine).get_table_names())
    if "users" in tables and "alembic_version" not in tables:
        command.stamp(cfg, "0001")  # base créée avant l'arrivée d'Alembic
    command.upgrade(cfg, "head")


def fail_interrupted_jobs() -> int:
    """Au démarrage du serveur, les backtests restés « en cours » ont été coupés par un arrêt
    (fenêtre fermée, PC éteint). Avec AUTO_SCAN, les scans tournent aussi dans ce processus :
    ceux restés « en cours » sont dans le même cas."""
    from sqlalchemy import update

    from app.config import get_settings
    from app.models import Backtest, Scan, utcnow

    models = (Backtest, Scan) if get_settings().auto_scan else (Backtest,)
    with SessionLocal() as db:
        n = 0
        for model in models:
            n += db.execute(update(model).where(model.status.in_(("pending", "running"))).values(
                status="failed", error="Interrompu par un arrêt du serveur",
                finished_at=utcnow())).rowcount
        db.commit()
    return n
