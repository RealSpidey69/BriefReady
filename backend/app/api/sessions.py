from fastapi import APIRouter, HTTPException, Response

from app.evidence.types import SessionValidation
from app.schemas.analysis import AnalysisResult
from app.schemas.domain import Session, SessionCreate, SessionDetail
from app.services.analysis import AnalysisInputError, Analyzer
from app.services.storage import NotFoundError, Storage
from app.services.validation import Validator


def session_router(
    storage: Storage, analyzer: Analyzer, validator: Validator
) -> APIRouter:
    router = APIRouter(prefix="/sessions", tags=["sessions"])

    @router.post("/{session_id}/validate", response_model=SessionValidation)
    def validate(session_id: str):
        try:
            return validator.validate_session(session_id)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail="Session not found") from error

    @router.post("", response_model=SessionDetail, status_code=201)
    def create_session(request: SessionCreate):
        if (
            not request.original_request.strip()
            or len(request.original_request) > analyzer.max_chars
        ):
            raise HTTPException(
                status_code=422,
                detail=f"Text required; limit: {analyzer.max_chars} characters",
            )
        return storage.create_session(request)

    @router.post("/{session_id}/analyse", response_model=AnalysisResult)
    def analyse(session_id: str):
        try:
            return analyzer.analyse(session_id)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail="Session not found") from error
        except AnalysisInputError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    @router.get("/{session_id}", response_model=SessionDetail)
    def get_session(session_id: str):
        try:
            return storage.get_session(session_id)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail="Session not found") from error

    @router.delete("/{session_id}", status_code=204)
    def delete_session(session_id: str):
        try:
            storage.delete(Session, session_id)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail="Session not found") from error
        return Response(status_code=204)

    return router
