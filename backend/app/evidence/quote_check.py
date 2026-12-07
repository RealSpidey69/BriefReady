from dataclasses import dataclass


@dataclass(frozen=True)
class QuoteCheck:
    q: int
    start: int | None = None
    end: int | None = None


def quote_check(source: str, quotation: str | None) -> QuoteCheck:
    """Q=1 only for a non-empty exact substring, never a semantic judgment.

    Offsets are Unicode character indices, start inclusive and end exclusive.
    Repeated matches resolve to the first exact occurrence, without normalization.
    """
    if not quotation:
        return QuoteCheck(0)
    start = source.find(quotation)
    if start == -1:
        return QuoteCheck(0)
    return QuoteCheck(1, start, start + len(quotation))
