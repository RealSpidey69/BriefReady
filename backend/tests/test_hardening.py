import json

from fastapi.testclient import TestClient

from app.api import limits
from app.config import Settings
from app.main import create_app
from app.services.export_text import inline_text
from app.services.storage import Storage


def test_api_rejects_large_declared_and_streamed_bodies(tmp_path, monkeypatch):
    monkeypatch.setattr(limits, "JSON_LIMIT", 30)
    with TestClient(create_app(Settings(database_path=tmp_path / "api.db"))) as client:
        assert client.post("/sessions", content=b"x" * 31).status_code == 413
        chunks = iter([b"x" * 20, b"y" * 20])
        assert client.post("/sessions", content=chunks).status_code == 413
        assert (
            client.post("/sessions", json={"original_request": "ok"}).status_code == 201
        )


def test_rate_limit_and_exact_frontend_origin(tmp_path):
    origin = "https://briefready.example"
    settings = Settings(
        database_path=tmp_path / "api.db",
        frontend_origin=origin,
        request_limit_per_minute=1,
    )
    with TestClient(create_app(settings)) as client:
        preflight = {
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        }
        assert (
            client.options(
                "/sessions", headers={**preflight, "Origin": "https://other.example"}
            ).status_code
            == 400
        )
        assert (
            client.options(
                "/sessions", headers={**preflight, "Origin": origin}
            ).status_code
            == 200
        )
        payload = {"original_request": "website"}
        first = client.post("/sessions", json=payload, headers={"Origin": origin})
        assert first.status_code == 201
        assert first.headers["Cache-Control"] == "no-store"
        assert first.headers["X-Content-Type-Options"] == "nosniff"
        blocked = client.post("/sessions", json=payload, headers={"Origin": origin})
        assert blocked.status_code == 429
        assert blocked.headers["Access-Control-Allow-Origin"] == origin
        assert blocked.headers["Retry-After"] == "60"
        assert client.get("/health").headers["X-BriefReady-Analysis-Provider"] == "mock"


def test_errors_and_delete_limit_retained_data(tmp_path):
    db = tmp_path / "api.db"
    text = "unique-private-marker-for-briefready"
    with TestClient(create_app(Settings(database_path=db))) as client:
        invalid = client.post("/sessions", json={"original_request": {"raw": text}})
        assert invalid.status_code == 422
        assert text not in invalid.text
        created = client.post("/sessions", json={"original_request": text})
        sid = created.json()["session"]["id"]
        assert text in json.dumps(client.get(f"/sessions/{sid}").json())
        assert client.delete(f"/sessions/{sid}").status_code == 204
        assert client.get(f"/sessions/{sid}").status_code == 404
        with Storage(db).transaction() as connection:
            assert connection.execute("PRAGMA secure_delete").fetchone()[0] == 1
            assert connection.execute(
                "SELECT count(*) FROM source_documents"
            ).fetchone() == (0,)
        assert text.encode() not in db.read_bytes()


def test_markdown_renders_literal_untrusted_inline_content():
    text = "<em>Client</em>\n[link](https://example.test) & notes"
    exported = inline_text(text, markdown=True)
    assert r"\<em\>Client\</em\>" in exported
    assert r"\[link\]\(https://example.test\)" in exported
    assert "\n" not in exported
    assert inline_text(text, markdown=False) == text
