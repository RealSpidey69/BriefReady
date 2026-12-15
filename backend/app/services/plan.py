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
from app.schemas.plan import PlanDecision, PlanPreviewStep, PlanView
from app.services.changes import ChangeReview, previous_approved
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


def phrase(label: str) -> str:
    """A label as words inside a sentence: lower case, acronyms kept (UPI)."""
    return " ".join(
        word if len(word) > 1 and word.isupper() else word.lower()
        for word in label.split()
    )


def _milestone(kind: str, label: str, quotation: str, wording: str) -> dict:
    """Title, phase and owner for a milestone; review wording is a demo step."""
    review = wording == "review"
    name = label.strip()
    thing = (
        "the agreed scope"
        if name.casefold() == "project scope"
        else (f"the {phrase(name)}" if name else "the agreed scope")
    )
    if kind == "inputs":
        # Labels such as "Content owner" or "Content provision" name a
        # decision about who supplies something; name the step after the
        # thing supplied.
        supplied = re.search(
            r"\b(content|photos?|images?|assets?|copy|logo files?|text)\b",
            name,
            re.I,
        )
        what = supplied[1].casefold() if supplied else "inputs"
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
        f"Demonstrate {phrase(name)} to the client"
        if review
        else (f"Add {phrase(name)}")
    )
    return {"title": title, "phase": "Build", "owner": "team"}


def _scope_text(field: BriefField) -> str | None:
    """The approved wording of an evidence-linked brief field.

    Planning runs only on an approved brief, and approval re-checks edited
    wording against the client's words (it must be supported and may not add
    numbers or dates), so a validated rewording such as "Build a website" for
    the quote "website" can be planned like the quote itself.
    """
    value = (field.value or "").strip()
    if value and field.quotation:
        return value
    return None


NUMBERS = re.compile(r"\d+(?:[.,:/-]\d+)*")
MONTHS = re.compile(
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|june?|july?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow|"
    r"today|tonight|weeks?|months?|days?|years?)",
    re.I,
)


