from sqlite3 import Connection

from app.schemas.domain import (
    AcceptanceCriterion,
    ApprovalStatus,
    Brief,
    BriefField,
    Milestone,
    Session,
    now,
)
from app.schemas.plan import PlanDecision, PlanView
from app.services.storage import NotFoundError, Storage

DONE_LABELS = {"definition of done", "acceptance criteria", "success criteria"}
DEADLINE_LABELS = {"deadline", "delivery date", "launch date"}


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
        milestones = self._current(connection, brief, Milestone)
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
            for field in brief.fields or []:
                quotation = _scope_text(field)
                if quotation is None:
                    continue
                common = {
                    "session_id": session_id,
                    "brief_id": brief.id,
                    "brief_revision": brief.updated_at,
                    "scope_item_id": field.item_id,
                }
                label = field.label.strip().casefold()
                standalone = label in DONE_LABELS or label in DEADLINE_LABELS
                milestone = None
                if not standalone:
                    milestone = self.storage._write(
                        connection,
                        Milestone(
                            title="Deliver confirmed scope",
                            expected_output=quotation,
                            **common,
                        ),
                        insert=True,
                    )
                    self.storage._audit(connection, milestone, "proposed", "system")
                criterion = self.storage._write(
                    connection,
                    AcceptanceCriterion(
                        milestone_id=milestone.id if milestone else None,
                        text=self._criterion(label, quotation, "default"),
                        **common,
                    ),
                    insert=True,
                )
                self.storage._audit(connection, criterion, "proposed", "system")
            return self.view(connection, brief)

    def _criterion(self, label: str, quotation: str, wording: str) -> str:
        if label in DEADLINE_LABELS:
            verb = (
                "Check the delivery record against"
                if wording == "review"
                else "Verify delivery against"
            )
        elif label in DONE_LABELS:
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
            content = (
                {
                    "title": "Review confirmed scope"
                    if wording == "review"
                    else "Deliver confirmed scope",
                    "expected_output": quotation,
                }
                if isinstance(entry, Milestone)
                else {
                    "text": self._criterion(
                        field.label.strip().casefold(), quotation, wording
                    )
                }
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
