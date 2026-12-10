import re
from sqlite3 import Connection

from app.schemas.domain import (
    AcceptanceCriterion,
    ApprovalStatus,
    Brief,
    BriefField,
    Item,
    Milestone,
    Session,
    now,
)
from app.schemas.plan import PlanDecision, PlanView
from app.services.storage import NotFoundError, Storage

DONE_LABELS = {"definition of done", "acceptance criteria", "success criteria"}
DEADLINE_LABELS = {"deadline", "delivery date", "launch date"}

# Phases in delivery order. Every title below is a fixed template around the
# item's own label; dates, amounts and scope come only from the client's quote.
PHASES = ["Client inputs", "Design", "Build"]
CLIENT_SPEAKER = re.compile(r"\b(?:I|we|I'll|we'll|my|our)\b", re.I)


def _kind(label: str, item_type: str) -> str:
    """Name what kind of plan entry a confirmed brief field becomes."""
    text = f"{label} {item_type}".casefold()
    if label in DEADLINE_LABELS or re.search(r"deadline|launch|timeline", text):
        return "deadline"
    if label in DONE_LABELS or re.search(r"acceptance|success criteria", text):
        return "done"
    if re.search(r"budget|cost|price", text):
        return "budget"
    if re.search(r"deliverable|scope", text) or label in {"website", "project scope"}:
        return "deliverable"
    if re.search(r"content|owner|asset|photo|image|copy", text) and not re.search(
        r"management|cms", text
    ):
        return "inputs"
    if re.search(r"style|design|look", text):
        return "design"
    if re.search(r"pages?\b|screens?\b", text):
        return "pages"
    return "feature"


def _milestone(kind: str, label: str, quotation: str, wording: str) -> dict:
    """Title, phase and owner for a milestone; review wording is a demo step."""
    review = wording == "review"
    name = label.strip()
    thing = (
        "the agreed scope"
        if name.casefold() == "project scope"
        else (f"the {name[0].lower()}{name[1:]}" if name else "the agreed scope")
    )
    if kind == "inputs":
        # "Content owner" names a decision; the step is about the content.
        what = re.sub(r"\s*owner$", "", name, flags=re.I).casefold() or "inputs"
        client = bool(CLIENT_SPEAKER.search(quotation))
        title = (
            f"Confirm the {what} is ready"
            if review
            else f"Receive the {what} from the client"
            if client
            else f"Prepare the {what}"
        )
        return {
            "title": title,
            "phase": "Client inputs",
            "owner": "client" if client else "team",
        }
    if kind == "design":
        title = (
            "Review the visual design with the client"
            if review
            else ("Agree the visual design")
        )
        return {"title": title, "phase": "Design", "owner": "team"}
    if kind == "pages":
        title = "Walk the client through the pages" if review else "Build the pages"
        return {"title": title, "phase": "Build", "owner": "team"}
    if kind == "deliverable":
        title = f"Demonstrate {thing} to the client" if review else f"Create {thing}"
        return {"title": title, "phase": "Build", "owner": "team"}
    title = (
        f"Demonstrate {name.casefold()} to the client"
        if review
        else (f"Add {name.casefold()}")
    )
    return {"title": title, "phase": "Build", "owner": "team"}


def _scope_text(field: BriefField) -> str | None:
    value = (field.value or "").strip()
    # The approved wording can narrow the source quotation. Only the literal
    # overlap is portable into the plan, so edits cannot introduce dates.
    if value and field.quotation and value in field.quotation:
        return value
    return None


class PlanConflict(ValueError):
    pass


