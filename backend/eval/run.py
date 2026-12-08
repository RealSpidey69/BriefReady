"""Replay annotated single-prompt responses in both evaluation paths."""

import json
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

ROOT = Path(__file__).resolve().parent
CASES = json.loads((ROOT / "cases.json").read_text(encoding="utf-8"))
BASELINE = (ROOT / "single-prompt.txt").read_text(encoding="utf-8")


class ReplayProvider:
    name = "fixture-replay"

    def __init__(self, cases):
        self.responses = {case["request"]: case["fixture_response"] for case in cases}

    def complete(self, system, user):
        if system == BASELINE:
            request = json.loads(user)["request"]
            return json.dumps(self.responses[request])
        payload = json.loads(user.splitlines()[1])
        return json.dumps(
            {"items": self.responses[payload["original_request"]]["items"]}
        )


def call(client, method, path, **kwargs):
    response = client.request(method, path, **kwargs)
    response.raise_for_status()
    return response


def capture(client, text):
    result = call(client, "POST", "/sessions", json={"original_request": text}).json()
    return f"/sessions/{result['session']['id']}"


def fraction(numerator, denominator):
    return {
        "numerator": numerator,
        "denominator": denominator,
        "rate": round(numerator / denominator, 4) if denominator else None,
    }


def metrics(samples):
    correct = classified = valid = quoted = unsupported = 0
    useful = expected = suggested = commitments = 0
    for case, items, questions, committed in samples:
        for item in items:
            label = item["label"]
            gold = case["gold"].get(label, {})
            correct += item["classification"] == gold.get("classification")
            classified += 1
            quote = item.get("quotation")
            if quote:
                quoted += 1
                valid += quote in case["request"]
        for item in committed:
            commitments += 1
            gold = case["gold"].get(item["label"], {})
            unsupported += gold.get("classification") != "Confirmed" or item[
                "quotation"
            ] != gold.get("supported_quote")
        question_set = set(questions)
        expected_set = set(case["useful_questions"])
        suggested += len(question_set)
        expected += len(expected_set)
        useful += len(question_set & expected_set)
    return {
        "quotation_validity": fraction(valid, quoted),
        "classification_precision": fraction(correct, classified),
        "commitments": commitments,
        "unsupported_commitments": unsupported,
        "question_usefulness_proxy": {
            "precision": fraction(useful, suggested),
            "recall": fraction(useful, expected),
        },
    }


def edit_copy_probe(client, root, brief):
    export = f"{root}/brief/export"
    initial = call(client, "GET", export).text
    website = next(field for field in brief["fields"] if field["label"] == "Website")
    revised = call(
        client,
        "PATCH",
        f"{root}/brief",
        json={"revision": brief["revision"], "values": {website["item_id"]: "Website"}},
    ).json()
    updated = call(client, "GET", export).text
    assert revised["status"] == "DRAFT - not approved"
    assert initial.startswith("Project brief\nAPPROVED")
    assert updated.startswith("Project brief\nDRAFT - not approved")
    assert "Website: Website" in updated
    return {
        "approved_copy": True,
        "edited_text_in_copy": True,
        "edit_invalidates_approval": True,
    }


def settings_for(database_path):
    return Settings(
        database_path=database_path,
        llm_provider="mock",
        evidence_backend="mock",
        evidence_llm_fallback=False,
        evidence_threshold=0.90,
        research_enabled=False,
        voice_enabled=False,
        analysis_max_chars=20_000,
        request_limit_per_minute=1000,
        request_limit_total_per_minute=1000,
        frontend_origin="",
    )


def evaluate(client, provider):
    baseline = []
    workflow = []
    copy_edit = None
    for case in CASES:
        replay = json.loads(
            provider.complete(BASELINE, json.dumps({"request": case["request"]}))
        )
        baseline.append(
            (
                case,
                replay["items"],
                replay["questions"],
                [
                    item
                    for item in replay["items"]
                    if item["classification"] == "Confirmed"
                ],
            )
        )
        root = capture(client, case["request"])
        analysis = call(client, "POST", f"{root}/analyse").json()
        items = analysis["items"]
        questions = call(client, "POST", f"{root}/questions/generate").json()[
            "questions"
        ]
        labels = {item["id"]: item["label"] for item in items}
        brief = call(client, "POST", f"{root}/brief/refine").json()
        approved = client.post(
            f"{root}/brief/approve", json={"revision": brief["revision"]}
        )
        if approved.status_code not in (200, 409):
            approved.raise_for_status()
        committed = []
        if approved.status_code == 200:
            approved_brief = approved.json()
            committed = [
                deepcopy(field)
                for field in approved_brief["fields"]
                if field["quotation"]
            ]
            if case["id"] == "golden":
                copy_edit = edit_copy_probe(client, root, approved_brief)
        workflow.append(
            (case, items, [labels[q["item_id"]] for q in questions], committed)
        )
        call(client, "DELETE", root)
    assert copy_edit is not None
    return {
        "cases": len(CASES),
        "target_unsupported_commitments": 0,
        "single_prompt": {**metrics(baseline), "copy_edit": None},
        "briefready": {**metrics(workflow), "copy_edit": copy_edit},
    }


def main():
    provider = ReplayProvider(CASES)
    with TemporaryDirectory(prefix="briefready-eval-") as directory:
        app = create_app(
            settings_for(Path(directory) / "eval.sqlite3"), provider=provider
        )
        with TestClient(app) as client:
            print(json.dumps(evaluate(client, provider), indent=2))


if __name__ == "__main__":
    main()
