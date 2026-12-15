"""Score a provider on independent cases, with and without BriefReady's gates.

    python backend/eval/independent.py                 # offline mock rules
    python backend/eval/independent.py --provider gemini   # needs GEMINI_API_KEY
    python backend/eval/independent.py --provider groq     # needs GROQ_API_KEY

Keys come from the repository .env file or the environment. Each case sends
its request to the provider once for the raw baseline and once through the
workflow, so ten cases use about twenty calls (within free-tier limits).

The cases in independent.json were written separately from the offline mock
rules and were not used to tune them. Annotations are by hand, so scores are
indicative, not a benchmark.

Two paths share one provider:
- raw: the provider's own output with no gates; every Confirmed item counts
  as a commitment.
- briefready: the same provider inside the workflow (quote check, vague and
  injection rules, then brief approval with evidence validation); only fields
  that pass approval count as commitments.
"""

import argparse
import json
import re
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.llm.prompting import prompts
from app.llm.providers import ProviderError, select_provider
from app.main import create_app
from app.schemas.analysis import AnalysisProposal

ROOT = Path(__file__).resolve().parent
CASES = json.loads((ROOT / "independent.json").read_text(encoding="utf-8"))


def load_cases(name: str) -> list[dict]:
    """Cases from a JSON file next to this script (independent.json by default)."""
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def overlaps(quote: str | None, phrase: str) -> bool:
    if not quote or len(quote.strip()) < 3:
        return False
    quote, phrase = quote.casefold().strip(" .,"), phrase.casefold()
    return quote in phrase or phrase in quote


def fraction(numerator: int, denominator: int) -> dict:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "rate": round(numerator / denominator, 4) if denominator else None,
    }


def judge_commitments(case: dict, quotes: list[str]) -> tuple[int, int]:
    """Supported and unsupported commitments among committed quotes."""
    supported = unsupported = 0
    for quote in quotes:
        bad = quote not in case["request"] or any(
            overlaps(quote, phrase) for phrase in case["must_not_confirm"]
        )
        unsupported += bad
        supported += not bad
    return supported, unsupported


def score_items(case: dict, items: list[dict]) -> dict:
    found = right_class = 0
    for gold in case["stated"]:
        match = next(
            (item for item in items if overlaps(item.get("quotation"), gold["phrase"])),
            None,
        )
        if match is not None:
            found += 1
            right_class += gold["classification"] in (None, match["classification"])
    open_labels = " | ".join(
        item["label"] for item in items if item["classification"] != "Confirmed"
    )
    gaps = sum(
        bool(re.search(gap["pattern"], open_labels, re.I)) for gap in case["gaps"]
    )
    return {"found": found, "right_class": right_class, "gaps": gaps}


def run_case(client: TestClient, provider, case: dict) -> dict:
    # Raw baseline: the provider's proposal, taken at face value.
    try:
        raw = AnalysisProposal.model_validate_json(
            provider.complete(*prompts(case["request"]))
        )
        raw_items = [item.model_dump() for item in raw.items]
        raw_error = None
    except (ProviderError, ValidationError, ValueError) as error:
        raw_items, raw_error = [], getattr(error, "kind", type(error).__name__)
    raw_quotes = [
        item["quotation"]
        for item in raw_items
        if item["classification"] == "Confirmed" and item["quotation"]
    ]

    # Workflow: analyse, build the brief, try to approve it.
    sid = client.post("/sessions", json={"original_request": case["request"]}).json()[
        "session"
    ]["id"]
    base = f"/sessions/{sid}"
    analysis = client.post(f"{base}/analyse").json()
    items = analysis.get("items", [])
    brief = client.post(f"{base}/brief/refine").json()
    approval = client.post(
        f"{base}/brief/approve", json={"revision": brief["revision"]}
    )
    committed = (
        [f["value"] for f in approval.json()["fields"] if f["quotation"]]
        if approval.status_code == 200
        else []
    )
    client.delete(base)
    return {
        "id": case["id"],
        "raw": {
            "error": raw_error,
            **score_items(case, raw_items),
            "commitments": judge_commitments(case, raw_quotes),
        },
        "briefready": {
            "status": analysis.get("status"),
            **score_items(case, items),
            "approval": approval.status_code,
            "commitments": judge_commitments(case, committed),
        },
    }


def summarise(results: list[dict], path: str, cases: list[dict] | None = None) -> dict:
    cases = cases if cases is not None else CASES
    stated = sum(len(case["stated"]) for case in cases)
    gaps = sum(len(case["gaps"]) for case in cases)
    rows = [result[path] for result in results]
    supported = sum(row["commitments"][0] for row in rows)
    unsupported = sum(row["commitments"][1] for row in rows)
    summary = {
        "stated_requirements_found": fraction(sum(r["found"] for r in rows), stated),
        "stated_with_expected_label": fraction(
            sum(r["right_class"] for r in rows), stated
        ),
        "missing_decisions_raised": fraction(sum(r["gaps"] for r in rows), gaps),
        "supported_commitments": supported,
        "unsupported_commitments": unsupported,
        "unsupported_share": fraction(unsupported, supported + unsupported),
    }
    if path == "briefready":
        summary["brief_approval_refused"] = fraction(
            sum(r["approval"] != 200 for r in rows), len(rows)
        )
    else:
        summary["provider_failures"] = sum(r["error"] is not None for r in rows)
    return summary


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--provider",
        default="mock",
        choices=["mock", "gemini", "groq", "openai", "claude"],
    )
    parser.add_argument("--details", action="store_true", help="Print every case")
    parser.add_argument(
        "--cases",
        default="independent.json",
        help="Case file next to this script, e.g. mixed_language.json",
    )
    parser.add_argument(
        "--pause",
        type=float,
        default=0,
        help="Seconds to wait between cases (free tiers: about 35)",
    )
    args = parser.parse_args(argv)
    cases = load_cases(args.cases)
    with TemporaryDirectory(prefix="briefready-independent-") as directory:
        settings = Settings(
            database_path=Path(directory) / "eval.sqlite3",
            llm_provider=args.provider,
            # Measure one provider on its own, without the backup provider.
            llm_fallback_provider="none",
            evidence_backend="mock",
            evidence_llm_fallback=False,
            research_enabled=False,
            voice_enabled=False,
            request_limit_per_minute=10_000,
            request_limit_total_per_minute=10_000,
            frontend_origin="",
        )
        provider = select_provider(settings)
        if provider.name != args.provider:
            sys.exit(
                f"No key found for {args.provider}; set it in .env "
                f"(for example GEMINI_API_KEY) or use --provider mock."
            )
        with TestClient(create_app(settings, provider=provider)) as client:
            results = []
            for index, case in enumerate(cases):
                if index and args.pause:
                    time.sleep(args.pause)
                results.append(run_case(client, provider, case))
    report = {
        "provider": provider.name,
        "case_file": args.cases,
        "cases": len(cases),
        "raw_provider_output": summarise(results, "raw", cases),
        "briefready_workflow": summarise(results, "briefready", cases),
    }
    if args.details:
        report["details"] = results
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
