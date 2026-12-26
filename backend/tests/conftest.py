import os
from pathlib import Path

from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parent.parent
TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://frictionlabs:frictionlabs@localhost:5433/frictionlabs_test",
)
# Must happen BEFORE app modules are imported: settings are cached on first use, and tests
# must never touch the development database.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
# The test client calls itself "testserver".
os.environ["ALLOWED_HOSTS"] = '["localhost", "127.0.0.1", "testserver"]'

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.db.session import get_db  # noqa: E402
from app.main import app  # noqa: E402


def _alembic_config() -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "app" / "db" / "migrations"))
    cfg.attributes["skip_logging"] = True
    return cfg


def _ensure_database_exists() -> None:
    url = make_url(TEST_DATABASE_URL)
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": url.database}
        ).scalar()
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()


@pytest.fixture(scope="session")
def alembic_cfg():
    return _alembic_config()


@pytest.fixture(scope="session")
def engine(alembic_cfg):
    _ensure_database_exists()
    # Build the schema by running the real migrations, so every test run also proves the
    # migrations work from an empty database.
    command.upgrade(alembic_cfg, "head")
    eng = create_engine(TEST_DATABASE_URL)
    yield eng
    eng.dispose()
    command.downgrade(alembic_cfg, "base")


@pytest.fixture
def db(engine):
    """A session whose work is rolled back after each test, so tests don't affect each other."""
    conn = engine.connect()
    outer = conn.begin()
    session = Session(bind=conn, join_transaction_mode="create_savepoint")
    yield session
    session.close()
    outer.rollback()
    conn.close()


@pytest.fixture
def client(db):
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app)
    app.dependency_overrides.clear()


# ---------- browser / agent fixtures ----------

import functools  # noqa: E402
import threading  # noqa: E402
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402

from app.agent.browser import BrowserSession  # noqa: E402
from app.core.config import Settings  # noqa: E402

SITES_DIR = BACKEND_DIR.parent / "eval" / "benchmark_sites"


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):  # keep test output clean
        pass


@pytest.fixture(scope="session")
def site_url():
    """The real benchmark sites served from disk, so browser tests don't need Docker."""
    handler = functools.partial(_QuietHandler, directory=str(SITES_DIR))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture
async def page():
    async with BrowserSession() as browser:
        yield browser.page


@pytest.fixture
def agent_settings(tmp_path):
    # No pauses between actions in tests; screenshots go to a temp dir.
    return Settings(
        _env_file=None, action_delay_seconds=0, screenshot_dir=str(tmp_path / "shots"),
        groq_api_key="test",
    )


@pytest.fixture
def serve_dir(tmp_path):
    """Serve ad-hoc HTML written by a test (e.g. a fake login wall) over real HTTP."""
    servers = []

    def _serve(files: dict[str, str]) -> str:
        for name, html in files.items():
            (tmp_path / name).write_text(html, encoding="utf-8")
        handler = functools.partial(_QuietHandler, directory=str(tmp_path))
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}"

    yield _serve
    for s in servers:
        s.shutdown()
