import sqlite3
from contextlib import closing
from pathlib import Path

from app.models.tables import schema_sql


def initialize_database(path: Path) -> None:
    """Migrate the Phase 0 database once, atomically and without losing records."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version > 1:
            raise RuntimeError("Database schema is newer than this application")
        if version == 0:
            try:
                connection.executescript(
                    "BEGIN IMMEDIATE;\n" + schema_sql() + "\nPRAGMA user_version = 1;"
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise


def check_database(path: Path) -> None:
    # Read-only mode avoids silently recreating a deleted database during health checks.
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as connection:
        connection.execute("SELECT 1").fetchone()
