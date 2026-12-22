"""P3 search in revision sets (app.revision.search): windows, ranking, and when it runs."""

from __future__ import annotations

import dataclasses
import hashlib
import re
from datetime import date

import pytest

from app.ai.llm import LLMConfig, LLMGateway, MockProvider
from app.revision import search
from app.revision.sets import MATERIALS_BUDGET_CHARS, Exam, Material, gather, make_set

EXAM = Exam("Midterm 2: sampling and the standard error", date(2026, 12, 11), "exam")
KEY = "The standard error shrinks as the sample size grows."


class WordsProvider(MockProvider):
    """Bag-of-words vectors, so texts that share words score as similar (the stock mock's
    vectors are hashes, which rank at random)."""

    @staticmethod
    def _vector(text: str, dims: int) -> list[float]:
        v = [0.0] * dims
        for w in re.findall(r"[a-z]+", text.lower()):
            if len(w) > 3:
                v[int(hashlib.sha256(w.encode()).hexdigest(), 16) % dims] += 1.0
        return v


def gateway(*steps, provider_cls=WordsProvider, **config):
    provider = provider_cls(list(steps), embed_dimensions=256)
    cfg = dataclasses.replace(LLMConfig.from_env({"MODEL_PROVIDER": "mock"}), **config)
    return LLMGateway(cfg, provider, sleep=lambda s: None), provider


def filler(topic: str, words: int) -> str:
    base = f"Lecture notes on {topic} with worked examples, definitions and exercises. ".split()
    return " ".join(base[i % len(base)] for i in range(words))


# Two files that together pass the budget: a long one on another topic and one with the key fact.
REGRESSION = Material("Week 3 regression.pdf", filler("linear regression residuals", 4000))
SAMPLING = Material(
    "Week 12 sampling.pdf",
    filler("survey design", 300) + " " + (KEY + " ") * 6 + filler("survey design", 300),
)


def test_sliding_spans_match_p3():
    assert search.sliding_spans(0, 200, 40) == []
    assert search.sliding_spans(150, 200, 40) == [(0, 150)]
    assert search.sliding_spans(500, 200, 40) == [(0, 200), (160, 360), (320, 500)]
    with pytest.raises(ValueError):
        search.sliding_spans(10, 5, 5)


def test_chunks_take_turns_across_files_under_the_cap(monkeypatch):
    monkeypatch.setattr(search, "MAX_CHUNKS", 4)
    passages = search.chunk([("a", filler("a", 2000)), ("b", filler("b", 2000))])
    assert [p.name for p in passages] == ["a", "b", "a", "b"]


def test_select_keeps_the_passages_closest_to_the_exam_within_the_budget():
    gw, provider = gateway()
    passages = search.chunk([(REGRESSION.name, REGRESSION.text), (SAMPLING.name, SAMPLING.text)])
    picked = search.select(gw, f"STAT 301: {EXAM.name}", passages, 3000)
    assert sum(len(p.text) for p in picked) <= 3000
    assert picked and all(p.name == SAMPLING.name for p in picked)
    assert any(KEY in p.text for p in picked)
    assert provider.embed_purposes[-1] == "query"
    assert set(provider.embed_purposes[:-1]) == {"document"}


def test_files_that_fit_go_whole_with_no_embedding():
    gw, provider = gateway()
    notes = Material("Week 12 notes.pdf", KEY)
    sent, files, searched = gather(gw, EXAM, [notes], "STAT 301")
    assert (sent, files, searched) == ([notes], 1, False)
    assert provider.embed_calls == []


def test_files_over_the_budget_are_searched():
    gw, _ = gateway()
    assert len(REGRESSION.text) + len(SAMPLING.text) > MATERIALS_BUDGET_CHARS
    sent, files, searched = gather(gw, EXAM, [REGRESSION, SAMPLING], "STAT 301")
    assert searched and files >= 1
    assert sum(len(m.text) for m in sent) <= MATERIALS_BUDGET_CHARS
    assert any(KEY in m.text for m in sent)


def test_if_embedding_fails_the_files_go_whole():
    gw, provider = gateway(embed_model=None)  # the gateway raises LLMError (config)
    sent, files, searched = gather(gw, EXAM, [REGRESSION, SAMPLING], "STAT 301")
    assert not searched and sent == [REGRESSION, SAMPLING] and files == 2
    assert provider.embed_calls == []


def test_a_set_from_searched_passages_cites_the_file_it_came_from():
    gw, _ = gateway()
    sent, _, _ = gather(gw, EXAM, [REGRESSION, SAMPLING], "STAT 301")
    n = next(i for i, m in enumerate(sent, start=1) if KEY in m.text)
    question = {
        "question": "What happens to the standard error as the sample grows?",
        "choices": ["It shrinks", "It grows", "It stays the same", "It doubles"],
        "correct_index": 0,
        "topic": "Standard error",
        "material": n,
        "excerpt": KEY,
        "answer_statement": "The notes say it shrinks as the sample size grows.",
    }
    verdict = {"verdicts": [{"index": 0, "supported": True, "reason": "ok"}]}
    gw, provider = gateway({"questions": [question]}, verdict)
    result = make_set(gw, EXAM, [REGRESSION, SAMPLING], count=1, course="STAT 301")
    assert result.searched
    assert result.questions[0]["source"]["name"] == SAMPLING.name
    # Only passages reached the model, never the whole long file.
    assert all(b.text != REGRESSION.text for b in provider.calls[0].request.untrusted)
