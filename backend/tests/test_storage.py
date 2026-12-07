import sqlite3

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.db import initialize_database
from app.main import create_app
from app.models.tables import TABLES
from app.schemas.domain import (
    AcceptanceCriterion,
    Answer,
    ApprovalStatus,
    AuditEvent,
    Brief,
    ChecklistEntry,
    Classification,
    Item,
    Milestone,
    Question,
    Session,
    SessionCreate,
    SourceDocument,
    SourceType,
)
from app.services.storage import NotFoundError, Storage


@pytest.fixture
def storage(tmp_path):
    path = tmp_path / "storage.sqlite3"
    initialize_database(path)
    return Storage(path)


@pytest.fixture
def session(storage):
    return storage.create_session(
        SessionCreate(original_request="Build a modern website quickly.")
    )


def item_for(session, **changes):
    return Item.model_validate(
        {
            "session_id": session.session.id,
            "type": "deliverable",
            "label": "Website",
            "classification": "Confirmed",
            "source_type": "client_request",
            "source_document_id": session.original_request.id,
            "quotation": "website",
            "start": 15,
            "end": 22,
            **changes,
        }
    )


def test_original_is_verbatim_immutable_and_unique(storage):
    text = "  Build a site.\r\nसाइट 🌐\n"
    detail = storage.create_session(SessionCreate(original_request=text))
    source = detail.original_request
    assert source.text == text
    assert storage.get_session(detail.session.id).original_request.text == text
    with pytest.raises(ValidationError):
        source.text = "changed"
    with pytest.raises(ValueError):
        storage.update(SourceDocument, source.id, {"text": "changed"})
    with pytest.raises(ValueError):
        storage.delete(SourceDocument, source.id)
    with pytest.raises(ValueError):
        storage.create(
            SourceDocument(
                session_id=detail.session.id,
                source_type="client_request",
                text="another",
            )
        )
    with sqlite3.connect(storage.path) as connection:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "UPDATE source_documents SET data = data WHERE id = ?", (source.id,)
            )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "DELETE FROM source_documents WHERE id = ?", (source.id,)
            )


@pytest.mark.parametrize("source_type", [SourceType.RESEARCH, SourceType.AI_PROPOSAL])
def test_nonclient_confirmation_requires_explicit_approval(
    storage, session, source_type
):
    with pytest.raises(ValidationError):
        item_for(session, source_type=source_type)
    item = storage.create(
        item_for(
            session,
            source_type=source_type,
            source_document_id=None,
            quotation=None,
            start=None,
            end=None,
            classification="Unclear",
        )
    )
    forged = item.model_copy(
        update={
            "classification": Classification.CONFIRMED,
            "approval_status": ApprovalStatus.APPROVED,
        }
    )
    with pytest.raises(ValueError):
        storage.create(forged)
    with pytest.raises(ValueError):
        storage.update(Item, item.id, {"approval_status": "approved"})
    with pytest.raises(ValueError):
        storage.decide(Item, item.id, ApprovalStatus.APPROVED, actor=" ")
    approved = storage.decide(
        Item,
        item.id,
        ApprovalStatus.APPROVED,
        actor="reviewer",
        classification=Classification.CONFIRMED,
    )
    assert approved.classification == Classification.CONFIRMED
    assert approved.approval_status == ApprovalStatus.APPROVED
    edited = storage.update(Item, item.id, {"label": "Edited website"})
    assert edited.approval_status == ApprovalStatus.PROPOSED
    assert edited.classification == Classification.UNCLEAR
    approvals = [
        event
        for event in storage.list(AuditEvent, session.session.id)
        if event.action == "approved"
    ]
    assert approvals[0].actor == "reviewer"


def test_every_approvable_edit_invalidates_approval(storage, session):
    sid = session.session.id
    item = storage.create(item_for(session))
    brief = storage.create(Brief(session_id=sid, content="Website"))
    checklist = storage.create(
        ChecklistEntry(
            session_id=sid, brief_id=brief.id, item_id=item.id, label="Website"
        )
    )
    milestone = storage.create(
        Milestone(session_id=sid, brief_id=brief.id, title="Website")
    )
    criterion = storage.create(
        AcceptanceCriterion(
            session_id=sid,
            brief_id=brief.id,
            milestone_id=milestone.id,
            text="Website delivered",
        )
    )
    for record, changes in [
        (item, {"label": "Edited"}),
        (brief, {"content": "Edited"}),
        (checklist, {"checked": True}),
        (milestone, {"title": "Edited"}),
        (criterion, {"text": "Edited"}),
    ]:
        approved = storage.decide(
            type(record), record.id, ApprovalStatus.APPROVED, actor="reviewer"
        )
        edited = storage.update(type(record), record.id, changes)
        assert edited.approval_status == ApprovalStatus.PROPOSED
        assert edited.created_at == approved.created_at
        assert edited.updated_at >= approved.updated_at
        assert storage.get(type(record), record.id) == edited


