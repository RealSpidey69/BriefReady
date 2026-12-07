import sqlite3
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from app.api.sessions import session_router
from app.config import Settings
from app.db import check_database, initialize_database
from app.services.storage import Storage


class HealthResponse(BaseModel):
    status: str
    database: str


def create_app(settings: Settings | None = None) -> FastAPI:
    configuration = settings if settings is not None else Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        initialize_database(configuration.resolved_database_path)
        yield

    application = FastAPI(title=configuration.app_name, lifespan=lifespan)
    application.include_router(
        session_router(Storage(configuration.resolved_database_path))
    )

    @application.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        try:
            check_database(configuration.resolved_database_path)
        except sqlite3.Error as error:
            raise HTTPException(
                status_code=503, detail="Database unavailable"
            ) from error
        return HealthResponse(status="ok", database="ok")

    return application


app = create_app()
