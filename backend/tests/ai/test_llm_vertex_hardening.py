"""Vertex provider details found by the audit, checked against the real SDK types."""

from __future__ import annotations

import pytest
from google.genai import errors, types
from pydantic import BaseModel

from app.ai import llm
from app.ai.llm import (
    ErrorKind,
    LLMConfig,
    LLMError,
    LLMGateway,
    LLMRequest,
    ToolCall,
    ToolResult,
    ToolSpec,
    Turn,
    VertexProvider,
)

SECRET = "STUDENT-SECRET-TEXT"


class FakeModels:
    def __init__(self, reply):
        self.reply = reply
        self.calls: list[dict] = []
        self.embed_calls: list[dict] = []

    def generate_content(self, *, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply

    def embed_content(self, *, model, contents, config):
        self.embed_calls.append({"model": model, "contents": contents, "config": config})
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


class FakeClient:
    def __init__(self, reply):
        self.models = FakeModels(reply)


def response(*parts, finish=types.FinishReason.STOP):
    return types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                content=types.Content(role="model", parts=list(parts)), finish_reason=finish
            )
        ],
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=3, candidates_token_count=2
        ),
    )


def gateway(reply, **cfg):
    client = FakeClient(reply)
    config = LLMConfig.from_env(
        {
            "MODEL_PROVIDER": "vertex",
            "GOOGLE_CLOUD_PROJECT": "p",
            "LLM_MODEL_EXTRACT": "m-extract",
            "LLM_MODEL_AGENT": "m-agent",
            "EMBED_MODEL": "m-embed",
            "LLM_RETRY_DELAY_S": "0",
            **cfg,
        }
    )
    return LLMGateway(
        config, VertexProvider("p", "l", client=client), sinks=[], sleep=lambda s: None
    ), client


def req(**kw):
    base = dict(task="t", role="agent", system="sys", instructions="do it")
    base.update(kw)
    return LLMRequest(**base)


TOOLS = [ToolSpec("get_confidence", "read")]


class Out(BaseModel):
    word: str


# ---- thought signatures (H1) ------------------------------


def test_thought_signature_is_captured_and_sent_back():
    call_part = types.Part(
        function_call=types.FunctionCall(name="get_confidence", args={"c": "STAT"}),
        thought_signature=b"SIG-123",
    )
    gw, client = gateway(response(call_part))
    first = gw.generate(req(tools=TOOLS))
    call = first.tool_calls[0]
    assert call.signature == b"SIG-123"

    client.models.reply = response(types.Part.from_text(text="done"))
    gw.generate(
        req(
            history=(
                Turn(role="model", tool_calls=(call,)),
                Turn(
                    role="user",
                    tool_results=(ToolResult(call.id, call.name, "0.75", untrusted=False),),
                ),
            )
        )
    )
    sent = client.models.calls[1]["contents"]
    assert sent[1].parts[0].thought_signature == b"SIG-123"


def test_a_call_without_a_signature_sends_none():
    gw, client = gateway(response(types.Part.from_text(text="x")))
    gw.generate(
        req(history=(Turn(role="model", tool_calls=(ToolCall("get_confidence", {}, "id1"),)),))
    )
    assert client.models.calls[0]["contents"][1].parts[0].thought_signature is None


# ---- call ids (M7) ----------------------------------------


def test_provider_ids_are_sent_on_the_call_and_the_response():
    gw, client = gateway(response(types.Part.from_text(text="ok")))
    call = ToolCall("get_confidence", {"c": "STAT"}, "prov-1")
    gw.generate(
        req(
            history=(
                Turn(role="model", tool_calls=(call,)),
                Turn(
                    role="user",
                    tool_results=(ToolResult("prov-1", "get_confidence", "0.7", untrusted=False),),
                ),
            )
        )
    )
    contents = client.models.calls[0]["contents"]
    assert contents[1].parts[0].function_call.id == "prov-1"
    assert contents[2].parts[0].function_response.id == "prov-1"


def test_locally_made_ids_are_never_sent_to_the_provider():
    gw, client = gateway(response(types.Part.from_text(text="ok")))
    local = f"{llm.LOCAL_ID_PREFIX}ab12cd34_0"
    gw.generate(
        req(
            history=(
                Turn(role="model", tool_calls=(ToolCall("get_confidence", {}, local),)),
                Turn(
                    role="user",
                    tool_results=(ToolResult(local, "get_confidence", "0.7", untrusted=False),),
                ),
            )
        )
    )
    contents = client.models.calls[0]["contents"]
    assert contents[1].parts[0].function_call.id is None
    assert contents[2].parts[0].function_response.id is None
    assert contents[2].parts[0].function_response.name == "get_confidence"


