"""Score research retrieval offline: project types and must-have suggestions.

The cases in research.json were written together with the knowledge base, so
this is a regression check, not held-out evidence. It makes no network or AI
calls. Usage: python backend/eval/research_eval.py [--details]
"""

import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from app.db import initialize_database
from app.services.research import MAX_SUGGESTIONS, Researcher
from app.services.storage import Storage

ROOT = Path(__file__).resolve().parent


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--details", action="store_true", help="Print every case")
    args = parser.parse_args(argv)
    cases = json.loads((ROOT / "research.json").read_text(encoding="utf-8"))
    with TemporaryDirectory(prefix="briefready-research-") as directory:
        path = Path(directory) / "eval.sqlite3"
        initialize_database(path)
        researcher = Researcher(Storage(path), web_enabled=False)
        rows = []
        for case in cases:
            matches = researcher._retrieve(case["request"])
            found = [entry.name for entry, _ in matches]
            ids = [t.id for entry, _ in matches for t in entry.topics]
            ids = ids[:MAX_SUGGESTIONS]
            rows.append(
                {
                    "id": case["id"],
                    "expected": case["domains"],
                    "found": found,
                    "exact": found == case["domains"],
                    "types_hit": len(set(found) & set(case["domains"])),
                    "types_extra": len(set(found) - set(case["domains"])),
                    "topics_hit": sum(t in ids for t in case["topics"]),
                    "topics": len(case["topics"]),
                    "missing_topics": [t for t in case["topics"] if t not in ids],
                }
            )
    expected = sum(len(case["domains"]) for case in cases)
    found = sum(len(row["found"]) for row in rows)
    hit = sum(row["types_hit"] for row in rows)
    report = {
        "cases": len(cases),
        "exact_type_match": f"{sum(row['exact'] for row in rows)}/{len(cases)}",
        "type_recall": f"{hit}/{expected}",
        "type_precision": f"{hit}/{found}",
        "must_have_suggestions": (
            f"{sum(r['topics_hit'] for r in rows)}/{sum(r['topics'] for r in rows)}"
        ),
    }
    if args.details:
        report["details"] = rows
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
