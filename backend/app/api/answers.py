"""Public client answer page API, reached only through a private link token."""

from fastapi import APIRouter, HTTPException

from app.llm.mock import MockProvider
from app.services.coach import AnswerCheck, AnswerCoach, ClientAnswerText
from app.services.sharing import (
    ClientReceipt,
    ClientSubmission,
    ClientView,
    ShareConflict,
    Sharing,
)
from app.services.storage import NotFoundError, Storage


def answer_router(storage: Storage, coach: AnswerCoach | None = None) -> APIRouter:
    router = APIRouter(prefix="/answer", tags=["client answers"])
    sharing = Sharing(storage)
    coach = coach or AnswerCoach(storage, MockProvider())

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

    @router.post("/{token}/check", response_model=AnswerCheck)
    def check(token: str, answer: ClientAnswerText):
        """Say whether an answer is specific and suggest better wording."""
        try:
            return coach.check_client(token, answer.question_id, answer.text)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    return router
