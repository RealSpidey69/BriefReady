import math


def diagnostic_score(q: int, h: int, p_entailment: float) -> float:
    """V = Q × H × P(E): illustrative diagnostic, NOT a validated probability."""
    if q not in (0, 1) or h not in (0, 1):
        raise ValueError("Q and H must be binary")
    if not math.isfinite(p_entailment) or not 0 <= p_entailment <= 1:
        raise ValueError("Entailment support must be finite and between 0 and 1")
    return q * h * p_entailment
