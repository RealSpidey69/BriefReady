from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import PlainTextResponse

from app.evidence.types import SessionValidation
from app.schemas.analysis import AnalysisResult
from app.schemas.brief import BriefEdit, BriefRevision, BriefView
from app.schemas.clarification import (
    ClarificationResult,
    ClarificationState,
    DraftPreview,
    QuestionResponse,
)
from app.schemas.domain import Session, SessionCreate, SessionDetail
from app.schemas.plan import PlanDecision, PlanView
from app.schemas.research import ResearchResult
from app.services.analysis import AnalysisInputError, Analyzer
from app.services.brief import BriefConflict, BriefService
from app.services.clarification import ClarificationConflict, Clarifier
from app.services.plan import PlanConflict, Planner
from app.services.research import Researcher
from app.services.storage import NotFoundError, Storage
from app.services.validation import Validator


def session_router(
    storage: Storage,
    analyzer: Analyzer,
    validator: Validator,
    researcher: Researcher | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/sessions", tags=["sessions"])

    clarifier = Clarifier(storage, validator, researcher)

    briefs = BriefService(storage, validator.pipeline)

    planner = Planner(storage)

    if researcher is not None:

        @router.post("/{session_id}/research", response_model=ResearchResult)
        def research(session_id: str):
            try:
                return researcher.run(session_id)
            except NotFoundError as error:
                raise HTTPException(status_code=404, detail=str(error)) from error

    @router.post("/{session_id}/plan/propose", response_model=PlanView)
    def propose_plan(session_id: str):
        try:
            return planner.propose(session_id)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except PlanConflict as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @router.post("/{session_id}/plan/{kind}/{entry_id}", response_model=PlanView)
    def decide_plan(
        session_id: str,
        kind: Literal["milestones", "criteria"],
        entry_id: str,
        decision: PlanDecision,
    ):
        try:
            return planner.decide(session_id, kind, entry_id, decision)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except PlanConflict as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @router.post("/{session_id}/brief/refine", response_model=BriefView)
    def refine_brief(session_id: str):
        try:
            return briefs.refine(session_id)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @router.patch("/{session_id}/brief", response_model=BriefView)
    def edit_brief(session_id: str, edit: BriefEdit):
        try:
            return briefs.edit(session_id, edit)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except BriefConflict as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @router.post("/{session_id}/brief/approve", response_model=BriefView)
    def approve_brief(session_id: str, request: BriefRevision):
        try:
            return briefs.approve(session_id, request.revision)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except BriefConflict as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @router.get("/{session_id}/brief/export", response_class=PlainTextResponse)
    def export_brief(session_id: str, format: Literal["text", "markdown"] = "text"):
        try:
            return briefs.export(session_id, markdown=format == "markdown")
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @router.get("/{session_id}/questions/export", response_class=PlainTextResponse)
    def export_questions(session_id: str, format: Literal["text", "markdown"] = "text"):
        try:
            return clarifier.export(session_id, markdown=format == "markdown")
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @router.post("/{session_id}/questions/generate", response_model=ClarificationState)
    def generate_questions(session_id: str):
        try:
            return clarifier.generate(session_id)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail="Session not found") from error

    @router.post(
        "/{session_id}/questions/{question_id}/respond",
        response_model=ClarificationResult,
    )
    def respond(session_id: str, question_id: str, response: QuestionResponse):
        try:
            return clarifier.respond(session_id, question_id, response)
        except NotFoundError as error:
            raise HTTPException(
                status_code=404, detail="Question or session not found"
            ) from error
        except ClarificationConflict as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @router.get("/{session_id}/brief/draft", response_model=DraftPreview)
    def draft_preview(session_id: str):
        try:
            return clarifier.draft(session_id)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail="Session not found") from error

    @router.post("/{session_id}/validate", response_model=SessionValidation)
    def validate(session_id: str):
        try:
            return validator.validate_session(session_id)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail="Session not found") from error

    @router.post("", response_model=SessionDetail, status_code=201)
    def create_session(request: SessionCreate, response: Response):
        if (
            not request.original_request.strip()
            or len(request.original_request) > analyzer.max_chars
            or any(
                entry and len(entry.text) > analyzer.max_chars
                for entry in (request.transcript, request.translation)
            )
        ):
            raise HTTPException(
                status_code=422,
                detail=f"Text required; limit: {analyzer.max_chars} characters",
            )
        if researcher is not None:
            response.headers["X-BriefReady-Research"] = "enabled"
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
