"""Gateway behaviour with the mock provider: config, structured output, retries, errors, logs."""

from __future__ import annotations

import json
from dataclasses import asdict

import pytest
from pydantic import BaseModel

from app.ai import llm
from app.ai.llm import (
    ErrorKind,
    InMemorySink,
    LLMConfig,
    LLMError,
    LLMGateway,
    LLMRequest,
    MockProvider,
    RawReply,
    ToolCall,
    ToolSpec,
    Usage,
)
from app.ai.untrusted import UntrustedBlock


class Answer(BaseModel):
    word: str
    score: float


def make(script=(), *, delays=None, **cfg):
    provider = MockProvider(script)
    sink = InMemorySink()
    slept: list[float] = []
    config = LLMConfig.from_env({"MODEL_PROVIDER": "mock", "LLM_RETRY_DELAY_S": "0.5", **cfg})
    gw = LLMGateway(config, provider, sinks=[sink], sleep=slept.append)
    return gw, provider, sink, slept


def req(**kw):
    base = dict(task="t", role="extract", system="sys", instructions="do it")
    base.update(kw)
    return LLMRequest(**base)


# ---- configuration -------------------------------------------------------------------


def test_config_requires_explicit_provider():
    with pytest.raises(LLMError) as e:
        LLMConfig.from_env({})
    assert e.value.kind is ErrorKind.CONFIG


def test_config_mock_needs_no_credentials():
    c = LLMConfig.from_env({"MODEL_PROVIDER": "mock"})
    assert c.provider == "mock" and c.models["agent"] == "mock-model"


def test_config_vertex_reads_models_from_env_and_defaults_chat_to_agent():
    env = {
        "MODEL_PROVIDER": "vertex",
        "GOOGLE_CLOUD_PROJECT": "p",
        "LLM_MODEL_EXTRACT": "m-extract",
        "LLM_MODEL_AGENT": "m-agent",
        "EMBED_MODEL": "m-embed",
    }
    c = LLMConfig.from_env(env)
    assert c.models == {
        "extract": "m-extract",
        "agent": "m-agent",
        "chat": "m-agent",
        "syllabus": "m-extract",  # the syllabus reader defaults to the extract model
    }
    assert c.location == "us-central1" and c.embed_model == "m-embed"
    assert LLMConfig.from_env({**env, "LLM_MODEL_SYLLABUS": "m-syl"}).models["syllabus"] == "m-syl"


@pytest.mark.parametrize(
    "missing", ["GOOGLE_CLOUD_PROJECT", "LLM_MODEL_EXTRACT", "LLM_MODEL_AGENT", "EMBED_MODEL"]
)
def test_config_vertex_lists_missing_settings(missing):
    env = {
        "MODEL_PROVIDER": "vertex",
        "GOOGLE_CLOUD_PROJECT": "p",
        "LLM_MODEL_EXTRACT": "a",
        "LLM_MODEL_AGENT": "b",
        "EMBED_MODEL": "c",
    }
    del env[missing]
    with pytest.raises(LLMError) as e:
        LLMConfig.from_env(env)
    assert missing in e.value.detail


@pytest.mark.parametrize(
    "bad", [{"LLM_TIMEOUT_S": "abc"}, {"LLM_TIMEOUT_S": "0"}, {"EMBED_DIMENSIONS": "-1"}]
)
def test_config_rejects_bad_numbers(bad):
    with pytest.raises(LLMError):
        LLMConfig.from_env({"MODEL_PROVIDER": "mock", **bad})


# ---- plain and structured calls -------------------------------------------------------


def test_text_call_uses_model_for_role():
    gw, provider, _, _ = make(["hello"], LLM_MODEL_CHAT="chat-model")
    res = gw.generate(req(role="chat"))
    assert res.text == "hello" and res.parsed is None
    assert provider.calls[0].model == "chat-model"


def test_structured_output_is_validated_and_parsed():
    gw, _, _, _ = make([{"word": "hi", "score": 0.5}])
    res = gw.generate(req(schema=Answer))
    assert res.parsed == Answer(word="hi", score=0.5)


def test_structured_output_accepts_fenced_json():
    gw, _, _, _ = make(['```json\n{"word": "x", "score": 1}\n```'])
    assert gw.generate(req(schema=Answer)).parsed == Answer(word="x", score=1)