def _invented(custom: str, *sources: str) -> list[str]:
    """Numbers, dates or durations in custom wording that the sources lack."""
    known = " ".join(sources).casefold()
    found = NUMBERS.findall(custom) + MONTHS.findall(custom)
    return [token for token in found if token.casefold() not in known]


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

    def preview(self, session_id: str) -> list[PlanPreviewStep]:
        """The steps the plan will have, before the brief is approved.

        Uses the same rules as propose() but writes nothing, so the approve
        screen can show what one click will create.
        """
        with self.storage.transaction() as connection:
            self.storage._get(connection, Session, session_id)
            brief = next(
                (
                    b
                    for b in self.storage._list(connection, Brief, session_id)
                    if b.fields is not None
                ),
                None,
            )
            if brief is None:
                return []
            steps = []
            for position, field in enumerate(brief.fields or []):
                quotation = _scope_text(field)
                if quotation is None:
                    continue
                kind = self._field_kind(connection, field)
                if kind in ("deadline", "done", "budget"):
                    continue
                step = _milestone(kind, field.label, field.quotation or "", "default")
                steps.append((step, position))
        steps.sort(
            key=lambda pair: (
                PHASES.index(pair[0]["phase"])
                if pair[0]["phase"] in PHASES
                else len(PHASES),
                pair[1],
            )
        )
        return [
            PlanPreviewStep(phase=s["phase"], title=s["title"], owner=s["owner"])
            for s, _ in steps
        ]

    def approve_all(self, session_id: str) -> PlanView:
        """Create the plan if needed and approve every proposed entry."""
        plan = self.propose(session_id)
        for kind, entries in (
            ("milestones", plan.milestones),
            ("criteria", plan.criteria),
        ):
            for entry in entries:
                if entry.approval_status == ApprovalStatus.PROPOSED:
                    plan = self.decide(
                        session_id,
                        kind,
                        entry.id,
                        PlanDecision(action="approve", revision=entry.updated_at),
                    )
        return plan

    def propose(self, session_id: str) -> PlanView:
        with self.storage.transaction() as connection:
            brief = self._brief(connection, session_id)
            plan = self.view(connection, brief)
            if plan.milestones or plan.criteria:
                return plan
            # After a change to an approved brief, commitments whose requirement
            # did not change keep their approval; only the affected ones need it
            # again.
            before = previous_approved(self.storage, connection, brief)
            changed = (
                ChangeReview(self.storage).changed_items(connection, brief)
                if before
                else set()
            )
            for position, field in enumerate(brief.fields or []):
                quotation = _scope_text(field)
                if quotation is None:
                    continue
                earlier = before.get(field.item_id, {})
                keep = field.item_id not in changed and _same_basis(earlier, quotation)
                step_before = earlier.get("step") if keep else None
                check_before = earlier.get("check") if keep else None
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
                    content = _milestone(
                        kind, field.label, field.quotation or "", "default"
                    )
                    if step_before:
                        content.update(
                            title=step_before.title,
                            phase=step_before.phase,
                            owner=step_before.owner,
                            wording=step_before.wording,
                        )
                    milestone = self.storage._write(
                        connection,
                        Milestone(
                            expected_output=quotation,
                            client_quote=field.quotation or quotation,
                            position=position,
                            **content,
                            **common,
                            **_carried(step_before),
                        ),
                        insert=True,
                    )
                    self.storage._audit(
                        connection,
                        milestone,
                        "approval_carried_over" if step_before else "proposed",
                        "system",
                    )
                criterion = self.storage._write(
                    connection,
                    AcceptanceCriterion(
                        milestone_id=milestone.id if milestone else None,
                        text=check_before.text
                        if check_before
                        else self._criterion(kind, quotation, "default"),
                        **({"wording": check_before.wording} if check_before else {}),
                        **common,
                        **_carried(check_before),
                    ),
                    insert=True,
                )
                self.storage._audit(
                    connection,
                    criterion,
                    "approval_carried_over" if check_before else "proposed",
                    "system",
                )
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
            kind = self._field_kind(connection, field)
            client_words = field.quotation or ""
            if decision.custom is not None:
                custom = " ".join(decision.custom.split())
                added = _invented(custom, quotation, client_words)
                if added:
                    raise PlanConflict(
                        "Plan wording can't add dates, numbers or durations the "
                        f"client didn't give: {', '.join(added)}."
                    )
                wording = "custom"
                content = (
                    {"title": custom, "expected_output": quotation}
                    if isinstance(entry, Milestone)
                    else {"text": custom}
                )
            else:
                wording = decision.wording or entry.wording
                if wording == "custom":
                    # Keep the reviewer's wording when approving or rejecting.
                    content = (
                        {"title": entry.title, "expected_output": quotation}
                        if isinstance(entry, Milestone)
                        else {"text": entry.text}
                    )
                else:
                    # Rebuild from the approved wording, even when approving.
                    content = (
                        {
                            **_milestone(kind, field.label, client_words, wording),
                            "expected_output": quotation,
                        }
                        if isinstance(entry, Milestone)
                        else {"text": self._criterion(kind, quotation, wording)}
                    )
            if isinstance(entry, Milestone):
                content["client_quote"] = client_words or quotation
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


def _same_basis(earlier: dict, quotation: str) -> bool:
    """Whether the last approved commitments were built from the same wording."""
    step = earlier.get("step")
    if step is not None:
        return step.expected_output == quotation
    check = earlier.get("check")
    return (
        check is not None
        and check.wording == "default"
        and check.text.endswith(quotation)
    )


def _carried(entry) -> dict:
    """Approval carried over from the same, unchanged commitment."""
    return {"approval_status": ApprovalStatus.APPROVED} if entry is not None else {}
