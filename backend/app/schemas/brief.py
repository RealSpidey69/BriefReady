from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.domain import BriefField, ChecklistEntry


class BriefView(BaseModel):
    revision: datetime
    status: Literal["DRAFT - not approved", "APPROVED"]
    fields: list[BriefField]
    checklist: list[ChecklistEntry]


class BriefRevision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: datetime


class BriefEdit(BriefRevision):
    values: dict[str, Annotated[str, Field(min_length=1, max_length=100_000)]] = Field(
        min_length=1, max_length=100
    )
