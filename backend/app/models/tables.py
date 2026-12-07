from app.schemas.domain import (
    AcceptanceCriterion,
    Answer,
    AuditEvent,
    Brief,
    ChecklistEntry,
    Item,
    Milestone,
    Question,
    Session,
    SourceDocument,
)

# Table names and relationship names are constants, never caller-supplied SQL.
TABLES = {
    Session: "sessions",
    SourceDocument: "source_documents",
    Item: "items",
    Question: "questions",
    Answer: "answers",
    Brief: "briefs",
    ChecklistEntry: "checklist_entries",
    Milestone: "milestones",
    AcceptanceCriterion: "acceptance_criteria",
    AuditEvent: "audit_events",
}
RELATIONS = {
    Item: {"source_document_id": SourceDocument},
    Question: {"item_id": Item},
    Answer: {"question_id": Question, "source_document_id": SourceDocument},
    ChecklistEntry: {"brief_id": Brief, "item_id": Item},
    Milestone: {"brief_id": Brief},
    AcceptanceCriterion: {"brief_id": Brief, "milestone_id": Milestone},
}


def schema_sql() -> str:
    statements = []
    for model, table in TABLES.items():
        columns = [
            "id TEXT PRIMARY KEY",
            "data TEXT NOT NULL CHECK(json_valid(data))",
            "CHECK(json_extract(data, '$.id') = id)",
        ]
        # Table constraints must follow all column definitions.
        constraints = [columns.pop()]
        if model is not Session:
            columns.append(
                "session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE"
            )
            constraints += [
                "UNIQUE(id, session_id)",
                "CHECK(json_extract(data, '$.session_id') = session_id)",
            ]
        for field, target in RELATIONS.get(model, {}).items():
            required = model.model_fields[field].is_required()
            columns.append(f"{field} TEXT {'NOT NULL' if required else ''}")
            constraints += [
                f"FOREIGN KEY ({field}, session_id) REFERENCES "
                f"{TABLES[target]}(id, session_id) DEFERRABLE INITIALLY DEFERRED",
                f"CHECK(json_extract(data, '$.{field}') IS {field})",
            ]
        if model is Item:
            constraints.append(
                "CHECK (json_extract(data, '$.source_type') NOT IN "
                "('research','ai_proposal') OR "
                "json_extract(data, '$.classification') != 'Confirmed' OR "
                "json_extract(data, '$.approval_status') = 'approved')"
            )
        statements.append(f"CREATE TABLE {table} ({', '.join(columns + constraints)});")
        if model is not Session:
            statements.append(f"CREATE INDEX {table}_session ON {table}(session_id);")
    statements += [
        "CREATE UNIQUE INDEX one_original_request ON source_documents(session_id) "
        "WHERE json_extract(data, '$.source_type') = 'client_request';",
        "CREATE TRIGGER immutable_source BEFORE UPDATE ON source_documents "
        "BEGIN SELECT RAISE(ABORT, 'Source documents are immutable'); END;",
        "CREATE TRIGGER preserve_original BEFORE DELETE ON source_documents "
        "WHEN json_extract(OLD.data, '$.source_type') = 'client_request' "
        "AND EXISTS(SELECT 1 FROM sessions WHERE id = OLD.session_id) "
        "BEGIN SELECT RAISE(ABORT, 'Delete the session to remove its request'); END;",
        "CREATE TRIGGER immutable_audit BEFORE UPDATE ON audit_events "
        "BEGIN SELECT RAISE(ABORT, 'Audit events are immutable'); END;",
        "CREATE TRIGGER preserve_audit BEFORE DELETE ON audit_events "
        "WHEN EXISTS(SELECT 1 FROM sessions WHERE id = OLD.session_id) "
        "BEGIN SELECT RAISE(ABORT, 'Delete the session to remove its audit'); END;",
    ]
    return "\n".join(statements)
