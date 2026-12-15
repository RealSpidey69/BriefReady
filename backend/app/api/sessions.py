from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import PlainTextResponse

from app.evidence.types import SessionValidation
from app.llm.mock import MockProvider
from app.schemas.analysis import AnalysisResult
from app.schemas.brief import BriefEdit, BriefRevision, BriefView
from app.schemas.changes import ChangeReport
from app.schemas.clarification import (
    ClarificationResult,
    ClarificationState,
    DraftPreview,
    QuestionEdit,
    QuestionResponse,
)
from app.schemas.domain import (
    ApprovalStatus,
    AuditEvent,
    Question,
    Session,
    SessionCreate,
    SessionDetail,
    SourceDocument,
    SourceType,
)
from app.schemas.estimate import EstimateUpdate, EstimateView, GuideResult
from app.schemas.plan import (
    ApproveAllResult,
    PlanDecision,
    PlanPreviewStep,
    PlanView,
)
from app.schemas.proposal import ProposalView
from app.schemas.research import ResearchResult, SuggestionAction
from app.schemas.workspace import ActivityEntry, ReviewResult, WorkspaceSnapshot
from app.services.analysis import AnalysisInputError, Analyzer
from app.services.brief import BriefConflict, BriefService
from app.services.changes import ChangeReview
from app.services.clarification import ClarificationConflict, Clarifier
from app.services.coach import AnswerCheck, AnswerCoach, AnswerText
from app.services.estimates import EstimateConflict, Estimates
from app.services.plan import PlanConflict, Planner
from app.services.proposal import ProposalService
from app.services.research import Researcher, SuggestionError
from app.services.sharing import ShareLink, Sharing
from app.services.storage import NotFoundError, Storage
from app.services.validation import Validator


