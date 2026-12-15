"""The initial-versus-final prompt comparison and the printable proposal.

Everything is assembled from stored records: the client's original request,
the initial analysis snapshot, the brief, open questions and approved plan
steps. The final prompt is a fixed template filled with those values, so it
can only contain wording that already passed the workflow.
"""

from datetime import date

from app.schemas.domain import (
    ApprovalStatus,
    Brief,
    Classification,
    Item,
    Question,
    SourceType,
)
from app.schemas.estimate import EstimateView
from app.schemas.proposal import (
    OpenDecision,
    ProposalCounts,
    ProposalEstimate,
    ProposalPhase,
    ProposalStep,
    ProposalView,
    Requirement,
    VagueSpan,
)
from app.services.changes import ChangeReview
from app.services.estimates import EstimateConflict, Estimates, money
from app.services.plan import DONE_LABELS, Planner, phrase
from app.services.storage import NotFoundError, Storage

DELIVERABLE_TYPES = {"deliverable", "scope"}


class ProposalService:
    def __init__(self, storage: Storage):
        self.storage = storage

    def build(self, session_id: str, *, today: date | None = None) -> ProposalView:
        with self.storage.transaction() as connection:
            detail = self.storage._session_detail(connection, session_id)
            brief = next(
                (
                    b
                    for b in self.storage._list(connection, Brief, session_id)
                    if b.fields is not None
                ),
                None,
            )
            if brief is None:
                raise NotFoundError("Build the brief first")
            items = {
                item.id: item
                for item in self.storage._list(connection, Item, session_id)
            }
            analysis = self.storage._analysis(connection, session_id)
            questions = sorted(
                (
                    q
                    for q in self.storage._list(connection, Question, session_id)
                    if q.status in ("open", "deferred")
                ),
                key=lambda q: (q.status == "deferred", q.priority, q.created_at),
            )
            approved = brief.approval_status == ApprovalStatus.APPROVED
            plan = Planner(self.storage).view(connection, brief) if approved else None
            estimate = None
            if approved:
                try:
                    estimate = Estimates(self.storage).build(connection, session_id)
                except EstimateConflict:
                    estimate = None
            if estimate and not (estimate.included and estimate.estimated):
                estimate = None
            changes = ChangeReview(self.storage)._report(connection, brief).changes

        request = detail.original_request.text
        spans = _vague_spans(request, analysis.items if analysis else [], items)

        requirements = []
        open_decisions = []
        done_when = []
        for field in brief.fields or []:
            item = items.get(field.item_id)
            if field.quotation and field.value:
                source = (
                    "answer"
                    if item and item.source_type == SourceType.CLIENT_RESPONSE
                    else "request"
                )
                requirements.append(
                    Requirement(
                        label=field.label,
                        value=field.value,
                        source=source,
                        client_quote=field.quotation,
                    )
                )
                if field.label.strip().casefold() in DONE_LABELS:
                    done_when.append(field.value)
            else:
                question = next(
                    (q.text for q in questions if q.item_id == field.item_id), None
                )
                open_decisions.append(
                    OpenDecision(label=field.label, question=question)
                )

        steps_by_number = {
            step.number: step for step in (estimate.steps if estimate else [])
        }
        phases: list[ProposalPhase] = []
        if plan is not None:
            number = 0
            for milestone in plan.milestones:
                if milestone.approval_status != ApprovalStatus.APPROVED:
                    continue
                number += 1
                if not phases or phases[-1].name != milestone.phase:
                    phases.append(ProposalPhase(name=milestone.phase, steps=[]))
                phases[-1].steps.append(
                    ProposalStep(
                        number=number,
                        title=milestone.title,
                        owner="client" if milestone.owner == "client" else "team",
                        agreed=milestone.expected_output,
                        client_quote=milestone.client_quote
                        or milestone.expected_output,
                        days=getattr(steps_by_number.get(number), "days", None),
                        price=getattr(steps_by_number.get(number), "price", None),
                    )
                )

        title = _title(brief.fields or [], items)
        status = "APPROVED" if approved else "DRAFT - not approved"
        summary = _estimate(estimate)
        prompt = _final_prompt(
            title, approved, requirements, open_decisions, done_when, phases, summary
        )
        return ProposalView(
            generated_on=today or date.today(),
            status=status,
            title=title,
            original_request=request,
            vague_spans=spans,
            requirements=requirements,
            open_decisions=open_decisions,
            plan=phases,
            done_when=done_when,
            estimate=summary,
            changes=changes,
            counts=ProposalCounts(
                words_before=len(request.split()),
                words_after=len(prompt.split()),
                confirmed=len(requirements),
                decisions=len(brief.fields or []),
                vague_found=len(spans),
                vague_resolved=sum(span.resolved for span in spans),
            ),
            final_prompt=prompt,
        )


