"""Pick the parts of a class's files that matter for the exam: P3's retrieval, run per request.

Ported from the RAG pipeline of our P3 project (QnA, `backend/app/services/rag/`, Hriday Thakkar
and Sehar Randhawa): the sliding-window chunker (`ingestion/chunkers/sliding.py`) and embedding
search ranked by similarity (`retrieval.py`). P3 kept its vectors in Chroma; here nothing is
stored. When a set is asked for, the class's files are cut into overlapping word windows, each
window and the exam are embedded through the gateway, and the windows most similar to the exam
are sent to the question writer (`app.revision.sets`), up to its character budget.

Search only runs when the files do not all fit in that budget; when they fit, every file goes
whole, as before. The caller falls back to whole files if embedding fails.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from app.ai.llm import LLMGateway

CHUNK_WORDS = 200
OVERLAP_WORDS = 40
MAX_CHUNKS = 240  # bounds the embedding work for one set
EMBED_BATCH = 48


@dataclass(frozen=True)
class Passage:
    """One window of a file: `material` is the file's index, `start` the first word's index."""

    name: str
    text: str
    material: int
    start: int


def sliding_spans(n_words: int, chunk_size: int, overlap: int) -> list[tuple[int, int]]:
    """Windows of `chunk_size` words, each starting `chunk_size - overlap` words after the last;
    the final window ends at `n_words`. Text that fits one window is returned whole. (P3.)"""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must satisfy 0 <= overlap < chunk_size")
    if n_words <= 0:
        return []
    if n_words <= chunk_size:
        return [(0, n_words)]
    step = chunk_size - overlap
    spans: list[tuple[int, int]] = []
    start = 0
    while True:
        end = min(start + chunk_size, n_words)
        spans.append((start, end))
        if end == n_words:
            return spans
        start += step


def chunk(names_and_texts: Sequence[tuple[str, str]]) -> list[Passage]:
    """Every file's windows, taken in turn from each file so a long file cannot crowd out the
    rest when there are more than MAX_CHUNKS."""
    per_file: list[list[Passage]] = []
    for n, (name, text) in enumerate(names_and_texts):
        words = text.split()
        per_file.append(
            [
                Passage(name, " ".join(words[s:e]), n, s)
                for s, e in sliding_spans(len(words), CHUNK_WORDS, OVERLAP_WORDS)
            ]
        )
    out: list[Passage] = []
    depth = 0
    while len(out) < MAX_CHUNKS and any(depth < len(f) for f in per_file):
        for f in per_file:
            if depth < len(f) and len(out) < MAX_CHUNKS:
                out.append(f[depth])
        depth += 1
    return out


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def select(
    gateway: LLMGateway, query: str, passages: Sequence[Passage], budget_chars: int
) -> list[Passage]:
    """The passages most similar to `query` (similarity above 0), best first, until
    `budget_chars` is used; then put back in file order so each file reads top to bottom.
    Raises LLMError if embedding fails."""
    vectors: list[list[float]] = []
    for i in range(0, len(passages), EMBED_BATCH):
        batch = [p.text for p in passages[i : i + EMBED_BATCH]]
        vectors += gateway.embed(batch, task="revision_search", purpose="document").vectors
    q = gateway.embed([query], task="revision_search", purpose="query").vectors[0]
    scores = [cosine(q, v) for v in vectors]
    ranked = sorted(range(len(passages)), key=lambda i: (-scores[i], passages[i].material))
    chosen, used = [], 0
    for i in ranked:
        if scores[i] <= 0:  # shares nothing with the exam (P3 kept only hits over a threshold)
            break
        size = len(passages[i].text)
        if used + size > budget_chars:
            continue
        chosen.append(passages[i])
        used += size
    return sorted(chosen, key=lambda p: (p.material, p.start))
