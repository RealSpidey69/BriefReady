"""What changed after a brief was approved, built from stored records.

Changes come from the audit trail (corrected and newly given answers), the
previous wording from the earlier answer or the original analysis, and the
affected commitments from the last approved plan, whose rows are kept when a
new plan version is made. Nothing new is stored.
"""

from sqlite3 import Connection

from app.schemas.changes import ChangeReport, Commitment, ScopeChange
from app.schemas.domain import (
    AcceptanceCriterion,
    ApprovalStatus,
    AuditEvent,
    Brief,
    Item,
    Milestone,
    SourceDocument,
)
from app.services.storage import Storage

ANSWER_EVENTS = {
    "answer_corrected",
    "question_accept",
    "question_edit",
    "question_settled_by_other_answer",
}


def previous_approved(
    storage: Storage, connection: Connection, brief: Brief
) -> dict[str, dict[str, Milestone | AcceptanceCriterion]]:
    """The last approved plan before the brief's current version, by requirement."""
    entries = [
        entry
        for model in (Milestone, AcceptanceCriterion)
        for entry in storage._list(connection, model, brief.session_id)
        if entry.brief_id == brief.id
        and entry.scope_item_id
        and entry.brief_revision is not None
        and entry.brief_revision < brief.updated_at
        and entry.approval_status == ApprovalStatus.APPROVED
    ]
    if not entries:
        return {}
    latest = max(entry.brief_revision for entry in entries)
    plan: dict[str, dict[str, Milestone | AcceptanceCriterion]] = {}
    for entry in entries:
        if entry.brief_revision == latest:
            key = "step" if isinstance(entry, Milestone) else "check"
            plan.setdefault(entry.scope_item_id, {})[key] = entry
    return plan


class ChangeReview:
    def __init__(self, storage: Storage):
        self.storage = storage

    def _window(self, connection: Connection, session_id: str, brief: Brief):
        """The approval to compare against, and the end of the change window."""
        approvals = sorted(
            event.created_at
            for event in self.storage._list(connection, AuditEvent, session_id)
            if event.entity_type == "Brief" and event.action == "approved"
        )
        if brief.approval_status == ApprovalStatus.APPROVED:
            # Approved again: report what changed between the last two approvals.
            return (approvals[-2], approvals[-1]) if len(approvals) > 1 else None
        return (approvals[-1], None) if approvals else None

    def changed_items(self, connection: Connection, brief: Brief) -> set[str]:
        return {change.item_id for change in self._report(connection, brief).changes}

    def report(self, session_id: str) -> ChangeReport:
        with self.storage.transaction() as connection:
            brief = next(
                (
                    b
                    for b in self.storage._list(connection, Brief, session_id)
                    if b.fields is not None
                ),
                None,
            )
            return self._report(connection, brief) if brief else ChangeReport()

    def _report(self, connection: Connection, brief: Brief) -> ChangeReport:
        session_id = brief.session_id
        window = self._window(connection, session_id, brief)
        if window is None:
            return ChangeReport()
        start, end = window
        latest: dict[str, AuditEvent] = {}
        for event in self.storage._list(connection, AuditEvent, session_id):
            if (
                event.entity_type == "Question"
                and event.action in ANSWER_EVENTS
                and event.created_at > start
                and (end is None or event.created_at <= end)
                and event.details.get("item_id")
                and event.details.get("source_id")
                and event.details.get("status", "resolved") == "resolved"
            ):
                latest[event.details["item_id"]] = event
        if not latest:
            return ChangeReport(approved_at=start)
        sources = {
            source.id: source.text
            for source in self.storage._list(connection, SourceDocument, session_id)
        }
        items = {
            item.id: item for item in self.storage._list(connection, Item, session_id)
        }
        analysis = self.storage._analysis(connection, session_id)
        original = {item.id: item for item in (analysis.items if analysis else [])}
        before = previous_approved(self.storage, connection, brief)
        changes = []
        for item_id, event in sorted(
            latest.items(), key=lambda pair: pair[1].created_at
        ):
            item = items.get(item_id)
            if item is None:
                continue
            previous_id = event.details.get("previous_source_id")
            corrected = event.action == "answer_corrected" and previous_id in sources
            if corrected:
                previous = sources[previous_id]
            else:
                start_item = original.get(item_id)
                previous = start_item.quotation if start_item else None
            entries = before.get(item_id, {})
            step = entries.get("step")
            check = entries.get("check")
            changes.append(
                ScopeChange(
                    item_id=item_id,
                    label=item.label,
                    kind="corrected" if corrected else "answered",
                    previous=previous,
                    current=sources.get(event.details["source_id"], ""),
                    changed_at=event.created_at,
                    affected=[
                        *([Commitment(kind="step", text=step.title)] if step else []),
                        *([Commitment(kind="check", text=check.text)] if check else []),
                    ],
                    new_scope=not entries,
                )
            )
        return ChangeReport(approved_at=start, changes=changes)
