"""Answers that cover several decisions, per-decision quotes, and corrections."""

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.schemas.domain import AuditEvent, SourceDocument
from app.services.answers import split_answer
from app.services.storage import Storage

GOLDEN = "Build a modern website quickly."


def test_split_assigns_each_sentence_to_its_decision():
    text = "Home, About and Contact. Launch by 30 June 2027."
    own, others = split_answer(text, "Pages", {"d": "Deadline"})
    assert text[own.start : own.end] == "Home, About and Contact."
    assert text[others["d"].start : others["d"].end] == "Launch by 30 June 2027."


def test_split_keeps_own_sentence_and_ignores_hedged_ones():
    text = "I will send the photos by 5 May. Maybe launch in June 2027."
    own, others = split_answer(text, "Content owner", {"d": "Deadline"})
    # The sentence matching the question stays with it, even with a date in it.
    assert text[own.start : own.end] == text
    assert others == {}


def test_split_matches_unfamiliar_labels_by_word_stem():
    text = "Home and Menu pages. Customers pay with UPI."
    own, others = split_answer(text, "Pages", {"p": "Payment method"})
    assert text[others["p"].start : others["p"].end] == "Customers pay with UPI."
    assert text[own.start : own.end] == "Home and Menu pages."


def setup(tmp_path):
    path = tmp_path / "answers.sqlite3"
    client = TestClient(create_app(Settings(database_path=path)))
    client.__enter__()
    sid = client.post("/sessions", json={"original_request": GOLDEN}).json()["session"][
        "id"
    ]
    base = f"/sessions/{sid}"
    client.post(f"{base}/analyse")
    state = client.post(f"{base}/questions/generate").json()
    labels = {item["id"]: item["label"] for item in state["items"]}
    questions = {labels[q["item_id"]]: q["id"] for q in state["questions"]}
    return client, base, questions, Storage(path), sid


def items(state):
    return {item["label"]: item for item in state["items"]}


def test_one_answer_updates_every_decision_it_settles(tmp_path):
    client, base, questions, _, _ = setup(tmp_path)
    answer = "Home, About and Contact. Launch by 30 June 2027."
    result = client.post(
        f"{base}/questions/{questions['Pages']}/respond",
        json={"action": "accept", "text": answer},
    ).json()
    by_label = items(result)
    assert by_label["Pages"]["quotation"] == "Home, About and Contact."
    assert by_label["Deadline"]["classification"] == "Confirmed"
    assert by_label["Deadline"]["quotation"] == "Launch by 30 June 2027."
    assert by_label["Deadline"]["approval_status"] == "proposed"
    assert result["also_updated"] == ["Deadline"]
    open_ids = {q["id"] for q in result["questions"]}
    assert questions["Deadline"] not in open_ids
    assert {q["label"] for q in result["answered"]} == {"Pages", "Deadline"}
    # Both decisions can be approved from their own exact quotes.
    brief = client.post(f"{base}/brief/refine").json()
    approved = client.post(
        f"{base}/brief/approve", json={"revision": brief["revision"]}
    )
    assert approved.status_code == 200, approved.text
    values = {f["label"]: f["value"] for f in approved.json()["fields"]}
    assert values["Deadline"] == "Launch by 30 June 2027."
    client.__exit__(None, None, None)


def test_answer_that_only_settles_another_decision_keeps_its_question_open(tmp_path):
    client, base, questions, _, _ = setup(tmp_path)
    result = client.post(
        f"{base}/questions/{questions['Pages']}/respond",
        json={"action": "accept", "text": "Launch by 30 June 2027."},
    ).json()
    by_label = items(result)
    assert by_label["Deadline"]["classification"] == "Confirmed"
    assert by_label["Pages"]["classification"] == "Missing"
    pages = next(q for q in result["questions"] if q["id"] == questions["Pages"])
    # The follow-up says the answer fits another question, then asks again.
    assert pages["status"] == "open"
    assert "That seems to answer something else." in pages["text"]
    client.__exit__(None, None, None)


def test_accepted_answer_can_be_corrected_and_keeps_history(tmp_path):
    client, base, questions, storage, sid = setup(tmp_path)
    url = f"{base}/questions/{questions['Pages']}/respond"
    first = client.post(url, json={"action": "accept", "text": "Home and About."})
    assert first.status_code == 200
    old_source = items(first.json())["Pages"]["source_document_id"]
    brief = client.post(f"{base}/brief/refine").json()
    approved = client.post(
        f"{base}/brief/approve", json={"revision": brief["revision"]}
    )
    assert approved.json()["status"] == "APPROVED"

    # Only a specific corrected answer can replace a confirmed one.
    assert client.post(url, json={"action": "reject"}).status_code == 409
    vague = client.post(url, json={"action": "edit", "text": "Not sure."})
    assert vague.status_code == 409
    assert "unchanged" in vague.json()["detail"]

    corrected = client.post(
        url, json={"action": "edit", "text": "Home, About, Menu and Contact."}
    )
    assert corrected.status_code == 200, corrected.text
    pages = items(corrected.json())["Pages"]
    assert pages["quotation"] == "Home, About, Menu and Contact."
    assert pages["source_document_id"] != old_source
    assert pages["approval_status"] == "proposed"
    answered = {q["label"]: q for q in corrected.json()["answered"]}
    assert answered["Pages"]["answer"] == "Home, About, Menu and Contact."
    # The earlier answer stays on record, and approval needs doing again.
    texts = {s.text for s in storage.list(SourceDocument, sid)}
    assert {"Home and About.", "Home, About, Menu and Contact."} <= texts
    actions = {e.action for e in storage.list(AuditEvent, sid)}
    assert "answer_corrected" in actions
    export = client.get(f"{base}/brief/export").text
    assert "DRAFT - not approved" in export
    refreshed = client.post(f"{base}/brief/refine").json()
    values = {f["label"]: f["value"] for f in refreshed["fields"]}
    assert values["Pages"] == "Home, About, Menu and Contact."
    client.__exit__(None, None, None)
