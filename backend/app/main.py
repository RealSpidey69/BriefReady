import sqlite3
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel

from app.api.sessions import session_router
from app.api.voice import voice_router
from app.config import Settings
from app.db import check_database, initialize_database
from app.llm.providers import Provider, select_provider
from app.services.analysis import Analyzer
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
    storage = Storage(configuration.resolved_database_path)
    analyzer = Analyzer(
        storage,
        provider if provider is not None else select_provider(configuration),
        configuration.analysis_max_chars,
    )
    application.include_router(
        session_router(
            storage,
            analyzer,
            Validator(storage, build_pipeline(configuration)),
            Researcher(storage, web_enabled=configuration.research_web_enabled)
            if configuration.research_enabled
            else None,
        )
    )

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
        if configuration.voice_enabled:
            response.headers["X-BriefReady-Voice"] = "enabled"
        return HealthResponse(status="ok", database="ok")

    return application


app = create_app()
