import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import ROOT, Settings
from app.main import create_app


def test_health_initializes_sqlite(tmp_path: Path):
    database = tmp_path / "nested" / "test.sqlite3"
    with TestClient(create_app(Settings(database_path=database))) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "database": "ok"}
        with sqlite3.connect(database) as connection:
            assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            assert connection.execute("SELECT name FROM sqlite_master").fetchall() == []


def test_health_reports_missing_database(tmp_path: Path):
    database = tmp_path / "test.sqlite3"
    with TestClient(create_app(Settings(database_path=database))) as client:
        database.unlink()
        assert client.get("/health").status_code == 503
        assert not database.exists()


def test_environment_configuration(monkeypatch):
    monkeypatch.setenv("APP_NAME", "Test foundation")
    monkeypatch.setenv("DATABASE_PATH", "work/test.sqlite3")
    settings = Settings(_env_file=None)
    assert settings.app_name == "Test foundation"
    assert settings.resolved_database_path == ROOT / "work/test.sqlite3"
