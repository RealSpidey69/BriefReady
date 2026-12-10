from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_transcription_requires_consent_and_does_not_create_a_session(
    tmp_path, monkeypatch
):
    received = []

    def transcribe(self, audio, extension):
        received.append((audio, extension))
        return "  Cree un sitio web.  "

    monkeypatch.setattr("app.services.voice.Transcriber.__call__", transcribe)
    settings = Settings(database_path=tmp_path / "voice.db", voice_enabled=True)
    with TestClient(create_app(settings)) as client:
        assert client.get("/health").headers["X-BriefReady-Voice"] == "enabled"
        headers = {"Content-Type": "audio/webm;codecs=opus"}
        url = "/transcribe"
        assert client.post(url, headers=headers, content=b"audio").status_code == 403
        headers["X-BriefReady-Voice-Consent"] = "accepted"
        assert client.post(url, headers=headers).status_code == 422
        assert (
            client.post(
                url, headers={**headers, "Content-Type": "text/html"}, content=b"x"
            ).status_code
            == 415
        )
        monkeypatch.setattr("app.api.voice.MAX_AUDIO_BYTES", 5)
        assert client.post(url, headers=headers, content=b"longer").status_code == 413
        transcription = client.post(url, headers=headers, content=b"audio")
        assert transcription.json() == {"transcript": "  Cree un sitio web.  "}
        assert received == [(b"audio", "webm")]


def test_translation_is_context_and_original_unicode_stays_the_evidence(tmp_path):
    class MultilingualProvider:
        name = "test"

        def complete(self, system, user):
            assert "verified_translation" in user
            assert "original language" in system
            return """{"items": [
                {"type":"deliverable","label":"Website","classification":"Confirmed",
                 "quotation":"sitio web"},
                {"type":"decision","label":"Timing","classification":"Confirmed",
                 "quotation":"tomorrow"}
            ]}"""

    original = "🌍 Cree un sitio web mañana."
    transcript = "🌍 Cree un sitio web manana."
    payload = {
        "original_request": original,
        "translation": {"text": "Build a website tomorrow.", "verified": True},
        "transcript": {"text": transcript, "verified": True},
    }
    with TestClient(
        create_app(
            Settings(database_path=tmp_path / "text.db"),
            provider=MultilingualProvider(),
        )
    ) as client:
        assert "X-BriefReady-Voice" not in client.get("/health").headers
        assert client.post("/transcribe").status_code == 404
        for field in ("translation", "transcript"):
            invalid = {**payload, field: {**payload[field], "verified": False}}
            assert client.post("/sessions", json=invalid).status_code == 422
        session = client.post("/sessions", json=payload).json()
        assert session["session"]["transcript"]["text"] == transcript
        assert (
            session["session"]["translation"]["text"] == payload["translation"]["text"]
        )
        assert session["original_request"]["text"] == original
        url = f"/sessions/{session['session']['id']}"
        exact, translated = client.post(f"{url}/analyse").json()["items"]
        assert original[exact["start"] : exact["end"]] == "sitio web"
        assert exact["classification"] == "Confirmed"
        assert translated["classification"] == "Unclear"
        assert translated["quotation"] is None
        assert translated["source_document_id"] is None
        assert client.get(url).json() == session