def session_router(
    storage: Storage,
    analyzer: Analyzer,
    validator: Validator,
    researcher: Researcher | None = None,
    coach: AnswerCoach | None = None,
    estimates: Estimates | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/sessions", tags=["sessions"])
    coach = coach or AnswerCoach(storage, MockProvider())
    estimates = estimates or Estimates(storage, MockProvider())

    def estimate_errors(action):
        try:
            return action()
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail="Session not found") from error
        except EstimateConflict as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @router.get("/{session_id}/estimates", response_model=EstimateView)
    def get_estimates(session_id: str):
        """The freelancer's own price and timeline for the approved plan."""
        return estimate_errors(lambda: estimates.view(session_id))

    @router.put("/{session_id}/estimates", response_model=EstimateView)
    def put_estimates(session_id: str, update: EstimateUpdate):
        return estimate_errors(lambda: estimates.update(session_id, update))

    @router.post("/{session_id}/estimates/guide", response_model=GuideResult)
    def estimate_guide(session_id: str):
        """Typical day ranges from the AI provider: advice only, never saved."""
        return estimate_errors(lambda: estimates.guide(session_id))

    clarifier = Clarifier(storage, validator, researcher)

    briefs = BriefService(storage, validator.pipeline)

    planner = Planner(storage)

    proposals = ProposalService(storage)

    sharing = Sharing(storage)

    if researcher is not None:

        @router.post("/{session_id}/research", response_model=ResearchResult)
        def research(session_id: str):
            try:
                return researcher.run(session_id)
            except NotFoundError as error:
                raise HTTPException(status_code=404, detail=str(error)) from error

        @router.post(
            "/{session_id}/research/suggestions/{topic_id:path}",
            response_model=ResearchResult,
        )
        def research_suggestion(session_id: str, topic_id: str, body: SuggestionAction):
            """Ask a research suggestion as a question, or set it aside."""
            try:
                result = researcher.respond(session_id, topic_id, body.action)
            except NotFoundError as error:
                raise HTTPException(status_code=404, detail=str(error)) from error
            except SuggestionError as error:
                raise HTTPException(status_code=409, detail=str(error)) from error
            if body.action == "ask":
                # The new decision gets its question straight away.
                clarifier.generate(session_id)
            return result

    @router.get("/{session_id}/workspace", response_model=WorkspaceSnapshot)
    def restore_workspace(session_id: str, response: Response):
        try:
            with storage.transaction() as connection:
                capture = storage._session_detail(connection, session_id)
                analysis = storage._analysis(connection, session_id)
                current = clarifier._state(connection, session_id)
                brief = briefs._current(connection, session_id)
                plan = (
                    planner.view(connection, brief)
                    if brief and brief.approval_status == ApprovalStatus.APPROVED
                    else None
                )
                if researcher is not None:
                    response.headers["X-BriefReady-Research"] = "enabled"
                return WorkspaceSnapshot(
                    capture=capture,
                    analysis=(
                        analysis.model_copy(update={"items": current.items})
                        if analysis
                        else None
                    ),
                    questions=(
                        current.questions
                        if storage._list(connection, Question, session_id)
                        else None
                    ),
                    answered=current.answered,
                    submissions=current.submissions,
                    brief=briefs._view(connection, brief) if brief else None,
                    plan=plan if plan and (plan.milestones or plan.criteria) else None,
                    research=(
                        researcher._view(connection, session_id) if researcher else None
                    ),
                )
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @router.get("/{session_id}/sources/{source_id}", response_model=SourceDocument)
    def view_source(session_id: str, source_id: str):
        try:
            _, sources, _, _ = storage.evidence_snapshot(session_id)
            for source in sources:
                if (
                    source.document.id == source_id
                    and source.verified
                    and source.document.source_type
                    in (SourceType.CLIENT_REQUEST, SourceType.CLIENT_RESPONSE)
                ):
                    return source.document
        except NotFoundError:
            pass
        raise HTTPException(status_code=404, detail="Client evidence source not found")

    @router.get("/{session_id}/activity", response_model=list[ActivityEntry])
    def activity(session_id: str):
        try:
            events = storage.list(AuditEvent, session_id)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        descriptions = {
            ("Session", "created"): "Original request captured",
            ("Session", "analysis_completed"): "Analysis completed",
            ("Question", "question_accept"): "Client answer reviewed",
            ("Question", "question_edit"): "Corrected answer reviewed",
            ("Question", "question_reject"): "Clarification rejected",
            ("Question", "question_defer"): "Clarification deferred",
            ("Question", "question_reworded"): "Client question edited",
            ("Question", "client_answer_submitted"): "Client sent an answer",
            ("Question", "client_answer_dismissed"): "Client answer ignored",
            ("Session", "share_link_created"): "Client answer link created",
            ("Session", "share_link_revoked"): "Client answer link turned off",
            ("Question", "answer_corrected"): "Client answer corrected",
            ("Question", "question_settled_by_other_answer"): (
                "Decision settled by another answer"
            ),
            ("ResearchSuggestion", "research_suggestion_asked"): (
                "Research suggestion asked"
            ),
            ("ResearchSuggestion", "research_suggestion_dismissed"): (
                "Research suggestion marked not needed"
            ),
            ("Session", "estimate_settings_set"): "Price settings updated",
            ("Milestone", "estimate_set"): "Estimate updated",
            ("Brief", "created"): "Draft brief built",
            ("Brief", "refined"): "Brief refreshed",
            ("Brief", "edited"): "Brief wording edited",
            ("Brief", "approved"): "Brief approved",
            ("Brief", "approval_invalidated"): "Scope changed after approval",
            ("Milestone", "approval_carried_over"): "Commitment carried over unchanged",
            ("AcceptanceCriterion", "approval_carried_over"): (
                "Commitment carried over unchanged"
            ),
            ("Milestone", "approved"): "Milestone approved",
            ("Milestone", "edited"): "Milestone revised",
            ("Milestone", "rejected"): "Milestone rejected",
            ("AcceptanceCriterion", "approved"): "Acceptance check approved",
            ("AcceptanceCriterion", "edited"): "Acceptance check revised",
            ("AcceptanceCriterion", "rejected"): "Acceptance check rejected",
        }
        entries = []
        for event in reversed(events):
            description = descriptions.get((event.entity_type, event.action))
            if description and event.details.get("wording") == "suggested":
                description += " (chose a suggested wording)"
            if description and event.entity_type == "ResearchSuggestion":
                description += f": {event.details.get('label', '')}".rstrip(": ")
            if description:
                entries.append(
                    ActivityEntry(
                        id=event.id,
                        timestamp=event.created_at,
                        description=description,
                    )
                )
                if len(entries) == 30:
                    break
        return entries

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

    @router.get("/{session_id}/plan/preview", response_model=list[PlanPreviewStep])
    def preview_plan(session_id: str):
        try:
            return planner.preview(session_id)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @router.post("/{session_id}/approve", response_model=ApproveAllResult)
    def approve_all(session_id: str, request: BriefRevision):
        """Approve the brief and every plan step in one action."""
        try:
            brief = briefs.approve(session_id, request.revision)
            plan = planner.approve_all(session_id)
            return ApproveAllResult(brief=brief, plan=plan)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except (BriefConflict, PlanConflict) as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @router.get("/{session_id}/share", response_model=ShareLink)
    def current_share(session_id: str):
        try:
            return sharing.current(session_id)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @router.post("/{session_id}/share", response_model=ShareLink)
    def create_share(session_id: str):
        try:
            return sharing.create(session_id)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @router.delete("/{session_id}/share", response_model=ShareLink)
    def revoke_share(session_id: str):
        try:
            return sharing.revoke(session_id)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @router.post(
        "/{session_id}/questions/{question_id}/submissions/{source_id}/dismiss",
        response_model=ClarificationState,
    )
    def dismiss_submission(session_id: str, question_id: str, source_id: str):
        try:
            sharing.dismiss(session_id, question_id, source_id)
            return clarifier.state(session_id)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @router.get("/{session_id}/proposal", response_model=ProposalView)
    def proposal(session_id: str):
        try:
            return proposals.build(session_id)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @router.get("/{session_id}/changes", response_model=ChangeReport)
    def changes(session_id: str):
        """What changed in agreed scope since the brief was last approved."""
        try:
            storage.get_session(session_id)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail="Session not found") from error
        return ChangeReview(storage).report(session_id)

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

    @router.get("/{session_id}/questions", response_model=ClarificationState)
    def current_questions(session_id: str):
        try:
            return clarifier.state(session_id)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @router.post("/{session_id}/questions/generate", response_model=ClarificationState)
    def generate_questions(session_id: str):
        try:
            return clarifier.generate(session_id)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail="Session not found") from error

    @router.patch(
        "/{session_id}/questions/{question_id}", response_model=ClarificationState
    )
    def edit_question(session_id: str, question_id: str, edit: QuestionEdit):
        try:
            return clarifier.edit_question(session_id, question_id, edit)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except ClarificationConflict as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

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

    @router.post(
        "/{session_id}/questions/{question_id}/check",
        response_model=AnswerCheck,
    )
    def check_answer(session_id: str, question_id: str, answer: AnswerText):
        """Say whether an answer is specific and suggest better wording.

        Nothing is saved; respond saves the answer the person chooses.
        """
        try:
            return coach.check_question(session_id, question_id, answer.text)
        except NotFoundError as error:
            raise HTTPException(
                status_code=404, detail="Question or session not found"
            ) from error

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
    def analyse(session_id: str, mode: Literal["ai", "quick"] = "ai"):
        try:
            return analyzer.analyse(session_id, quick=mode == "quick")
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail="Session not found") from error
        except AnalysisInputError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    @router.post("/{session_id}/analyse/review", response_model=ReviewResult)
    def analyse_review(session_id: str, mode: Literal["ai", "quick"] = "ai"):
        """Analyse, then build questions and the draft brief.

        mode=quick runs the built-in checks when the AI is busy and the person
        chooses to continue.
        """
        analysis = analyse(session_id, mode)
        if not analysis.items:
            return ReviewResult(**analysis.model_dump())
        try:
            clarification = clarifier.generate(session_id)
            brief = briefs.refine(session_id)
        except NotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        return ReviewResult(
            **analysis.model_dump(exclude={"items"}),
            items=clarification.items,
            clarification=clarification,
            brief=brief,
        )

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
