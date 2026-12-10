import json
import re

# Other deliverables the offline demo recognises, besides "website".
DELIVERABLES = [
    (
        "Online store",
        r"\b(?:online (?:store|shop)|webshop"
        r"|e-?commerce(?: (?:site|store|website))?)\b",
        True,
    ),
    ("Mobile app", r"\b(?:mobile app|android app|ios app|iphone app|app)\b", False),
    ("Logo and branding", r"\b(?:logo|brand(?:ing)? kit|branding)\b", False),
    ("Dashboard", r"\b(?:dashboard|admin panel)\b", False),
    ("Chatbot", r"\b(?:chat ?bot)\b", False),
]
# Specific features that a client can state plainly. Each is a short phrase.
FEATURES = [
    (
        "Payment method",
        r"\bpay(?:ments?)?\s+(?:with|via|by|using|through)\s+"
        r"(?:UPI|cards?|credit cards?|debit cards?|PayPal|Razorpay|Stripe|cash)\b"
        r"|\b(?:UPI|Razorpay|Stripe|PayPal)\b",
    ),
    ("Online ordering", r"\border(?:ing)?\s+(?:online|food|cakes?|products?|items?)\b"),
    (
        "Booking or scheduling",
        r"\b(?:book|booking|schedule|pick|choose|select)\s+(?:an?\s+)?"
        r"(?:\w+\s+)?(?:slots?|appointments?|time slots?|dates?)\b",
    ),
    (
        "Mobile support",
        r"\b(?:work|works|working|run|runs|usable|look good)\s+on\s+"
        r"(?:mobiles?|phones?|smartphones?|tablets?)\b|\bmobile[- ]friendly\b",
    ),
    ("User accounts", r"\b(?:log ?in|sign ?up|user accounts?|customer accounts?)\b"),
    ("Integrations", r"\b(?:WhatsApp|Instagram|Google Maps|Facebook|Shopify)\b"),
    ("Languages", r"\b(?:Hindi|Marathi|Tamil|Bengali|multilingual|bilingual)\b"),
]
AMOUNT = r"(?:₹|Rs\.?\s?|INR\s?|\$)?\s?\d[\d,.]*\s?(?:k|lakhs?|lacs?|L)?\b"
BUDGET = re.compile(
    # Stop at the amount so "budget is around 40k and ..." quotes only the budget.
    rf"\b(?:budget|cost|price)\b[^\n.!?\d]{{0,40}}?{AMOUNT}"
    r"|(?:₹|Rs\.?\s?|INR\s?|\$)\s?\d[\d,.]*\s?(?:k|lakhs?)?\b"
    r"|\bbudget\b",
    re.I,
)
APPROXIMATE = re.compile(
    r"\b(?:around|about|approx\w*|roughly|under|upto|up to|max\w*|flexible|tbd)\b|~",
    re.I,
)
UNCERTAIN = re.compile(
    r"\b(?:not|no|never|without|maybe|might|perhaps|possibly|thinking|not sure)\b"
    r"|n['’]t\b",
    re.I,
)


def _sentence(text: str, position: int) -> str:
    start = max(text.rfind(mark, 0, position) for mark in ".!?\n") + 1
    ends = [text.find(mark, position) for mark in ".!?\n"]
    end = min((e for e in ends if e != -1), default=len(text))
    return text[start:end]


def _first_sentence(text: str) -> str:
    sentence = re.split(r"(?<=[.!?])\s+|\n", text.strip(), maxsplit=1)[0]
    if len(sentence) <= 200:
        return sentence
    cut = sentence[:200].rsplit(" ", 1)[0]
    return cut or sentence[:200]


class MockProvider:
    """Deterministic, conservative English demo rules, not a general NLP model.

    It exists so the app works offline and in tests. A live provider (for
    example the free Gemini or Groq tiers) gives far broader analysis.
    """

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

        def stated(match):
            # Plain statements are Confirmed; negated or hedged ones stay Unclear.
            sentence = _sentence(text, match.start())
            return "Unclear" if UNCERTAIN.search(sentence) else "Confirmed"

        website = re.search(r"\bwebsite\b", text, re.I)
        # Only the documented simple construction pattern is classified as stated.
        direct = re.fullmatch(
            r"\s*Build a (?:(?:modern|simple) )?website(?: quickly)?[.!]?\s*",
            text,
            re.I,
        )
        web_project = bool(website)
        if website:
            add(
                "Website",
                "Confirmed" if direct else "Unclear",
                website[0],
                "deliverable",
            )
        else:
            found = None
            for label, pattern, is_web in DELIVERABLES:
                found = re.search(pattern, text, re.I)
                if found:
                    add(label, stated(found), found[0], "deliverable")
                    web_project = is_web
                    break
            if not found:
                add("Project scope", "Unclear", _first_sentence(text), "scope")
                web_project = True
        if not direct:
            for label, pattern in FEATURES:
                match = re.search(pattern, text, re.I)
                if match:
                    add(label, stated(match), match[0], "feature")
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
            date = re.search(
                r"\b(?:deadline|launch|by|due|before)\b[^\n.!?]*", text, re.I
            )
            add("Deadline", "Unclear" if date else "Missing", date[0] if date else None)
        if not direct:
            budget = BUDGET.search(text)
            if budget is None:
                add("Budget", "Missing", item_type="budget")
            else:
                exact = re.search(r"\d", budget[0]) and not APPROXIMATE.search(
                    budget[0]
                )
                add(
                    "Budget",
                    "Confirmed" if exact else "Unclear",
                    budget[0].strip(),
                    "budget",
                )
        # Quotes stop at the end of the clause so long requests stay readable.
        checks = [
            ("Content owner", r"\b(?:content|text|images|copy)\b[^\n.!?,;]*"),
            (
                "Definition of done",
                r"\b(?:done|acceptance|complete|finished)\b[^\n.!?,;]*",
            ),
        ]
        if web_project:
            checks.insert(
                0,
                (
                    "Pages",
                    r"\b(?:pages?|home|about (?:us|page)|contact)\b[^\n.!?,;]*",
                ),
            )
        for label, pattern in checks:
            match = re.search(pattern, text, re.I)
            add(label, "Unclear" if match else "Missing", match[0] if match else None)
        return json.dumps({"items": items})
