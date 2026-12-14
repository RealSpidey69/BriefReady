from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Currency = Literal["₹", "$", "€", "£"]


class EstimateStep(BaseModel):
    # The step's linked requirement, so an estimate survives a rebuilt plan.
    step_id: str
    number: int
    title: str
    owner: Literal["team", "client"]
    days: float | None = None
    price: float | None = None


class EstimateView(BaseModel):
    """The freelancer's own estimate. BriefReady never fills in numbers."""

    included: bool = True
    currency: Currency = "₹"
    day_rate: float | None = None
    steps: list[EstimateStep] = Field(default_factory=list)
    estimated: int = 0
    priceable: int = 0
    total_days: float = 0
    total_price: float | None = None
    weeks: str | None = None
    # The client's budget, read from the confirmed Budget requirement.
    budget: float | None = None
    budget_text: str | None = None
    fits: bool | None = None
    over_by: float | None = None
    guide_available: bool = False


def _quarter(value: float | None) -> float | None:
    if value is not None and (value * 4) % 1:
        raise ValueError("Use steps of a quarter day (0.25)")
    return value


class EstimateUpdate(BaseModel):
    """The whole estimate as the freelancer last left it."""

    model_config = ConfigDict(extra="forbid")
    included: bool = True
    currency: Currency = "₹"
    day_rate: float | None = Field(default=None, ge=0, le=10_000_000)
    days: dict[str, float | None] = Field(default_factory=dict, max_length=100)

    @field_validator("days")
    @classmethod
    def check_days(cls, days: dict[str, float | None]) -> dict[str, float | None]:
        for value in days.values():
            if value is not None and not 0 < value <= 365:
                raise ValueError("Days must be more than 0 and at most 365")
            _quarter(value)
        return days


class GuideStep(BaseModel):
    step_id: str
    low: float
    high: float
    note: str = ""


class GuideResult(BaseModel):
    """A rough AI guide to typical effort. Advice only; never saved."""

    available: bool
    steps: list[GuideStep] = Field(default_factory=list)