def _vague_spans(
    request: str, initial: list[Item], current: dict[str, Item]
) -> list[VagueSpan]:
    """Vague request phrases from the initial analysis, marked when settled."""
    spans: list[VagueSpan] = []
    for item in initial:
        if (
            item.classification != Classification.UNCLEAR
            or item.source_type != SourceType.CLIENT_REQUEST
            or item.start is None
            or item.end is None
            or request[item.start : item.end] != item.quotation
        ):
            continue
        if any(item.start < s.end and s.start < item.end for s in spans):
            continue
        now = current.get(item.id)
        spans.append(
            VagueSpan(
                start=item.start,
                end=item.end,
                text=item.quotation,
                label=item.label,
                resolved=bool(now and now.classification == Classification.CONFIRMED),
            )
        )
    return sorted(spans, key=lambda span: span.start)


def _title(fields, items: dict[str, Item]) -> str:
    for field in fields:
        item = items.get(field.item_id)
        if (
            field.quotation
            and item
            and (item.type in DELIVERABLE_TYPES or item.label.casefold() == "website")
        ):
            label = field.label.strip()
            return f"Project proposal: {phrase(label)}"
    return "Project proposal"


def _estimate(view: EstimateView | None) -> ProposalEstimate | None:
    if view is None:
        return None
    return ProposalEstimate(
        currency=view.currency,
        day_rate=view.day_rate,
        total_days=view.total_days,
        total_price=view.total_price,
        total_price_text=money(view.total_price, view.currency)
        if view.total_price is not None
        else None,
        weeks=view.weeks,
        estimated=view.estimated,
        priceable=view.priceable,
        budget_text=view.budget_text,
        fits=view.fits,
        over_by_text=money(view.over_by, view.currency) if view.over_by else None,
    )


def _final_prompt(
    title: str,
    approved: bool,
    requirements: list[Requirement],
    open_decisions: list[OpenDecision],
    done_when: list[str],
    phases: list[ProposalPhase],
    estimate: ProposalEstimate | None = None,
) -> str:
    """Fill the fixed prompt template with verified values only."""
    subject = title.removeprefix("Project proposal: ").removeprefix("Project proposal")
    lines = [
        f"Build {'the ' + subject if subject else 'this project'} described below.",
        "Use only the agreed requirements below. Ask about anything under "
        "“Still to confirm” before deciding it yourself.",
    ]
    if not approved:
        lines.append("Draft: these requirements are not approved yet.")
    lines += ["", "Agreed requirements:"]
    lines += [f"- {r.label}: {r.value}" for r in requirements] or ["- None yet."]
    if open_decisions:
        lines += ["", "Still to confirm:"]
        lines += [
            f"- {d.label}" + (f" — ask: {d.question}" if d.question else "")
            for d in open_decisions
        ]
    if done_when:
        lines += ["", "Done when:"] + [f"- {value}" for value in done_when]
    if phases:
        lines += ["", "Plan:"]
        for phase in phases:
            for step in phase.steps:
                owner = " (input needed)" if step.owner == "client" else ""
                effort = f" — {step.days:g} days" if step.days else ""
                lines.append(f"{step.number}. {step.title}{owner}{effort}")
    if estimate:
        total = f"{estimate.total_days:g} working days ({estimate.weeks})"
        if estimate.total_price_text:
            total += f", total {estimate.total_price_text}"
        lines += ["", f"Estimated effort: {total} (freelancer's estimate)."]
    return "\n".join(lines)
