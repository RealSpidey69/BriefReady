import json
import re


class MockProvider:
    """Deterministic, conservative English demo rules, not a general NLP model."""

    name = "mock"

    def complete(self, system: str, user: str) -> str:
        data = json.loads(user.split("\n", 1)[1].rsplit("\n", 1)[0])
        text = data.get("verified_translation", data["original_request"])
        items = []

        def add(label, classification, quotation=None, item_type="decision"):
            items.append(
                {
                    "type": item_type,
                    "label": label,
                    "classification": classification,
                    "quotation": quotation,
                }
            )

        website = re.search(r"\bwebsite\b", text, re.I)
        # Only the documented simple construction pattern is classified as stated.
        direct = re.fullmatch(
            r"\s*Build a (?:(?:modern|simple) )?website(?: quickly)?[.!]?\s*",
            text,
            re.I,
        )
        if website:
            add(
                "Website",
                "Confirmed" if direct else "Unclear",
                website[0],
                "deliverable",
            )
        else:
            add("Project scope", "Unclear", text[:200], "scope")
        style = re.search(
            r"\b(modern|simple|beautiful|user-friendly|intuitive)\b", text, re.I
        )
        timing = re.search(r"\b(quickly|ASAP|soon|urgent|fast)\b", text, re.I)
        if style:
            add("Visual style", "Unclear", style[0])
        elif website:
            add("Visual style", "Missing")
        if timing:
            add("Deadline", "Unclear", timing[0])
        else:
            date = re.search(r"\b(?:deadline|launch|by|due)\b[^\n.!?]*", text, re.I)
            add("Deadline", "Unclear" if date else "Missing", date[0] if date else None)
        for label, pattern in [
            ("Pages", r"\b(?:pages?|home|about|contact)\b[^\n.!?]*"),
            ("Content owner", r"\b(?:content|text|images|copy)\b[^\n.!?]*"),
            (
                "Definition of done",
                r"\b(?:done|acceptance|complete|finished)\b[^\n.!?]*",
            ),
        ]:
            match = re.search(pattern, text, re.I)
            add(label, "Unclear" if match else "Missing", match[0] if match else None)
        return json.dumps({"items": items})
