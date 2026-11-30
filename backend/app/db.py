from collections.abc import Iterator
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
    """Au démarrage du serveur, aucun backtest ne peut être en cours (ils tournent dans ce
    processus) : ceux restés « en cours » ont été coupés par un arrêt (PC éteint, serveur arrêté).
    Les scans, eux, tournent dans un processus à part (app.daily_scan), qui fait son propre ménage."""
    from sqlalchemy import update

    from app.models import Backtest, utcnow

    with SessionLocal() as db:
        n = db.execute(update(Backtest).where(Backtest.status.in_(("pending", "running"))).values(
            status="failed", error="Interrompu par un arrêt du serveur", finished_at=utcnow())).rowcount
        db.commit()
    return n
