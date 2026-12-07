import hashlib
import re
from typing import Protocol

import numpy as np

from app.evidence.types import Candidate, EvidenceSource
from app.schemas.domain import SourceType


class Embedder(Protocol):
    name: str

    def encode(self, texts: list[str]) -> np.ndarray: ...


class MockEmbedder:
    name = "mock"

    def encode(self, texts: list[str]) -> np.ndarray:
        vectors = np.zeros((len(texts), 128), dtype=float)
        for row, text in enumerate(texts):
            for token in re.findall(r"\w+", text.lower()):
                column = (
                    int.from_bytes(hashlib.sha256(token.encode()).digest()[:4]) % 128
                )
                vectors[row, column] += 1
        return vectors


class SentenceTransformerEmbedder:
    name = "sentence-transformers"

    def __init__(self, model: str, *, local_only: bool = True):
        self.model_name = model
        self.local_only = local_only
        self._model = None

    def encode(self, texts: list[str]) -> np.ndarray:
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(
                self.model_name,
                local_files_only=self.local_only,
                trust_remote_code=False,
            )
        return np.asarray(self._model.encode(texts, convert_to_numpy=True))


def cosine_similarity(query: np.ndarray, vectors: np.ndarray) -> np.ndarray:
    query = np.asarray(query, dtype=float)
    vectors = np.asarray(vectors, dtype=float)
    if query.ndim != 1 or vectors.ndim != 2 or vectors.shape[1] != query.size:
        raise ValueError("Incompatible embedding shapes")
    if not np.isfinite(query).all() or not np.isfinite(vectors).all():
        raise ValueError("Embeddings must be finite")
    # Scale first to prevent overflow for large finite values.
    query = query / max(float(np.max(np.abs(query), initial=0)), 1)
    vectors = vectors / np.maximum(np.max(np.abs(vectors), axis=1, keepdims=True), 1)
    denominator = np.linalg.norm(vectors, axis=1) * np.linalg.norm(query)
    return np.clip(
        np.divide(
            vectors @ query,
            denominator,
            out=np.zeros(len(vectors)),
            where=denominator != 0,
        ),
        -1,
        1,
    )


def eligible_sources(
    sources: list[EvidenceSource], session_id: str
) -> list[EvidenceSource]:
    return [
        source
        for source in sources
        if source.document.session_id == session_id
        and source.verified
        and source.document.source_type
        in (SourceType.CLIENT_REQUEST, SourceType.CLIENT_RESPONSE)
    ]


class Retriever:
    def __init__(self, embedder: Embedder, top_k: int = 5):
        if top_k < 1:
            raise ValueError("top_k must be positive")
        self.embedder = embedder
        self.top_k = top_k

    def retrieve(
        self, claim: str, sources: list[EvidenceSource], session_id: str
    ) -> list[Candidate]:
        spans = []
        for source in eligible_sources(sources, session_id):
            for match in re.finditer(
                r".+?(?:[.!?](?=\s|$)|\n|$)", source.document.text, re.S
            ):
                if match[0].strip():
                    spans.append(
                        (source.document.id, match.start(), match.end(), match[0])
                    )
        if not spans:
            return []
        if len(spans) > 2000:
            raise ValueError("Too many candidate spans")
        embeddings = self.embedder.encode([claim] + [span[3] for span in spans])
        if len(embeddings) != len(spans) + 1:
            raise ValueError("Missing embeddings")
        similarities = cosine_similarity(embeddings[0], embeddings[1:])
        order = np.argsort(-similarities, kind="stable")[: self.top_k]
        # Similarity ranks candidates only; it never establishes evidence support.
        return [
            Candidate(
                source_id=spans[i][0],
                start=spans[i][1],
                end=spans[i][2],
                quotation=spans[i][3],
                similarity=float(similarities[i]),
            )
            for i in order
        ]