def test_local_ids_are_unique_across_turns():
    reply = response(types.Part(function_call=types.FunctionCall(name="get_confidence", args={})))
    gw, _ = gateway(reply)
    ids = {gw.generate(req(tools=TOOLS)).tool_calls[0].id for _ in range(5)}
    assert len(ids) == 5 and all(i.startswith(llm.LOCAL_ID_PREFIX) for i in ids)


# ---- finish reasons (M5) ----------------------------------

BLOCKED = {
    "SAFETY", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "RECITATION",
    "MODEL_ARMOR", "IMAGE_SAFETY", "IMAGE_PROHIBITED_CONTENT",
}  # fmt: skip
COMPLETE = {"STOP", "FINISH_REASON_UNSPECIFIED"}


@pytest.mark.parametrize("reason", list(types.FinishReason), ids=lambda r: r.name)
def test_only_stop_counts_as_a_finished_answer(reason):
    gw, client = gateway(response(types.Part.from_text(text="partial answer"), finish=reason))
    if reason.name in COMPLETE:
        assert gw.generate(req()).text == "partial answer"
    elif reason.name in BLOCKED:
        with pytest.raises(LLMError) as e:
            gw.generate(req())
        assert e.value.kind is ErrorKind.BLOCKED and len(client.models.calls) == 1  # no retry
    else:
        with pytest.raises(LLMError) as e:
            gw.generate(req())
        assert e.value.kind is ErrorKind.BAD_OUTPUT


def test_a_missing_finish_reason_is_accepted():
    resp = types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                content=types.Content(role="model", parts=[types.Part.from_text(text="hi")])
            )
        ]
    )
    gw, _ = gateway(resp)
    assert gw.generate(req()).text == "hi"


# ---- error mapping (M4, M6) -------------------------------


class TransportError(Exception):  # stands in for the SDK's network base class
    pass


class ReadError(TransportError):
    pass


class WriteError(TransportError):
    pass


class RemoteProtocolError(TransportError):
    pass


class ReadTimeout(Exception):
    pass


class WeirdSubclass(TransportError):  # matched through its base class name
    pass


@pytest.mark.parametrize(
    ("exc", "kind", "calls"),
    [
        (ReadError(SECRET), ErrorKind.UNAVAILABLE, 2),
        (WriteError(SECRET), ErrorKind.UNAVAILABLE, 2),
        (RemoteProtocolError(SECRET), ErrorKind.UNAVAILABLE, 2),
        (WeirdSubclass(SECRET), ErrorKind.UNAVAILABLE, 2),
        (ConnectionResetError(SECRET), ErrorKind.UNAVAILABLE, 2),
        (ReadTimeout(SECRET), ErrorKind.TIMEOUT, 2),
        (errors.ClientError(408, {"error": {"message": SECRET}}), ErrorKind.TIMEOUT, 2),
        (errors.ServerError(504, {"error": {"message": SECRET}}), ErrorKind.TIMEOUT, 2),
        (errors.ServerError(500, {"error": {"message": SECRET}}), ErrorKind.UNAVAILABLE, 2),
        (errors.ClientError(429, {"error": {"message": SECRET}}), ErrorKind.RATE_LIMITED, 2),
        (errors.ClientError(401, {"error": {"message": "no credentials"}}), ErrorKind.CONFIG, 1),
        (errors.ClientError(404, {"error": {"message": "model not found"}}), ErrorKind.CONFIG, 1),
        (errors.ClientError(409, {"error": {"message": "conflict"}}), ErrorKind.CONFIG, 1),
        (errors.ClientError(413, {"error": {"message": "too large"}}), ErrorKind.CONFIG, 1),
        (errors.ClientError(499, {"error": {"message": "closed"}}), ErrorKind.CONFIG, 1),
        (ValueError(SECRET), ErrorKind.INTERNAL, 1),
    ],
)
def test_errors_map_to_safe_kinds_and_retry_only_when_it_can_help(exc, kind, calls):
    gw, client = gateway(exc)
    with pytest.raises(LLMError) as e:
        gw.generate(req())
    assert e.value.kind is kind
    assert len(client.models.calls) == calls
    assert e.value.__cause__ is None  # the SDK exception is never chained


