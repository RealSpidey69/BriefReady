from fastapi import APIRouter, HTTPException, Response

from app.schemas.domain import Session, SessionCreate, SessionDetail
from app.services.storage import NotFoundError, Storage


def session_router(storage: Storage) -> APIRouter:
    router = APIRouter(prefix="/sessions", tags=["sessions"])

    @router.post("", response_model=SessionDetail, status_code=201)
    def create_session(request: SessionCreate):
        return storage.create_session(request)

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
