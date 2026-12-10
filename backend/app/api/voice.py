from collections.abc import Callable

from fastapi import APIRouter, HTTPException, Request
from starlette.concurrency import run_in_threadpool

MAX_AUDIO_BYTES = 8 * 1024 * 1024
FORMATS = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "mp4"}


def voice_router(transcribe: Callable[[bytes, str], str]) -> APIRouter:
    router = APIRouter()

    @router.post("/transcribe")
    async def transcribe_audio(request: Request) -> dict[str, str]:
        if request.headers.get("X-BriefReady-Voice-Consent") != "accepted":
            raise HTTPException(status_code=403, detail="Voice consent is required")
        mime = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        extension = FORMATS.get(mime)
        if not extension:
            raise HTTPException(status_code=415, detail="Unsupported audio format")
        audio = bytearray()
        async for chunk in request.stream():
            if len(audio) + len(chunk) > MAX_AUDIO_BYTES:
                raise HTTPException(status_code=413, detail="Recording is too large")
            audio.extend(chunk)
        if not audio:
            raise HTTPException(status_code=422, detail="The recording is empty")
        try:
            transcript = await run_in_threadpool(transcribe, bytes(audio), extension)
        except Exception as error:
            raise HTTPException(
                status_code=503,
                detail="Transcription is unavailable. Type or paste your request.",
            ) from error
        if not transcript.strip():
            raise HTTPException(status_code=422, detail="No speech was recognized")
        return {"transcript": transcript}

    return router
