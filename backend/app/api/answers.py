"""Public client answer page API, reached only through a private link token."""

from fastapi import APIRouter, HTTPException

from app.services.sharing import (
    ClientReceipt,
    ClientSubmission,
    ClientView,
    ShareConflict,
    Sharing,
)
from app.services.storage import NotFoundError, Storage


def answer_router(storage: Storage) -> APIRouter:
    router = APIRouter(prefix="/answer", tags=["client answers"])
    sharing = Sharing(storage)

    @router.get("/{token}", response_model=ClientView)
    def view(token: str):
        try:
            return sharing.client_view(token)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @router.post("/{token}", response_model=ClientReceipt)
    def submit(token: str, submission: ClientSubmission):
        try:
            return sharing.submit(token, submission)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except ShareConflict as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    return router
