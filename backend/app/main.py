import sqlite3
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.api.answers import answer_router
from app.api.limits import RequestLimits
from app.api.sessions import session_router
from app.api.voice import MAX_AUDIO_BYTES, voice_router
from app.config import Settings
from app.db import check_database, initialize_database
from app.llm.providers import Provider, select_provider
from app.services.analysis import Analyzer
from app.services.coach import AnswerCoach
from app.services.estimates import Estimates
from app.services.research import Researcher
from app.services.storage import Storage
from app.services.validation import Validator, build_pipeline
from app.services.voice import Transcriber


class HealthResponse(BaseModel):
    status: str
    database: str


def create_app(
    settings: Settings | None = None, provider: Provider | None = None
) -> FastAPI:
    configuration = settings if settings is not None else Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        initialize_database(configuration.resolved_database_path)
        yield

    application = FastAPI(title=configuration.app_name, lifespan=lifespan)
    application.add_middleware(
        RequestLimits,
        per_client=configuration.request_limit_per_minute,
        total=configuration.request_limit_total_per_minute,
        audio_limit=MAX_AUDIO_BYTES,
    )
    if configuration.frontend_origin:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=[configuration.frontend_origin],
            allow_methods=["GET", "POST", "PATCH", "DELETE"],
            allow_headers=["Content-Type", "X-BriefReady-Voice-Consent"],
            expose_headers=[
                "Retry-After",
                "X-BriefReady-Voice",
                "X-BriefReady-Research",
                "X-BriefReady-Analysis-Provider",
                "X-BriefReady-Evidence-Fallback",
            ],
        )

    @application.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, error: RequestValidationError):
        return JSONResponse(
            {
                "detail": [
                    {"type": issue["type"], "msg": issue["msg"]}
                    for issue in error.errors()
                ]
            },
            status_code=422,
        )

    storage = Storage(configuration.resolved_database_path)
    provider = provider if provider is not None else select_provider(configuration)
    analyzer = Analyzer(storage, provider, configuration.analysis_max_chars)
    coach = AnswerCoach(storage, provider)
    application.include_router(
        session_router(
            storage,
            analyzer,
            Validator(storage, build_pipeline(configuration)),
            Researcher(
                storage,
                web_enabled=configuration.research_web_enabled,
                provider=provider,
            )
            if configuration.research_enabled
            else None,
            coach,
            Estimates(storage, provider),
        )
    )

    application.include_router(answer_router(storage, coach))

    if configuration.voice_enabled:
        application.include_router(
            voice_router(
                Transcriber(configuration.voice_model, configuration.analysis_max_chars)
            )
        )

    @application.get("/health", response_model=HealthResponse)
    def health(response: Response) -> HealthResponse:
        try:
            check_database(configuration.resolved_database_path)
        except sqlite3.Error as error:
            raise HTTPException(
                status_code=503, detail="Database unavailable"
            ) from error
        response.headers["X-BriefReady-Analysis-Provider"] = analyzer.provider.name
        response.headers["X-BriefReady-Evidence-Fallback"] = (
            "enabled"
            if configuration.evidence_backend == "hf"
            and configuration.evidence_llm_fallback
            and analyzer.provider.name != "mock"
            else "disabled"
        )
        if configuration.voice_enabled:
            response.headers["X-BriefReady-Voice"] = "enabled"
        # The workspace checks this before analysing, to run research after it.
        if configuration.research_enabled:
            response.headers["X-BriefReady-Research"] = "enabled"
        return HealthResponse(status="ok", database="ok")

    return application


app = create_app()
