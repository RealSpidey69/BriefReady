"""Split a client's answer into the parts that answer each open decision.

A client often answers more than was asked: "Home, About and Contact. Launch
by 30 June 2027." answers both the pages question and the deadline. These
deterministic English rules find which sentence answers which decision, so
each item quotes only its own part of the answer (with exact offsets) and
other open decisions the answer settles are updated too.

The rules are conservative: a sentence must match a decision's pattern, and
vague or hedged sentences never settle another decision.
"""

import re
from dataclasses import dataclass

MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
PATTERNS = {
    "deadline": re.compile(
        rf"\b\d{{1,2}}(?:st|nd|rd|th)?[\s\-/]+{MONTH}\b|\b{MONTH}[\s\-/]+\d{{1,2}}\b"
        rf"|\b{MONTH}[\s\-/]+\d{{4}}\b|\b\d{{4}}-\d{{2}}-\d{{2}}\b"
        r"|\b\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}\b"
        r"|\bwithin\s+\d+\s+(?:days?|weeks?|months?)\b"
        r"|\b(?:launch|live|deadline|deliver(?:ed)?|ready)\b[^.!?\n]*\b(?:by|before|on)\b",
        re.I,
    ),
    "budget": re.compile(
        r"(?:₹|rs\.?|inr|\$|usd|€|£)\s?\d|\b\d[\d,.]*\s?(?:k|lakhs?|lacs?|rupees|"
        r"dollars|euros|pounds|inr|usd)\b|\bbudget\b",
        re.I,
    ),
    "pages": re.compile(
        # "About" only as a page name, not the everyday word "about".
        r"\b(?:pages?|screens?|home|(?-i:About)(?: us)?|contact|menu|gallery|blog|"
        r"shop|cart|checkout|faq|services|portfolio|login|dashboard)\b",
        re.I,
    ),
    "inputs": re.compile(
        r"\b(?:I|we|my|our|you|your)\b[^.!?\n]*\b(?:send|provide|supply|write|"
        r"share|give|handle|bring|take care of)\b"
        r"|\b(?:photos?|images?|pictures?|copy|text|content|logo files?)\b",
        re.I,
    ),
    "done": re.compile(
        r"\b(?:done|complete|finished|ready|accept(?:ed)?|signed? off)\b[^.!?\n]*"
        r"\bwhen\b|\bwhen\b[^.!?\n]*\b(?:can|works?|is live|goes live)\b",
        re.I,
    ),
    "design": re.compile(
        r"\b(?:colou?rs?|blue|green|red|black|white|pink|gold|minimal|clean|"
        r"bold|fonts?|playful|elegant|dark mode|light theme|style)\b",
        re.I,
    ),
}
VAGUE = re.compile(
    r"\b(?:maybe|not sure|don['’]t know|undecided|tbd|asap|soon|probably|"
    r"i think|might|whenever|around|approx|approximately|roughly|"
    # Hinglish: about, approximately, maybe. "tak" (by, up to) is left out:
    # "30 October 2027 tak" is as exact as "by 30 October 2027".
    r"lagbhag|kareeb|karib|takriban|shayad)\b",
    re.I,
)
STOP = {"the", "and", "for", "with", "our", "your", "what", "which", "who"}


def decision_kind(label: str) -> str | None:
    """Which pattern answers a decision, from words in its label."""
    text = label.casefold()
    for kind, words in [
        ("deadline", r"deadline|date|launch|timeline|schedule"),
        ("budget", r"budget|cost|price"),
        ("done", r"done|acceptance|success"),
        ("inputs", r"content|owner|asset|photo|image|copy"),
        ("pages", r"\bpages?\b|screens?"),
        ("design", r"style|design|look|brand|colou?r"),
    ]:
        if re.search(words, text):
            return kind
    return None


def _label_words(label: str) -> set[str]:
    return {
        word for word in re.findall(r"[a-z]{3,}", label.casefold()) if word not in STOP
    }


def answers(label: str, sentence: str) -> bool:
    """Whether a sentence answers the decision with this label."""
    kind = decision_kind(label)
    if kind is not None:
        return bool(PATTERNS[kind].search(sentence))
    words = re.findall(r"[a-z]{3,}", sentence.casefold())
    # Unfamiliar labels ("Payment method") match on shared word stems.
    return any(
        any(word.startswith(stem[:4]) or stem.startswith(word) for word in words)
        for stem in _label_words(label)
    )


@dataclass(frozen=True)
class Span:
    start: int
    end: int


def sentences(text: str) -> list[Span]:
    """Sentence spans with surrounding spaces trimmed."""
    spans = []
    for match in re.finditer(r"[^.!?\n]+(?:[.!?]+|$)", text):
        start, end = match.start(), match.end()
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        if start < end:
            spans.append(Span(start, end))
    return spans


def split_answer(
    text: str, own_label: str, other_labels: dict[str, str]
) -> tuple[Span | None, dict[str, Span]]:
    """Assign parts of an answer to its own decision and to other open ones.

    Returns the span for the question's own decision (None if every sentence
    clearly answers something else) and a span for each other decision ID the
    answer settles. Sentences that match the question's own decision always
    stay with it.
    """
    parts = sentences(text)
    if not parts:
        return None, {}
    own = {
        i
        for i, span in enumerate(parts)
        if answers(own_label, text[span.start : span.end])
    }
    claimed: dict[int, str] = {}
    others: dict[str, Span] = {}
    for item_id, label in other_labels.items():
        for index, span in enumerate(parts):
            sentence = text[span.start : span.end]
            if (
                index not in own
                and index not in claimed
                and not VAGUE.search(sentence)
                and answers(label, sentence)
            ):
                claimed[index] = item_id
                others[item_id] = span
                break
    # The question's own part: the unclaimed run of sentences around its first
    # matching sentence, or else the first unclaimed run.
    free = [i for i in range(len(parts)) if i not in claimed]
    if not free:
        return None, others
    anchor = min(own) if own else free[0]
    first = last = anchor
    while first - 1 >= 0 and first - 1 not in claimed:
        first -= 1
    while last + 1 < len(parts) and last + 1 not in claimed:
        last += 1
    return Span(parts[first].start, parts[last].end), others
