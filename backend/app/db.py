import sqlite3
from contextlib import closing
from pathlib import Path


def initialize_database(path: Path) -> None:
    """Create a valid SQLite file without introducing product tables."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("PRAGMA user_version = 0")
        connection.commit()


def check_database(path: Path) -> None:
    # Read-only mode avoids silently recreating a deleted database during health checks.
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as connection:
        connection.execute("SELECT 1").fetchone()