def test_scope_changes_invalidate_approved_brief(storage, session):
    brief = storage.create(Brief(session_id=session.session.id))
    item = storage.create(item_for(session))
    storage.decide(Brief, brief.id, ApprovalStatus.APPROVED, actor="reviewer")
    storage.update(Item, item.id, {"label": "Edited scope"})
    assert storage.get(Brief, brief.id).approval_status == ApprovalStatus.PROPOSED
    storage.decide(Brief, brief.id, ApprovalStatus.APPROVED, actor="reviewer")
    storage.delete(Item, item.id)
    assert storage.get(Brief, brief.id).approval_status == ApprovalStatus.PROPOSED


@pytest.mark.parametrize(
    "status",
    [ApprovalStatus.REJECTED, ApprovalStatus.DEFERRED, ApprovalStatus.PROPOSED],
)
def test_revoked_research_approval_loses_confirmation(storage, session, status):
    item = storage.create(
        item_for(
            session,
            source_type="research",
            classification="Unclear",
            source_document_id=None,
            quotation=None,
            start=None,
            end=None,
        )
    )
    storage.decide(
        Item,
        item.id,
        ApprovalStatus.APPROVED,
        actor="reviewer",
        classification=Classification.CONFIRMED,
    )
    result = storage.decide(Item, item.id, status, actor="reviewer")
    assert result.classification == Classification.UNCLEAR
    assert result.approval_status == status


def test_relationships_cannot_cross_sessions(storage, session):
    other = storage.create_session(SessionCreate(original_request="Another request"))
    with pytest.raises(ValueError, match="within a session"):
        storage.create(item_for(session, source_document_id=other.original_request.id))
    item = storage.create(item_for(session))
    with pytest.raises(ValueError):
        storage.create(
            Question(session_id=other.session.id, item_id=item.id, text="Pages?")
        )
    with pytest.raises(NotFoundError):
        storage.create(
            Question(session_id=session.session.id, item_id="unknown", text="Pages?")
        )
    assert storage.list(Question, session.session.id) == []


def test_source_type_and_brief_relationships_are_consistent(storage, session):
    sid = session.session.id
    with pytest.raises(ValueError, match="source type"):
        storage.create(item_for(session, source_type="client_response"))
    question = storage.create(Question(session_id=sid, text="Pages?"))
    with pytest.raises(ValueError, match="client response"):
        storage.create(
            Answer(
                session_id=sid,
                question_id=question.id,
                source_document_id=session.original_request.id,
                action="accept",
                text="Home",
            )
        )
    first = storage.create(Brief(session_id=sid))
    second = storage.create(Brief(session_id=sid))
    milestone = storage.create(
        Milestone(session_id=sid, brief_id=first.id, title="One")
    )
    with pytest.raises(ValueError, match="same brief"):
        storage.create(
            AcceptanceCriterion(
                session_id=sid,
                brief_id=second.id,
                milestone_id=milestone.id,
                text="Done",
            )
        )


def test_all_records_persist_and_session_deletion_cascades(storage, session):
    sid = session.session.id
    other = storage.create_session(SessionCreate(original_request="Keep me"))
    item = storage.create(item_for(session))
    question = storage.create(
        Question(session_id=sid, item_id=item.id, text="Which pages?")
    )
    source = storage.create(
        SourceDocument(session_id=sid, source_type="client_response", text="Home page")
    )
    answer = storage.create(
        Answer(
            session_id=sid,
            question_id=question.id,
            source_document_id=source.id,
            text="Home page",
            action="accept",
        )
    )
    brief = storage.create(Brief(session_id=sid, content="Website"))
    checklist = storage.create(
        ChecklistEntry(
            session_id=sid, brief_id=brief.id, item_id=item.id, label="Website"
        )
    )
    milestone = storage.create(
        Milestone(session_id=sid, brief_id=brief.id, title="Delivery")
    )
    criterion = storage.create(
        AcceptanceCriterion(
            session_id=sid, brief_id=brief.id, milestone_id=milestone.id, text="Done"
        )
    )
    reopened = Storage(storage.path)
    initialize_database(storage.path)
    for record in [
        item,
        question,
        source,
        answer,
        brief,
        checklist,
        milestone,
        criterion,
    ]:
        assert reopened.get(type(record), record.id) == record
    assert reopened.list(AuditEvent, sid)
    storage.delete(Session, sid)
    with pytest.raises(NotFoundError):
        reopened.get_session(sid)
    assert reopened.get_session(other.session.id) == other
    with sqlite3.connect(storage.path) as connection:
        for model, table in TABLES.items():
            column = "id" if model is Session else "session_id"
            assert connection.execute(
                f"SELECT count(*) FROM {table} WHERE {column} = ?", (sid,)
            ).fetchone() == (0,)
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


