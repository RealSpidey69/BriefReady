from datetime import datetime
from sqlite3 import Connection

from app.evidence.pipeline import EvidencePipeline
from app.schemas.brief import BriefEdit, BriefView
from app.schemas.domain import (
    ApprovalStatus,
    AuditEvent,
    Brief,
    BriefField,
    ChecklistEntry,
    Classification,
    Item,
    Question,
    Session,
    SourceType,
    now,
)
from app.services.changes import ChangeReview
from app.services.export_text import inline_text
from app.services.plan import DEADLINE_LABELS, Planner
from app.services.storage import NotFoundError, Storage

PENDING = "To be confirmed"
WHY = {
    "conflicting_client_evidence": "another client message seems to disagree.",
    "support_not_entailed": "the client's words don't clearly say this.",
    "quotation_not_found": "the quote isn't in the client's words.",
    "source_offsets_mismatch": "the quote no longer matches the source.",
}


def _why(reasons: list[str]) -> str:
    """The first plain-language reason an approval check failed."""
    return next(
        (WHY[reason] for reason in reasons if reason in WHY),
        "the evidence check did not pass.",
    )


class BriefConflict(ValueError):
    pass


class BriefService:
    def __init__(self, storage: Storage, pipeline: EvidencePipeline):
        self.storage = storage
        self.pipeline = pipeline

    def _current(self, connection: Connection, session_id: str) -> Brief | None:
        self.storage._get(connection, Session, session_id)
        return next(
            (
                brief
                for brief in self.storage._list(connection, Brief, session_id)
                if brief.fields is not None
            ),
            None,
        )

    def _require(self, connection: Connection, session_id: str) -> Brief:
        brief = self._current(connection, session_id)
        if brief is None:
            raise NotFoundError("Build a brief first")
        return brief

    def _view(self, connection: Connection, brief: Brief) -> BriefView:
        return BriefView(
            revision=brief.updated_at,
            status="APPROVED"
            if brief.approval_status == ApprovalStatus.APPROVED
            else "DRAFT - not approved",
            fields=[
                field
                if field.value is not None
                else field.model_copy(update={"value": PENDING})
                for field in brief.fields or []
            ],
            checklist=[
                entry
                for entry in self.storage._list(
                    connection, ChecklistEntry, brief.session_id
                )
                if entry.brief_id == brief.id
            ],
        )

    def _save(self, connection: Connection, brief: Brief, action: str, *, insert=False):
        brief = self.storage._write(connection, brief, insert=insert)
        self.storage._audit(connection, brief, action, "user")
        return brief

    def refine(self, session_id: str) -> BriefView:
        with self.storage.transaction() as connection:
            brief = self._current(connection, session_id)
            items, sources, _, _ = self.storage._evidence_snapshot(
                connection, session_id
            )
            eligible = {
                source.document.id: source.document
                for source in sources
                if source.verified
                and source.document.source_type
                in (SourceType.CLIENT_REQUEST, SourceType.CLIENT_RESPONSE)
            }
            previous = (
                {field.item_id: field for field in brief.fields or []} if brief else {}
            )
            fields = []
            for item in items:
                source = eligible.get(item.source_document_id)
                supported = (
                    item.classification == Classification.CONFIRMED
                    and bool(item.quotation)
                    and source is not None
                    and source.source_type == item.source_type
                    and item.start is not None
                    and item.end is not None
                    and source.text[item.start : item.end] == item.quotation
                )
                field = BriefField(
                    item_id=item.id,
                    label=item.label,
                    quotation=item.quotation if supported else None,
                    value=item.quotation if supported else None,
                    source_document_id=item.source_document_id if supported else None,
                )
                prior = previous.get(item.id)
                if prior and prior.model_dump(exclude={"value"}) == field.model_dump(
                    exclude={"value"}
                ):
                    field = prior
                fields.append(field)
            # Snapshot query orders by ID for hashing. Present items in analysis order.
            order = {
                item.id: index
                for index, item in enumerate(
                    self.storage._list(connection, Item, session_id)
                )
            }
            fields.sort(key=lambda field: order[field.item_id])
            if brief and fields == brief.fields:
                return self._view(connection, brief)
            if brief:
                brief = self._save(
                    connection,
                    brief.model_copy(
                        update={
                            "fields": fields,
                            "updated_at": now(),
                            "approval_status": ApprovalStatus.PROPOSED,
                        }
                    ),
                    "refined",
                )
            else:
                brief = self._save(
                    connection,
                    Brief(session_id=session_id, fields=fields),
                    "created",
                    insert=True,
                )
            entries = {
                entry.item_id: entry
                for entry in self.storage._list(connection, ChecklistEntry, session_id)
                if entry.brief_id == brief.id
            }
            names = {"pages": "Page list", "deadline": "Delivery date"}
            for field in fields:
                entry = entries.pop(field.item_id, None)
                data = {
                    "label": names.get(field.label.casefold(), field.label),
                    "checked": field.quotation is not None,
                }
                if entry is None:
                    self.storage._write(
                        connection,
                        ChecklistEntry(
                            session_id=session_id,
                            brief_id=brief.id,
                            item_id=field.item_id,
                            **data,
                        ),
                        insert=True,
                    )
                elif entry.label != data["label"] or entry.checked != data["checked"]:
                    self.storage._write(
                        connection,
                        entry.model_copy(update={**data, "updated_at": now()}),
                        insert=False,
                    )
            for entry in entries.values():
                connection.execute(
                    "DELETE FROM checklist_entries WHERE id = ?", (entry.id,)
                )
            return self._view(connection, brief)

    def _check_revision(self, brief: Brief, revision: datetime):
        if brief.updated_at != revision:
            raise BriefConflict("The brief changed. Refresh it before continuing.")

    def edit(self, session_id: str, edit: BriefEdit) -> BriefView:
        with self.storage.transaction() as connection:
            brief = self._require(connection, session_id)
            self._check_revision(brief, edit.revision)
            fields = brief.fields or []
            supported = {
                field.item_id for field in fields if field.quotation is not None
            }
            if edit.values.keys() - supported or any(
                not value.strip() for value in edit.values.values()
            ):
                raise BriefConflict(
                    "Edit confirmed fields only and use nonblank wording."
                )
            updated = [
                field.model_copy(update={"value": edit.values[field.item_id]})
                if field.item_id in edit.values
                else field
                for field in fields
            ]
            if updated != fields:
                brief = self._save(
                    connection,
                    brief.model_copy(
                        update={
                            "fields": updated,
                            "updated_at": now(),
                            "approval_status": ApprovalStatus.PROPOSED,
                        }
                    ),
                    "edited",
                )
            return self._view(connection, brief)

    def approve(self, session_id: str, revision: datetime) -> BriefView:
        with self.storage.transaction() as connection:
            brief = self._require(connection, session_id)
            self._check_revision(brief, revision)
            if brief.approval_status == ApprovalStatus.APPROVED:
                return self._view(connection, brief)
            items, sources, _, fingerprint = self.storage._evidence_snapshot(
                connection, session_id
            )

        fields = [field for field in brief.fields or [] if field.value is not None]
        if not fields:
            raise BriefConflict(
                "Confirm at least one field before approving the brief."
            )
        by_id = {item.id: item for item in items}
        for field in fields:
            item = by_id.get(field.item_id)
            if item is None or (
                item.label,
                item.quotation,
                item.source_document_id,
            ) != (field.label, field.quotation, field.source_document_id):
                raise BriefConflict("Client evidence changed. Refresh the brief.")
            candidate = item.model_copy(
                update={"approval_status": ApprovalStatus.APPROVED}
            )
            # Validate the underlying item before issuing its approval.
            claims: list[str | None] = [None]
            if field.value != field.quotation:
                claims.append(field.value.strip())
            for claim in claims:
                check = self.pipeline.validate(
                    candidate, sources, human_approved=True, claim=claim
                )
                clash = next(
                    (
                        entry.document
                        for entry in sources
                        if entry.document.id in check.conflicting_source_ids
                        and entry.document.id != item.source_document_id
                    ),
                    None,
                )
                if check.status != "pass" and clash:
                    said = inline_text(clash.text, markdown=False)[:200]
                    other = next(
                        (
                            i.label
                            for i in items
                            if i.source_document_id == clash.id and i.id != item.id
                        ),
                        None,
                    )
                    whose = f"your “{other}” answer" if other else "another answer"
                    raise BriefConflict(
                        f"Can't approve “{field.label}” yet: {whose} says "
                        f"something different: “{said}”. Use “Change answer” "
                        "next to one of them so they agree."
                    )
                if check.status != "pass":
                    raise BriefConflict(
                        f"Can't approve “{field.label}” yet: "
                        f"{_why(check.reasons)} Edit the wording to match what "
                        f"the client said, or ask the client. "
                        f"(Codes: {', '.join(check.reasons)}.)"
                    )

        with self.storage.transaction() as connection:
            brief = self._require(connection, session_id)
            self._check_revision(brief, revision)
            if (
                self.storage._evidence_snapshot(connection, session_id)[3]
                != fingerprint
            ):
                raise BriefConflict("Client evidence changed. Refresh the brief.")
            self.storage._invalidate_briefs(connection, session_id)
            for field in fields:
                approved = self.storage._write(
                    connection,
                    by_id[field.item_id].model_copy(
                        update={
                            "approval_status": ApprovalStatus.APPROVED,
                            "updated_at": now(),
                        }
                    ),
                    insert=False,
                )
                self.storage._audit(connection, approved, "approved", "user")
            brief = self._save(
                connection,
                brief.model_copy(
                    update={
                        "approval_status": ApprovalStatus.APPROVED,
                        "updated_at": now(),
                    }
                ),
                "approved",
            )
            return self._view(connection, brief)

    def export(self, session_id: str, *, markdown: bool) -> str:
        with self.storage.transaction() as connection:
            brief = self._require(connection, session_id)
            view = self._view(connection, brief)
            plan = (
                Planner(self.storage).view(connection, brief)
                if brief.approval_status == ApprovalStatus.APPROVED
                else None
            )
            source = self.storage._session_detail(
                connection, session_id
            ).original_request
            changes = ChangeReview(self.storage)._report(connection, brief).changes
            # Research suggestions the team chose not to ask; the latest
            # choice per suggestion wins.
            choices = {}
            for event in self.storage._list(connection, AuditEvent, session_id):
                if event.entity_type == "ResearchSuggestion":
                    choices[event.entity_id] = event
            not_asked = [
                event
                for event in choices.values()
                if event.action == "research_suggestion_dismissed"
            ]
            items = {
                item.id: item
                for item in self.storage._list(connection, Item, session_id)
            }
            questions = sorted(
                (
                    question
                    for question in self.storage._list(connection, Question, session_id)
                    if question.status in ("open", "deferred")
                    and question.item_id in items
                    and items[question.item_id].classification
                    != Classification.CONFIRMED
                ),
                key=lambda q: (q.status == "deferred", q.priority, q.created_at),
            )

        def literal(text: str) -> str:
            return inline_text(text, markdown=markdown)

        def heading(text: str, level: int = 2) -> str:
            return f"{'#' * level} {text}" if markdown else text

        def bullet(text: str) -> str:
            return f"- {text}" if markdown else text

        def shown(field) -> str:
            # Unedited values are the client's own words, so show them quoted.
            if field.quotation and field.value == field.quotation:
                return f"“{literal(field.value)}”"
            return literal(field.value or PENDING)

        confirmed = [field for field in view.fields if field.quotation]
        pending = [field for field in view.fields if not field.quotation]
        unclear = [
            field
            for field in pending
            if field.item_id in items
            and items[field.item_id].classification == Classification.UNCLEAR
        ]
        unresolved = [field for field in pending if field not in unclear]
        original = (
            [f"> {literal(line)}" for line in source.text.split("\n")]
            if markdown
            else [f"“{source.text}”"]
        )
        lines = [
            heading("Project brief", 1),
            view.status,
            f"{len(confirmed)} of {len(view.fields)} decisions confirmed, "
            f"{len(pending)} still open.",
            "",
            heading("Original request"),
            *original,
            "",
            heading("Confirmed requirements"),
            *(
                [
                    bullet(f"{literal(field.label)}: {shown(field)}")
                    for field in confirmed
                ]
                or ["None yet."]
            ),
            "",
            heading("Unclear wording"),
            *(
                [
                    bullet(
                        f"{literal(field.label)}: {PENDING}"
                        + (
                            f" — “{literal(items[field.item_id].quotation)}”"
                            if items[field.item_id].quotation
                            else ""
                        )
                    )
                    for field in unclear
                ]
                or ["None."]
            ),
            "",
            heading("Missing decisions"),
            *(
                [bullet(f"{literal(field.label)}: {PENDING}") for field in unresolved]
                or ["None."]
            ),
            "",
            heading("Deliverables checklist"),
            *[
                f"{'- ' if markdown else ''}[{'x' if entry.checked else ' '}] "
                f"{literal(entry.label)}{'' if entry.checked else f' — {PENDING}'}"
                for entry in view.checklist
            ],
            "",
            heading("Questions for the client"),
            *(
                [
                    f"{index}. {literal(question.text)}"
                    + (" (deferred)" if question.status == "deferred" else "")
                    for index, question in enumerate(questions, 1)
                ]
                or ["No open or deferred questions."]
            ),
        ]
        milestones = (
            [
                entry
                for entry in plan.milestones
                if entry.approval_status == ApprovalStatus.APPROVED
            ]
            if plan
            else []
        )
        if milestones:
            lines.extend(("", heading("Milestones")))
            target = next(
                (
                    field.quotation
                    for field in confirmed
                    if field.label.strip().casefold() in DEADLINE_LABELS
                ),
                None,
            )
            if target:
                lines.append(f"Target date, in the client's words: “{literal(target)}”")
            step = 0
            for phase in dict.fromkeys(entry.phase for entry in milestones):
                lines.extend(("", heading(phase, 3)))
                for entry in milestones:
                    if entry.phase != phase:
                        continue
                    step += 1
                    owner = " (client)" if entry.owner == "client" else ""
                    quote = entry.client_quote or entry.expected_output
                    agreed = (
                        f"agreed: {literal(entry.expected_output)} "
                        f"(client said: “{literal(quote)}”)"
                        if quote != entry.expected_output
                        else f"client asked for: “{literal(quote)}”"
                    )
                    lines.append(f"{step}. {literal(entry.title)}{owner} — {agreed}")
        done = (
            [f"- {literal(entry.text)}" for entry in plan.approved_definition_of_done]
            if plan
            else []
        )
        lines.extend(
            (
                "",
                heading("Definition of done"),
                *(done or [PENDING]),
            )
        )
        if changes:
            lines.extend(("", heading("Changes since last approval")))
            for change in changes:
                before = (
                    f"“{literal(change.previous)}”" if change.previous else "not stated"
                )
                lines.append(
                    bullet(
                        f"{literal(change.label)}: {before} → "
                        f"“{literal(change.current)}” "
                        f"({change.evidence.lower()}, "
                        f"{change.changed_at:%d %b %Y})"
                    )
                )
                for commitment in change.affected:
                    lines.append(
                        f"{'  - ' if markdown else '  '}Affects {commitment.kind}: "
                        f"{literal(commitment.text)}"
                    )
                if change.new_scope:
                    lines.append(
                        f"{'  - ' if markdown else '  '}Adds new scope to the plan"
                    )
        if not_asked:
            lines.extend(("", heading("Research suggestions not asked")))
            for event in not_asked:
                why = event.details.get("why")
                lines.append(
                    bullet(
                        literal(event.details.get("label", ""))
                        + (f" — {literal(why)}" if why else "")
                    )
                )
        return "\n".join(lines) + "\n"