def test_schema_failure_is_retried_once_then_succeeds():
    gw, provider, sink, slept = make(["not json", {"word": "ok", "score": 1}])
    res = gw.generate(req(schema=Answer))
    assert res.parsed.word == "ok"
    assert len(provider.calls) == 2 and slept == [0.5]
    assert sink.records[0].attempts == 2 and sink.records[0].status == "ok"


def test_schema_failure_twice_raises_bad_output_with_safe_message():
    gw, provider, sink, _ = make(["nope", '{"word": 3}'])
    with pytest.raises(LLMError) as e:
        gw.generate(req(schema=Answer))
    assert e.value.kind is ErrorKind.BAD_OUTPUT
    assert "nothing was changed" in e.value.user_message
    assert len(provider.calls) == 2
    assert sink.records[0].status == "error" and sink.records[0].error_kind == "bad_output"


@pytest.mark.parametrize("kind", [ErrorKind.TIMEOUT, ErrorKind.UNAVAILABLE, ErrorKind.RATE_LIMITED])
def test_transient_errors_are_retried_exactly_once(kind):
    gw, provider, _, slept = make([LLMError(kind, "x"), "fine"])
    assert gw.generate(req()).text == "fine"
    assert len(provider.calls) == 2 and slept == [0.5]


def test_transient_error_twice_raises_and_never_retries_a_third_time():
    gw, provider, _, _ = make([LLMError(ErrorKind.TIMEOUT), LLMError(ErrorKind.TIMEOUT), "never"])
    with pytest.raises(LLMError) as e:
        gw.generate(req())
    assert e.value.kind is ErrorKind.TIMEOUT and e.value.call_id
    assert len(provider.calls) == 2


@pytest.mark.parametrize("kind", [ErrorKind.CONFIG, ErrorKind.BLOCKED, ErrorKind.INTERNAL])
def test_permanent_errors_are_not_retried(kind):
    gw, provider, _, slept = make([LLMError(kind), "never"])
    with pytest.raises(LLMError):
        gw.generate(req())
    assert len(provider.calls) == 1 and slept == []


def test_unexpected_exception_becomes_internal_error_not_a_crash():
    gw, provider, _, _ = make([RuntimeError("boom")])
    with pytest.raises(LLMError) as e:
        gw.generate(req())
    assert e.value.kind is ErrorKind.INTERNAL and len(provider.calls) == 1


def test_provider_block_flag_raises_blocked():
    gw, _, _, _ = make([RawReply(blocked=True)])
    with pytest.raises(LLMError) as e:
        gw.generate(req())
    assert e.value.kind is ErrorKind.BLOCKED


def test_empty_text_is_bad_output():
    gw, _, _, _ = make(["   ", "  "])
    with pytest.raises(LLMError) as e:
        gw.generate(req())
    assert e.value.kind is ErrorKind.BAD_OUTPUT


def test_every_error_kind_has_a_user_message_without_raw_detail():
    for kind in ErrorKind:
        err = LLMError(kind, "secret internal detail")
        assert err.user_message and "secret" not in err.user_message


# ---- tools ---------------------------------------------------------------------------

TOOLS = [ToolSpec("get_course_state", "read state"), ToolSpec("simulate_plan", "simulate")]


def test_tool_calls_are_returned_with_ids():
    gw, _, sink, _ = make([[ToolCall("get_course_state", {"course": "STAT"})]])
    res = gw.generate(req(role="agent", tools=TOOLS))
    assert res.tool_calls[0].name == "get_course_state"
    assert res.tool_calls[0].id.startswith("rwy_")  # made up locally, never sent to the provider
    assert sink.records[0].tool_calls == ("get_course_state",)


def test_unknown_tool_is_rejected_and_retried():
    gw, provider, _, _ = make(
        [[ToolCall("delete_everything", {})], [ToolCall("simulate_plan", {})]]
    )
    res = gw.generate(req(role="agent", tools=TOOLS))
    assert res.tool_calls[0].name == "simulate_plan" and len(provider.calls) == 2


def test_unknown_tool_twice_raises():
    gw, _, _, _ = make([[ToolCall("x", {})], [ToolCall("y", {})]])
    with pytest.raises(LLMError) as e:
        gw.generate(req(role="agent", tools=TOOLS))
    assert e.value.kind is ErrorKind.BAD_OUTPUT