def test_referenced_delete_rolls_back_and_audit_is_append_only(storage, session):
    item = storage.create(item_for(session))
    question = storage.create(
        Question(session_id=session.session.id, item_id=item.id, text="Pages?")
    )
    before = storage.list(AuditEvent, session.session.id)
    with pytest.raises(ValueError):
        storage.delete(Item, item.id)
    assert storage.get(Item, item.id) == item
    assert storage.list(AuditEvent, session.session.id) == before
    with pytest.raises(ValueError):
        storage.update(AuditEvent, before[0].id, {"actor": "someone else"})
    with pytest.raises(ValueError):
        storage.delete(AuditEvent, before[0].id)
    storage.update(Question, question.id, {"text": "Updated question"})
    storage.delete(Question, question.id)
    storage.delete(Item, item.id)
    assert storage.list(Item, session.session.id) == []


def test_parent_links_cannot_move_existing_dependents(storage, session):
    sid = session.session.id
    first = storage.create(Brief(session_id=sid))
    second = storage.create(Brief(session_id=sid))
    milestone = storage.create(
        Milestone(session_id=sid, brief_id=first.id, title="Delivery")
    )
    storage.create(
        AcceptanceCriterion(
            session_id=sid, brief_id=first.id, milestone_id=milestone.id, text="Done"
        )
    )
    with pytest.raises(ValueError, match="parent links"):
        storage.update(Milestone, milestone.id, {"brief_id": second.id})
    assert storage.get(Milestone, milestone.id).brief_id == first.id


@pytest.mark.parametrize(
    "changes",
    [
        {"id": "replacement"},
        {"session_id": "elsewhere"},
        {"created_at": "2020-01-01"},
        {"approval_status": "approved"},
        {"unknown_field": "value"},
    ],
)
def test_update_rejects_protected_or_unknown_fields(storage, session, changes):
    item = storage.create(item_for(session))
    with pytest.raises(ValueError):
        storage.update(Item, item.id, changes)
    assert storage.get(Item, item.id) == item


@pytest.mark.parametrize(
    "changes",
    [
        {"start": -1},
        {"end": None},
        {"end": 15},
        {"quotation": None},
        {"source_document_id": None},
    ],
)
def test_invalid_evidence_shape_is_rejected(session, changes):
    with pytest.raises(ValidationError):
        item_for(session, **changes)


def test_migration_from_phase_zero_and_repeated_startup(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.execute("PRAGMA user_version = 0")
    initialize_database(path)
    storage = Storage(path)
    session = storage.create_session(SessionCreate(original_request="Preserve me"))
    initialize_database(path)
    assert storage.get_session(session.session.id) == session
    with sqlite3.connect(path) as connection:
        connection.execute("PRAGMA user_version = 2")
    with pytest.raises(RuntimeError, match="newer"):
        initialize_database(path)


def test_session_api_lifecycle_and_validation(tmp_path):
    app = create_app(Settings(database_path=tmp_path / "api.sqlite3"))
    with TestClient(app) as client:
        text = " Build a modern website quickly.\r\n"
        response = client.post("/sessions", json={"original_request": text})
        assert response.status_code == 201
        data = response.json()
        sid = data["session"]["id"]
        assert data["original_request"]["text"] == text
        assert client.get(f"/sessions/{sid}").json() == data
        assert client.delete(f"/sessions/{sid}").status_code == 204
        assert client.get(f"/sessions/{sid}").status_code == 404
        assert client.delete(f"/sessions/{sid}").status_code == 404
        for payload in [
            {},
            {"original_request": ""},
            {"original_request": "x" * 100_001},
            {"original_request": "ok", "approved": True},
        ]:
            assert client.post("/sessions", json=payload).status_code == 422
