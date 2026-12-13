from datetime import datetime

from pydantic import BaseModel

from app.schemas.analysis import AnalysisResult
from app.schemas.brief import BriefView
from app.schemas.clarification import (
    AnsweredQuestion,
    ClarificationState,
    PendingClientAnswer,
)
from app.schemas.domain import Question, SessionDetail
from app.schemas.plan import PlanView
from app.schemas.research import ResearchResult


class ActivityEntry(BaseModel):
    id: str
    timestamp: datetime
    description: str


class WorkspaceSnapshot(BaseModel):
    capture: SessionDetail
    analysis: AnalysisResult | None
    questions: list[Question] | None = None
    answered: list[AnsweredQuestion] = []
    submissions: list[PendingClientAnswer] = []
    brief: BriefView | None = None
    plan: PlanView | None = None
    research: ResearchResult | None = None


class ReviewResult(AnalysisResult):
    clarification: ClarificationState | None = None
    brief: BriefView | None = None