@pytest.mark.parametrize(
    "exc",
    [
        ReadError(SECRET),
        ReadTimeout(SECRET),
        ValueError(SECRET),
        errors.ServerError(500, {"error": {"message": SECRET}}),
        errors.ClientError(429, {"error": {"message": SECRET}}),
    ],
)
def test_sdk_exception_text_never_reaches_the_error(exc):
    gw, _ = gateway(exc)
    with pytest.raises(LLMError) as e:
        gw.generate(req())
    everything = f"{e.value!s} {e.value!r} {e.value.detail}"
    assert SECRET not in everything


def test_a_rejected_request_keeps_a_short_server_message_for_whoever_fixes_it():
    gw, _ = gateway(errors.ClientError(403, {"error": {"message": "Permission denied on model m"}}))
    with pytest.raises(LLMError) as e:
        gw.generate(req())
    assert "Permission denied on model m" in e.value.detail and len(e.value.detail) < 200
    assert "Permission" not in e.value.user_message


def test_missing_credentials_at_startup_become_a_config_error(monkeypatch):
    import google.genai

    class NoCredentials(Exception):
        pass

    def boom(**kwargs):
        raise NoCredentials("no ADC")

    monkeypatch.setattr(google.genai, "Client", boom)
    with pytest.raises(LLMError) as e:
        VertexProvider("p", "l")
    assert e.value.kind is ErrorKind.CONFIG


# ---- embeddings (L8) --------------------------------------


def _embeddings(*vectors):
    return types.EmbedContentResponse(
        embeddings=[types.ContentEmbedding(values=v) for v in vectors]
    )


def test_embeddings_use_retrieval_task_types():
    gw, client = gateway(_embeddings([0.1, 0.2]))
    gw.embed(["a"], purpose="document")
    gw.embed(["a"], purpose="query")
    kinds = [c["config"].task_type for c in client.models.embed_calls]
    assert kinds == ["RETRIEVAL_DOCUMENT", "RETRIEVAL_QUERY"]


def test_embeddings_apply_the_embed_timeout():
    gw, client = gateway(_embeddings([0.1]), LLM_TIMEOUT_S="12")
    gw.embed(["a"])
    assert client.models.embed_calls[0]["config"].http_options.timeout == 12000


def test_embedding_size_must_match_the_configured_dimensions():
    gw, _ = gateway(_embeddings([0.1, 0.2]), EMBED_DIMENSIONS="3")
    with pytest.raises(LLMError) as e:
        gw.embed(["a"])
    assert e.value.kind is ErrorKind.BAD_OUTPUT


def test_an_empty_embedding_is_rejected():
    gw, _ = gateway(_embeddings([]))
    with pytest.raises(LLMError) as e:
        gw.embed(["a"])
    assert e.value.kind is ErrorKind.BAD_OUTPUT


# ---- request details --------------------------------------


def test_per_request_timeout_and_token_limit_reach_the_sdk():
    gw, client = gateway(response(types.Part.from_text(text='{"word": "x"}')))
    gw.generate(req(schema=Out, timeout_s=4, max_output_tokens=99))
    cfg = client.models.calls[0]["config"]
    assert cfg.http_options.timeout == 4000 and cfg.max_output_tokens == 99


def test_empty_tool_mode_reply_is_bad_output():
    resp = types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                content=types.Content(role="model", parts=[]), finish_reason=types.FinishReason.STOP
            )
        ]
    )
    gw, _ = gateway(resp)
    with pytest.raises(LLMError) as e:
        gw.generate(req(tools=TOOLS))
    assert e.value.kind is ErrorKind.BAD_OUTPUT


def test_function_response_part_follows_the_user_role():
    gw, client = gateway(response(types.Part.from_text(text="ok")))
    gw.generate(
        req(
            history=(
                Turn(role="model", tool_calls=(ToolCall("get_confidence", {}, "i"),)),
                Turn(
                    role="user",
                    tool_results=(ToolResult("i", "get_confidence", "0.7", untrusted=False),),
                ),
            )
        )
    )
    assert [c.role for c in client.models.calls[0]["contents"]] == ["user", "model", "user"]