def test_request_rejects_schema_together_with_tools_and_empty_requests():
    with pytest.raises(ValueError):
        req(schema=Answer, tools=TOOLS)
    with pytest.raises(ValueError):
        LLMRequest(task="t", role="extract", system="s")
    with pytest.raises(ValueError):
        req(role="nope")
    with pytest.raises(ValueError):
        req(tools=[ToolSpec("a", ""), ToolSpec("a", "")])
    with pytest.raises(ValueError):
        req(task="  ")


# ---- logging -------------------------------------------------------------------------


def test_call_record_has_sizes_and_hash_but_no_text():
    secret = "STUDENT SECRET GRADE 62.5"
    gw, _, sink, _ = make([{"word": "hi", "score": 1}])
    gw.generate(req(schema=Answer, untrusted=[UntrustedBlock("announcement", secret)]))
    rec = sink.records[0]
    assert rec.task == "t" and rec.schema == "Answer" and rec.model == "mock-model"
    assert rec.prompt_chars > len(secret) and len(rec.prompt_sha256) == 64
    assert secret not in json.dumps(asdict(rec))
    assert rec.attempts == 1 and rec.latency_ms >= 0 and rec.input_tokens > 0


def test_prompt_hash_is_stable_for_same_prompt_apart_from_boundary_noise():
    gw, _, sink, _ = make(["a", "b"])
    gw.generate(req())
    gw.generate(req())
    assert sink.records[0].prompt_sha256 == sink.records[1].prompt_sha256


def test_a_failing_sink_does_not_break_the_call():
    provider = MockProvider(["ok"])
    config = LLMConfig.from_env({"MODEL_PROVIDER": "mock"})

    def bad_sink(_):
        raise RuntimeError("disk full")

    gw = LLMGateway(config, provider, sinks=[bad_sink])
    assert gw.generate(req()).text == "ok"


def test_result_carries_the_call_record_and_usage():
    gw, _, sink, _ = make([RawReply(text="hi", usage=Usage(7, 3))])
    res = gw.generate(req())
    assert res.usage == Usage(7, 3) and res.call == sink.records[0]


# ---- embeddings ----------------------------------------------------------------------


def test_embeddings_are_deterministic_unit_vectors():
    gw, provider, sink, _ = make()
    a = gw.embed(["midterm moved", "grade needed"])
    b = gw.embed(["midterm moved"])
    assert a.vectors[0] == b.vectors[0]
    assert a.vectors[0] != a.vectors[1]
    assert len(a.vectors[0]) == 8
    assert abs(sum(x * x for x in a.vectors[0]) - 1.0) < 1e-9
    assert sink.records[0].kind == "embed" and provider.embed_calls[0] == [
        "midterm moved",
        "grade needed",
    ]


def test_embed_rejects_empty_input_and_mismatched_provider_output():
    gw, _, _, _ = make()
    with pytest.raises(ValueError):
        gw.embed([])

    class Short(MockProvider):
        def embed(self, **kw):
            raw = super().embed(**kw)
            return llm.RawEmbedding(vectors=raw.vectors[:1])

    config = LLMConfig.from_env({"MODEL_PROVIDER": "mock", "LLM_RETRY_DELAY_S": "0"})
    gw2 = LLMGateway(config, Short(), sinks=[])
    with pytest.raises(LLMError) as e:
        gw2.embed(["a", "b"])
    assert e.value.kind is ErrorKind.BAD_OUTPUT


# ---- process-wide gateway --------------------------------------------------------------


def test_get_gateway_needs_provider_and_set_gateway_overrides(monkeypatch):
    llm.set_gateway(None)
    monkeypatch.delenv("MODEL_PROVIDER", raising=False)
    with pytest.raises(LLMError):
        llm.get_gateway()
    monkeypatch.setenv("MODEL_PROVIDER", "mock")
    gw = llm.get_gateway()
    assert gw is llm.get_gateway() and gw.provider.name == "mock"
    llm.set_gateway(None)


def test_mock_provider_fails_loudly_when_unscripted():
    # Not an LLMError: a caller that handles model failures must not be able to hide it.
    gw, _, _, _ = make()
    with pytest.raises(llm.MockScriptExhausted, match="unscripted_task"):
        gw.generate(req(task="unscripted_task"))
