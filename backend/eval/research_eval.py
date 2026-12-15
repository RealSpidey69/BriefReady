"""Score research offline: project types and the suggestions offered.

Each request runs through ``Researcher.run`` on a new, unanalysed session, so
the score covers what the Clarify panel would offer (after the cap and the
duplicate check). An analysis can still hide a suggestion it already covers.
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
from app.schemas.domain import SessionCreate
from app.services.research import Researcher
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
        storage = Storage(path)
        researcher = Researcher(storage, web_enabled=False)
        rows = []
        for case in cases:
            session = storage.create_session(
                SessionCreate(original_request=case["request"])
            ).session
            result = researcher.run(session.id)
            found = result.domains
            ids = [topic.id for topic in result.topics]
            rows.append(
                {
                    "id": case["id"],
                    "expected": case["domains"],
                    "found": found,
                    "exact": found == case["domains"],
                    "negative": not case["topics"],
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
        "negative_cases_right": (
            f"{sum(r['exact'] for r in rows if r['negative'])}/"
            f"{sum(r['negative'] for r in rows)}"
        ),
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
