"""Exercise the actual dependency through its request lifecycle with a one-connection pool."""
from contextlib import contextmanager
import importlib.util
from pathlib import Path
import os

import pytest
import sqlmodel
from sqlalchemy import text
from sqlalchemy.pool import QueuePool


@pytest.mark.parametrize("fail", [False, True])
def test_requests_release_connections_and_rollback(tmp_path, monkeypatch, fail):
    engine = sqlmodel.create_engine(
        f"sqlite:///{tmp_path / 'sessions.db'}",
        connect_args={"check_same_thread": False},
        poolclass=QueuePool, pool_size=1, max_overflow=0, pool_timeout=0.05,
    )
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE writes (value INTEGER)"))
    source = Path(os.getenv("CATALOGUE_SOURCE", str(Path(__file__).resolve().parents[1] / "src")))
    monkeypatch.syspath_prepend(str(source))
    # Import the real database dependency, replacing only engine construction:
    # no PostgreSQL driver or running database is needed for this lifecycle test.
    monkeypatch.setattr(sqlmodel, "create_engine", lambda *args, **kwargs: engine)
    spec = importlib.util.spec_from_file_location("catalogue_session_test_db", source / "database.py")
    database = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(database)
    retained_sessions = []  # Prevent garbage collection from hiding the leak.
    request_session = contextmanager(database.get_session)
    try:
        for _ in range(25):
            try:
                with request_session() as session:
                    retained_sessions.append(session)
                    session.execute(text("INSERT INTO writes VALUES (1)"))
                    if fail:
                        raise ValueError("test request failure")
            except ValueError:
                if not fail:
                    raise
            assert engine.pool.checkedout() == 0
        with engine.connect() as connection:
            assert connection.execute(text("SELECT COUNT(*) FROM writes")).scalar_one() == 0
    finally:
        for session in retained_sessions:
            session.close()
        engine.dispose()
