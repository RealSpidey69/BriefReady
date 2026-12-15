import json
import re
from importlib.resources import files
from typing import Protocol

from app.evidence.types import EntailmentResult
from app.llm.providers import Provider, ProviderError


class EntailmentError(RuntimeError):
    pass


class Entailment(Protocol):
    name: str

    def classify(self, premise: str, hypothesis: str) -> EntailmentResult: ...


NEGATIONS = {"not", "no", "never", "without", "cannot", "none", "nor"}
MONTH_WORDS = {
    "jan",
    "january",
    "feb",
    "february",
    "mar",
    "march",
    "apr",
    "april",
    "may",
    "jun",
    "june",
    "jul",
    "july",
    "aug",
    "august",
    "sep",
    "sept",
    "september",
    "oct",
    "october",
    "nov",
    "november",
    "dec",
    "december",
}


class MockEntailment:
    """Conservative deterministic English demo rules; not a trained NLI model."""

    name = "mock"

    def classify(self, premise: str, hypothesis: str) -> EntailmentResult:
        stop = {
            "a",
            "an",
            "the",
            "we",
            "i",
            "need",
            "want",
            "build",
            "create",
            "must",
            "be",
            "is",
            "are",
            "on",
            "by",
            "of",
            "to",
            "have",
            "not",
            "no",
            "do",
            # Function words: sharing one of these does not make two clauses
            # about the same thing, so they must not trigger a contradiction.
            "with",
            "and",
            "or",
            "for",
            "in",
            "at",
            "from",
            "our",
            "my",
            "your",
            "it",
            "this",
            "that",
            "can",
            "should",
            "will",
        }

        def tokens(text):
            return set(re.findall(r"\b[\w-]+\b", text.lower())) - stop

        def words_in_order(text):
            return re.findall(r"[\w'’-]+", text.lower())

        def negated_near(text, word):
            """Whether a negation sits just before this word ("don't need UPI").

            A negation elsewhere in the sentence ("works without errors")
            is about something else and does not count.
            """
            sequence = words_in_order(text)
            for index, token in enumerate(sequence):
                if token != word:
                    continue
                window = sequence[max(0, index - 4) : index]
                if any(w in NEGATIONS or w.endswith(("n't", "n’t")) for w in window):
                    return True
            return False

        def has_date(text):
            return bool(MONTH_WORDS & set(words_in_order(text))) or bool(
                re.search(
                    r"\b\d{4}-\d{1,2}-\d{1,2}\b|\b\d{1,2}/\d{1,2}/\d{2,4}\b", text
                )
            )

        claim = tokens(hypothesis)
        numbers = set(re.findall(r"\b\d[\d.-]*\b", hypothesis))
        supported = False
        for clause in re.split(r"(?<=[.!?])\s+|\n", premise):
            words = tokens(clause)
            shared = (claim - numbers) & words
            if not shared:
                continue
            other_numbers = set(re.findall(r"\b\d[\d.-]*\b", clause))
            # Opposite meaning: the shared subject is negated in one text only.
            opposite = any(
                negated_near(clause, word) != negated_near(hypothesis, word)
                for word in shared
            )
            # Different values for the same thing: two different dates, or the
            # same statement with a different number ("3 pages" / "5 pages").
            # An unrelated number ("under 2 seconds") in a sentence that merely
            # mentions the same word is not a conflict.
            same_statement = (claim - numbers) <= words or len(shared) >= 2
            different_numbers = bool(
                numbers and other_numbers and numbers != other_numbers
            ) and ((has_date(clause) and has_date(hypothesis)) or same_statement)
            if opposite or different_numbers:
                return EntailmentResult(label="contradiction", confidence=1)
            if claim and claim <= words:
                supported = True
        return EntailmentResult(
            label="entailment" if supported else "neutral",
            confidence=1 if supported else 0.5,
        )


class HFEntailment:
    name = "hf"

    def __init__(self, model: str, *, local_only: bool = True):
        self.model_name = model
        self.local_only = local_only
        self._tokenizer = None
        self._model = None

    def classify(self, premise: str, hypothesis: str) -> EntailmentResult:
        try:
            import torch
            from transformers import AutoModelForSequenceClassification, AutoTokenizer

            if self._model is None:
                self._tokenizer = AutoTokenizer.from_pretrained(
                    self.model_name,
                    local_files_only=self.local_only,
                    trust_remote_code=False,
                )
                self._model = AutoModelForSequenceClassification.from_pretrained(
                    self.model_name,
                    local_files_only=self.local_only,
                    trust_remote_code=False,
                )
                self._model.eval()
            encoded = self._tokenizer(
                premise, hypothesis, return_tensors="pt", truncation=False
            )
            limit = min(
                self._tokenizer.model_max_length,
                getattr(self._model.config, "max_position_embeddings", 512),
                512,
            )
            if encoded["input_ids"].shape[1] > limit:
                raise EntailmentError("Context exceeds NLI model limit")
            labels = {
                int(key): value.lower()
                for key, value in self._model.config.id2label.items()
            }
            if set(labels.values()) != {"entailment", "neutral", "contradiction"}:
                raise EntailmentError("Unrecognized NLI label mapping")
            with torch.inference_mode():
                scores = torch.softmax(self._model(**encoded).logits[0], dim=-1)
            index = int(scores.argmax())
            return EntailmentResult(
                label=labels[index], confidence=float(scores[index])
            )
        except Exception as error:
            raise EntailmentError("Local NLI unavailable or invalid") from error


class LLMEntailment:
    name = "llm"

    def __init__(self, provider: Provider):
        self.provider = provider

    def classify(self, premise: str, hypothesis: str) -> EntailmentResult:
        if self.provider.name == "mock":
            raise EntailmentError("LLM fallback requires a live provider")
        if len(premise) + len(hypothesis) > 25_000:
            raise EntailmentError("Context exceeds LLM validation limit")
        system = files("app.llm").joinpath("prompts/entailment-v1.txt").read_text()
        system += json.dumps(EntailmentResult.model_json_schema())
        user = json.dumps(
            {"premise": premise, "hypothesis": hypothesis}, ensure_ascii=True
        )
        for attempt in range(2):
            try:
                raw = self.provider.complete(system, user)
                if len(raw) > 10_000:
                    raise ValueError("Output too long")
                return EntailmentResult.model_validate_json(raw)
            except ProviderError as error:
                raise EntailmentError("LLM unavailable") from error
            except ValueError:
                if attempt == 0:
                    system += (
                        "\n"
                        + files("app.llm").joinpath("prompts/retry-v1.txt").read_text()
                    )
        raise EntailmentError("LLM returned invalid schema twice")


class FallbackEntailment:
    name = "hf_with_llm_fallback"

    def __init__(self, primary: Entailment, fallback: Entailment):
        self.primary = primary
        self.fallback = fallback

    def classify(self, premise: str, hypothesis: str) -> EntailmentResult:
        try:
            return self.primary.classify(premise, hypothesis)
        except EntailmentError:
            # Neutral and contradiction are valid judgments, not fallback triggers.
            return self.fallback.classify(premise, hypothesis)
