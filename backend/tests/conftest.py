import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ.update(
    DATABASE_URL=f"sqlite:///{_tmp}/test.db",
    DATA_PROVIDER="synthetic",
    SECRET_KEY="x" * 48,
    OPENROUTER_API_KEY="",
    TRANSLATOR_URL="",  # pas d'appel réseau à MyMemory
    ADMIN_EMAIL="admin@example.com",
    PEA_UNIVERSE_LIMIT="20",  # 20 valeurs hors France : suite rapide
)

from app.config import Settings  # noqa: E402

Settings.model_config["env_file"] = None  # les tests ne lisent jamais le .env du poste (vraie clé IA, SMTP…)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.db import Base, engine, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.market.provider import get_provider  # noqa: E402
from app.security import rate_limiter  # noqa: E402

XHR = {"X-Requested-With": "XMLHttpRequest"}
CREDS = {"email": "bastien@example.com", "password": "un-mot-de-passe-long"}


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    Base.metadata.drop_all(engine)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
    init_db()  # le schéma de test est construit par les migrations, comme en production
    rate_limiter.reset()
    get_provider().clear()
    monkeypatch.setattr("app.services.scanner.fetch_headlines", lambda *a, **k: [])


@pytest.fixture
def client():
    with TestClient(app, headers=XHR) as c:
        yield c


def make_user(client, creds=CREDS, approved=True):
    """Inscription, puis confirmation de l'e-mail et validation faites directement en base."""
    from app.db import SessionLocal
    from app.models import User
    assert client.post("/api/auth/register", json=creds).status_code == 201
    with SessionLocal() as db:
        user = db.query(User).filter_by(email=creds["email"]).one()
        user.email_verified, user.approved = True, approved
        db.commit()


@pytest.fixture
def auth_client(client):
    make_user(client)
    assert client.post("/api/auth/login", json=CREDS).status_code == 200
    return client