class Planner:
    def __init__(self, storage: Storage):
        self.storage = storage

    def _brief(self, connection: Connection, session_id: str) -> Brief:
        self.storage._get(connection, Session, session_id)
        brief = next(
            (
                b
                for b in self.storage._list(connection, Brief, session_id)
                if b.fields is not None
            ),
            None,
        )
        if brief is None or brief.approval_status != ApprovalStatus.APPROVED:
            raise PlanConflict("Approve the project brief before planning.")
        return brief

    def _current(self, connection: Connection, brief: Brief, model):
        return [
            entry
            for entry in self.storage._list(connection, model, brief.session_id)
            if entry.brief_id == brief.id
            and entry.brief_revision == brief.updated_at
            and entry.scope_item_id
        ]

    def view(self, connection: Connection, brief: Brief) -> PlanView:
        milestones = sorted(
            self._current(connection, brief, Milestone),
            key=lambda entry: (
                PHASES.index(entry.phase) if entry.phase in PHASES else len(PHASES),
                entry.position,
            ),
        )
        criteria = self._current(connection, brief, AcceptanceCriterion)
        milestone_status = {entry.id: entry.approval_status for entry in milestones}
        definition = [
            entry
            for entry in criteria
            if entry.approval_status != ApprovalStatus.REJECTED
            and milestone_status.get(entry.milestone_id) != ApprovalStatus.REJECTED
        ]
        return PlanView(
            milestones=milestones,
            criteria=criteria,
            definition_of_done=definition,
            approved_definition_of_done=[
                entry
                for entry in definition
                if entry.approval_status == ApprovalStatus.APPROVED
                and (
                    entry.milestone_id is None
                    or milestone_status.get(entry.milestone_id)
                    == ApprovalStatus.APPROVED
                )
            ],
        )

    def propose(self, session_id: str) -> PlanView:
        with self.storage.transaction() as connection:
            brief = self._brief(connection, session_id)
            plan = self.view(connection, brief)
            if plan.milestones or plan.criteria:
                return plan
            for position, field in enumerate(brief.fields or []):
                quotation = _scope_text(field)
                if quotation is None:
                    continue
                common = {
                    "session_id": session_id,
                    "brief_id": brief.id,
                    "brief_revision": brief.updated_at,
                    "scope_item_id": field.item_id,
                }
                kind = self._field_kind(connection, field)
                milestone = None
                # Deadlines, budgets and the definition of done are checks on
                # the whole project, not work steps.
                if kind not in ("deadline", "done", "budget"):
                    milestone = self.storage._write(
                        connection,
                        Milestone(
                            expected_output=quotation,
                            position=position,
                            **_milestone(kind, field.label, quotation, "default"),
                            **common,
                        ),
                        insert=True,
                    )
                    self.storage._audit(connection, milestone, "proposed", "system")
                criterion = self.storage._write(
                    connection,
                    AcceptanceCriterion(
                        milestone_id=milestone.id if milestone else None,
                        text=self._criterion(kind, quotation, "default"),
                        **common,
                    ),
                    insert=True,
                )
                self.storage._audit(connection, criterion, "proposed", "system")
            return self.view(connection, brief)

    def _field_kind(self, connection: Connection, field: BriefField) -> str:
        try:
            item_type = self.storage._get(connection, Item, field.item_id).type
        except NotFoundError:
            item_type = ""
        return _kind(field.label.strip().casefold(), item_type)

    def _criterion(self, kind: str, quotation: str, wording: str) -> str:
        if kind == "budget":
            verb = (
                "Show the client the final cost against"
                if wording == "review"
                else "Check the final quote against"
            )
        elif kind == "inputs":
            verb = (
                "Record what was received for"
                if wording == "review"
                else "Confirm receipt of"
            )
        elif kind == "deadline":
            verb = (
                "Check the delivery record against"
                if wording == "review"
                else "Verify delivery against"
            )
        elif kind == "done":
            verb = (
                "Record evidence for"
                if wording == "review"
                else "Verify completion against"
            )
        else:
            verb = (
                "Demonstrate that the output meets"
                if wording == "review"
                else "Inspect the output for"
            )
        return f"{verb} the client requirement: {quotation}"

    def decide(
        self, session_id: str, kind: str, entry_id: str, decision: PlanDecision
    ) -> PlanView:
        model = Milestone if kind == "milestones" else AcceptanceCriterion
        with self.storage.transaction() as connection:
            brief = self._brief(connection, session_id)
            entry = self.storage._get(connection, model, entry_id)
            if entry.session_id != session_id or entry.brief_id != brief.id:
                raise NotFoundError("Plan item not found")
            if (
                entry.brief_revision != brief.updated_at
                or entry.updated_at != decision.revision
            ):
                raise PlanConflict(
                    "The plan changed. Refresh the plan before continuing."
                )
            field = next(
                (f for f in brief.fields or [] if f.item_id == entry.scope_item_id),
                None,
            )
            quotation = _scope_text(field) if field else None
            if field is None or quotation is None:
                raise PlanConflict("The linked client requirement is unavailable.")
            status = {
                "approve": ApprovalStatus.APPROVED,
                "reject": ApprovalStatus.REJECTED,
                "edit": ApprovalStatus.PROPOSED,
            }[decision.action]
            wording = decision.wording or entry.wording
            # Rebuild from the quoted source even when approving an existing row.
            kind = self._field_kind(connection, field)
            content = (
                {
                    **_milestone(kind, field.label, quotation, wording),
                    "expected_output": quotation,
                }
                if isinstance(entry, Milestone)
                else {"text": self._criterion(kind, quotation, wording)}
            )
            updated = self.storage._write(
                connection,
                entry.model_copy(
                    update={
                        **content,
                        "wording": wording,
                        "approval_status": status,
                        "updated_at": now(),
                    }
                ),
                insert=False,
            )
            self.storage._audit(
                connection,
                updated,
                "edited" if decision.action == "edit" else status.value,
                "user",
            )
            return self.view(connection, brief)
