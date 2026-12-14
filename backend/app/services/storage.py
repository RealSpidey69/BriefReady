from __future__ import annotations

import hashlib
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import TypeVar

from app.evidence.types import EvidenceSource
from app.models.tables import RELATIONS, TABLES
from app.schemas.analysis import AnalysisResult
from app.schemas.domain import (
    AcceptanceCriterion,
    Answer,
    Approvable,
    ApprovalStatus,
    AuditEvent,
    Brief,
    Classification,
    Item,
    Milestone,
    Record,
    Session,
    SessionCreate,
    SessionDetail,
    SourceDocument,
    SourceType,
    now,
)

R = TypeVar("R", bound=Record)


class NotFoundError(LookupError):
    pass


class Storage:
    def __init__(self, path: Path):
        self.path = path

    def verify_response(self, source_id: str, *, actor: str) -> SourceDocument:
        """Record explicit human verification of a client response."""
        if not actor.strip() or actor == "system":
            raise ValueError("Human actor required")
        with self.transaction() as connection:
            source = self._get(connection, SourceDocument, source_id)
            if source.source_type != SourceType.CLIENT_RESPONSE:
                raise ValueError("Only client responses can be verified")
            self._audit(connection, source, "source_verified", actor)
            self._invalidate_briefs(connection, source.session_id)
            return source

    def evidence_snapshot(self, session_id: str):
        with self.transaction() as connection:
            return self._evidence_snapshot(connection, session_id)

    def _evidence_snapshot(self, connection, session_id: str):
        self._get(connection, Session, session_id)
        records = {}
        digest = hashlib.sha256()
        for model in (Item, SourceDocument, AuditEvent):
            rows = connection.execute(
                f"SELECT data FROM {TABLES[model]} WHERE session_id = ? ORDER BY id",
                (session_id,),
            ).fetchall()
            records[model] = [model.model_validate_json(row[0]) for row in rows]
            for row in rows:
                digest.update(row[0].encode())
        events = records[AuditEvent]
        verified = {
            event.entity_id
            for event in events
            if event.entity_type == "SourceDocument"
            and event.action == "source_verified"
            and event.actor != "system"
        }
        # A corrected answer replaces the earlier one: the earlier message stops
        # counting as evidence unless another item still quotes it.
        quoted = {item.source_document_id for item in records[Item]}
        verified -= {
            event.details.get("previous_source_id")
            for event in events
            if event.action == "answer_corrected"
        } - quoted
        sources = [
            EvidenceSource(
                document=source,
                verified=(
                    source.source_type == SourceType.CLIENT_REQUEST
                    or source.id in verified
                ),
            )
            for source in records[SourceDocument]
        ]
        approvals = {
            item.id
            for item in records[Item]
            if any(
                event.entity_type == "Item"
                and event.entity_id == item.id
                and event.action == "approved"
                and event.actor != "system"
                and event.created_at >= item.updated_at
                for event in events
            )
        }
        return records[Item], sources, approvals, digest.hexdigest()

    @contextmanager
    def transaction(self):
        connection = sqlite3.connect(self.path)
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA secure_delete = ON")
        try:
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except sqlite3.IntegrityError as error:
            connection.rollback()
            raise ValueError("Record conflicts with storage constraints") from error
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _get(self, connection, model: type[R], record_id: str) -> R:
        row = connection.execute(
            f"SELECT data FROM {TABLES[model]} WHERE id = ?", (record_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"{model.__name__} not found")
        return model.model_validate_json(row[0])

    def get(self, model: type[R], record_id: str) -> R:
        with self.transaction() as connection:
            return self._get(connection, model, record_id)

    def list(self, model: type[R], session_id: str) -> list[R]:
        if model is Session:
            raise ValueError("Use get_session for a session")
        with self.transaction() as connection:
            self._get(connection, Session, session_id)
            return self._list(connection, model, session_id)

    def _list(self, connection, model: type[R], session_id: str) -> list[R]:
        rows = connection.execute(
            f"SELECT data FROM {TABLES[model]} WHERE session_id = ? ORDER BY rowid",
            (session_id,),
        ).fetchall()
        return [model.model_validate_json(row[0]) for row in rows]

    def _write(self, connection, record: R, *, insert: bool) -> R:
        # Revalidate even model_copy/model_construct records passed by callers.
        model = type(record)
        record = model.model_validate(record.model_dump())
        values = {"id": record.id, "data": record.model_dump_json()}
        if model is not Session:
            self._get(connection, Session, record.session_id)
            values["session_id"] = record.session_id
        for field, target in RELATIONS.get(model, {}).items():
            reference = getattr(record, field)
            values[field] = reference
            if reference is not None:
                linked = self._get(connection, target, reference)
                if linked.session_id != record.session_id:
                    raise ValueError("Relationships must remain within a session")
        if isinstance(record, Item) and record.source_document_id:
            source = self._get(connection, SourceDocument, record.source_document_id)
            if source.source_type != record.source_type:
                raise ValueError("Item source type must match its source document")
        if isinstance(record, Answer) and record.source_document_id:
            source = self._get(connection, SourceDocument, record.source_document_id)
            if source.source_type != SourceType.CLIENT_RESPONSE:
                raise ValueError("Answer evidence must be a client response")
        if isinstance(record, AcceptanceCriterion) and record.milestone_id:
            milestone = self._get(connection, Milestone, record.milestone_id)
            if milestone.brief_id != record.brief_id:
                raise ValueError(
                    "Criterion and milestone must belong to the same brief"
                )
        if insert:
            columns = ", ".join(values)
            placeholders = ", ".join("?" for _ in values)
            connection.execute(
                f"INSERT INTO {TABLES[model]} ({columns}) VALUES ({placeholders})",
                tuple(values.values()),
            )
        else:
            columns = ", ".join(f"{key} = ?" for key in values if key != "id")
            connection.execute(
                f"UPDATE {TABLES[model]} SET {columns} WHERE id = ?",
                (*[value for key, value in values.items() if key != "id"], record.id),
            )
        return record

    def _audit(self, connection, record, action: str, actor: str):
        if isinstance(record, AuditEvent):
            return
        event = AuditEvent(
            session_id=record.id if isinstance(record, Session) else record.session_id,
            entity_type=type(record).__name__,
            entity_id=record.id,
            action=action,
            actor=actor,
        )
        self._write(connection, event, insert=True)

    def _invalidate_briefs(self, connection, session_id: str):
        rows = connection.execute(
            "SELECT data FROM briefs WHERE session_id = ?", (session_id,)
        ).fetchall()
        for row in rows:
            brief = Brief.model_validate_json(row[0])
            if brief.approval_status == ApprovalStatus.APPROVED:
                updated = Brief.model_validate(
                    {
                        **brief.model_dump(),
                        "approval_status": ApprovalStatus.PROPOSED,
                        "updated_at": now(),
                    }
                )
                self._write(connection, updated, insert=False)
                self._audit(connection, updated, "approval_invalidated", "system")

    def create_session(self, request: SessionCreate) -> SessionDetail:
        request = SessionCreate.model_validate(request.model_dump())
        with self.transaction() as connection:
            session = self._write(
                connection,
                Session(
                    title=request.title,
                    transcript=request.transcript,
                    translation=request.translation,
                ),
                insert=True,
            )
            source = self._write(
                connection,
                SourceDocument(
                    session_id=session.id,
                    source_type=SourceType.CLIENT_REQUEST,
                    text=request.original_request,
                ),
                insert=True,
            )
            self._audit(connection, session, "created", "user")
            return SessionDetail(session=session, original_request=source)

    def get_session(self, session_id: str) -> SessionDetail:
        with self.transaction() as connection:
            return self._session_detail(connection, session_id)

    def _session_detail(self, connection, session_id: str) -> SessionDetail:
        session = self._get(connection, Session, session_id)
        row = connection.execute(
            "SELECT data FROM source_documents WHERE session_id = ? "
            "AND json_extract(data, '$.source_type') = 'client_request'",
            (session_id,),
        ).fetchone()
        return SessionDetail(
            session=session,
            original_request=SourceDocument.model_validate_json(row[0]),
        )

    def create(self, record: R) -> R:
        if isinstance(record, Session) or (
            isinstance(record, SourceDocument)
            and record.source_type == SourceType.CLIENT_REQUEST
        ):
            raise ValueError(
                "Create original requests and sessions with create_session"
            )
        if (
            isinstance(record, Approvable)
            and record.approval_status != ApprovalStatus.PROPOSED
        ):
            raise ValueError("New records must be proposed; use decide explicitly")
        with self.transaction() as connection:
            result = self._write(connection, record, insert=True)
            if not isinstance(record, AuditEvent):
                self._invalidate_briefs(connection, record.session_id)
            self._audit(connection, result, "created", "user")
            return result

    def update(self, model: type[R], record_id: str, changes: dict) -> R:
        if model in (SourceDocument, AuditEvent):
            raise ValueError(
                "Sources and audit events are immutable; append a new record"
            )
        protected = {
            "id",
            "session_id",
            "created_at",
            "updated_at",
            "approval_status",
            "transcript",
            "translation",
            "brief_id",
            "milestone_id",
            "question_id",
        }
        if protected.intersection(changes):
            raise ValueError(
                "Identity, parent links, timestamps, and approval cannot be edited"
            )
        with self.transaction() as connection:
            original = self._get(connection, model, record_id)
            data = {**original.model_dump(), **changes, "updated_at": now()}
            if model is Item:
                data.update(
                    quote_valid=None,
                    clarification_claim=None,
                    needs_review=True,
                    review_reasons=["item_edited_requires_revalidation"],
                )
            if isinstance(original, Approvable):
                data["approval_status"] = ApprovalStatus.PROPOSED
            if (
                model is Item
                and data["source_type"] in (SourceType.RESEARCH, SourceType.AI_PROPOSAL)
                and data["classification"] == Classification.CONFIRMED
            ):
                data["classification"] = Classification.UNCLEAR
            result = self._write(connection, model.model_validate(data), insert=False)
            session_id = result.id if model is Session else result.session_id
            self._invalidate_briefs(connection, session_id)
            self._audit(connection, result, "edited", "user")
            return result

    def decide(
        self,
        model: type[R],
        record_id: str,
        status: ApprovalStatus,
        *,
        actor: str,
        classification: Classification | None = None,
    ) -> R:
        if not actor.strip():
            raise ValueError("An explicit actor is required")
        status = ApprovalStatus(status)
        if not issubclass(model, Approvable):
            raise ValueError("This record does not support approval")
        if classification is not None and (
            model is not Item or status != ApprovalStatus.APPROVED
        ):
            raise ValueError("Classification can only accompany explicit item approval")
        with self.transaction() as connection:
            original = self._get(connection, model, record_id)
            data = {
                **original.model_dump(),
                "approval_status": status,
                "updated_at": now(),
            }
            if classification is not None:
                data["classification"] = classification
            elif (
                isinstance(original, Item)
                and original.source_type
                in (SourceType.RESEARCH, SourceType.AI_PROPOSAL)
                and status != ApprovalStatus.APPROVED
                and original.classification == Classification.CONFIRMED
            ):
                data["classification"] = Classification.UNCLEAR
            result = self._write(connection, model.model_validate(data), insert=False)
            if model is not Brief:
                self._invalidate_briefs(connection, result.session_id)
            self._audit(connection, result, status.value, actor)
            return result

    def delete(self, model: type[R], record_id: str) -> None:
        with self.transaction() as connection:
            record = self._get(connection, model, record_id)
            if isinstance(record, AuditEvent) or (
                isinstance(record, SourceDocument)
                and record.source_type == SourceType.CLIENT_REQUEST
            ):
                raise ValueError(
                    "Delete the session to remove its original request or audit"
                )
            connection.execute(
                f"DELETE FROM {TABLES[model]} WHERE id = ?", (record_id,)
            )
            if model is not Session:
                self._invalidate_briefs(connection, record.session_id)
                self._audit(connection, record, "deleted", "user")

    def _analysis(self, connection, session_id: str) -> AnalysisResult | None:
        row = connection.execute(
            "SELECT data FROM audit_events WHERE session_id = ? "
            "AND json_extract(data, '$.action') = 'analysis_completed' "
            "ORDER BY rowid LIMIT 1",
            (session_id,),
        ).fetchone()
        if row is None:
            return None
        event = AuditEvent.model_validate_json(row[0])
        return AnalysisResult.model_validate_json(event.details["result"])

    def get_analysis(self, session_id: str) -> AnalysisResult | None:
        with self.transaction() as connection:
            self._get(connection, Session, session_id)
            return self._analysis(connection, session_id)

    def save_analysis(self, result: AnalysisResult) -> AnalysisResult:
        """Persist one initial analysis snapshot atomically; never overwrite edits.

        A second concurrent result uses the first committed snapshot. Failed
        provider/schema attempts are audited but do not prevent a later retry.
        """
        with self.transaction() as connection:
            self._get(connection, Session, result.session_id)
            cached = self._analysis(connection, result.session_id)
            if cached is not None:
                return cached
            for item in result.items:
                if (
                    item.session_id != result.session_id
                    or item.approval_status != ApprovalStatus.PROPOSED
                ):
                    raise ValueError(
                        "Analysis items must be proposed and belong to this session"
                    )
                self._write(connection, item, insert=True)
            if result.items:
                self._invalidate_briefs(connection, result.session_id)
            event = AuditEvent(
                session_id=result.session_id,
                action="analysis_completed" if result.items else "analysis_failed",
                entity_type="Session",
                entity_id=result.session_id,
                actor="system",
                details={"result": result.model_dump_json()},
            )
            self._write(connection, event, insert=True)
            return result
