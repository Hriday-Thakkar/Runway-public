"""The Vertex provider, checked against the real SDK types with a fake client.

No network and no credentials: the client is replaced, so this verifies how requests are built
and how responses and errors are mapped. A live check is `scripts/smoke_llm.py` (run by a person).
"""

from __future__ import annotations

import pytest
from google.genai import errors, types
from pydantic import BaseModel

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
from app.ai.untrusted import UntrustedBlock


class Out(BaseModel):
    word: str


# Stand-ins for the SDK's network exceptions (it uses httpx2): the mapping works on type names.
class ReadTimeout(Exception):
    pass


class ConnectError(Exception):
    pass


class DefaultCredentialsError(Exception):
    pass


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


def response(*parts, finish=types.FinishReason.STOP, prompt=11, out=5):
    return types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                content=types.Content(role="model", parts=list(parts)), finish_reason=finish
            )
        ],
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=prompt, candidates_token_count=out, thoughts_token_count=2
        ),
    )


def gateway(reply, **cfg):
    client = FakeClient(reply)
    provider = VertexProvider("proj", "us-central1", client=client)
    config = LLMConfig.from_env(
        {
            "MODEL_PROVIDER": "vertex",
            "GOOGLE_CLOUD_PROJECT": "proj",
            "LLM_MODEL_EXTRACT": "model-extract",
            "LLM_MODEL_AGENT": "model-agent",
            "EMBED_MODEL": "model-embed",
            "LLM_RETRY_DELAY_S": "0",
            **cfg,
        }
    )
    return LLMGateway(config, provider, sinks=[], sleep=lambda s: None), client


def req(**kw):
    base = dict(task="t", role="extract", system="sys", instructions="do it")
    base.update(kw)
    return LLMRequest(**base)


def test_structured_request_is_built_with_schema_system_prompt_and_timeout():
    gw, client = gateway(response(types.Part.from_text(text='{"word": "hi"}')))
    res = gw.generate(
        req(
            schema=Out,
            untrusted=[UntrustedBlock("announcement", "text")],
            temperature=0.0,
            max_output_tokens=256,
        )
    )
    assert res.parsed == Out(word="hi")
    assert res.usage.input_tokens == 11 and res.usage.output_tokens == 7  # 5 answer + 2 thinking
    call = client.models.calls[0]
    cfg = call["config"]
    assert call["model"] == "model-extract"  # from configuration, by role
    assert cfg.response_mime_type == "application/json"
    assert cfg.response_json_schema["properties"]["word"]["type"] == "string"
    assert "Security rules" in cfg.system_instruction and cfg.system_instruction.startswith("sys")
    assert cfg.max_output_tokens == 256 and cfg.temperature == 0.0
    assert (
        cfg.http_options.timeout == 120000
    )  # the default: gemini-3.8-flash takes about 20 s a call
    assert cfg.http_options.retry_options.attempts == 1  # the gateway owns retrying
    text = call["contents"][0].parts[0].text
    assert "<untrusted" in text and call["contents"][0].role == "user"


def test_agent_role_uses_agent_model_and_tools_disable_auto_calling():
    reply = response(
        types.Part(function_call=types.FunctionCall(name="get_confidence", args={"course": "STAT"}))
    )
    gw, client = gateway(reply)
    tools = [
        ToolSpec(
            "get_confidence",
            "read",
            {"type": "object", "properties": {"course": {"type": "string"}}},
        )
    ]
    res = gw.generate(req(role="agent", tools=tools))
    cfg = client.models.calls[0]["config"]
    assert client.models.calls[0]["model"] == "model-agent"
    assert cfg.tools[0].function_declarations[0].name == "get_confidence"
    assert cfg.automatic_function_calling.disable is True
    assert res.tool_calls[0].name == "get_confidence" and res.tool_calls[0].args == {
        "course": "STAT"
    }
    assert res.tool_calls[0].id.startswith("rwy_")  # a local id: the provider gave none


def test_history_with_tool_call_and_result_is_sent_in_gemini_roles():
    gw, client = gateway(response(types.Part.from_text(text="done")))
    history = (
        Turn(role="model", tool_calls=(ToolCall("get_confidence", {"course": "STAT"}, "c1"),)),
        Turn(
            role="user",
            tool_results=(ToolResult("c1", "get_confidence", "0.75", untrusted=False),),
        ),
    )
    gw.generate(req(role="agent", history=history))
    contents = client.models.calls[0]["contents"]
    assert [c.role for c in contents] == ["user", "model", "user"]
    assert contents[1].parts[0].function_call.name == "get_confidence"
    assert contents[2].parts[0].function_response.response == {"result": "0.75"}


def test_thought_parts_are_ignored():
    thought = types.Part(text="private reasoning", thought=True)
    gw, _ = gateway(response(thought, types.Part.from_text(text="answer")))
    assert gw.generate(req()).text == "answer"


@pytest.mark.parametrize(
    "reason", [types.FinishReason.SAFETY, types.FinishReason.PROHIBITED_CONTENT]
)
def test_safety_finish_reasons_become_blocked(reason):
    gw, _ = gateway(response(types.Part.from_text(text="partial"), finish=reason))
    with pytest.raises(LLMError) as e:
        gw.generate(req())
    assert e.value.kind is ErrorKind.BLOCKED


def test_prompt_feedback_block_becomes_blocked():
    resp = types.GenerateContentResponse(
        candidates=[],
        prompt_feedback=types.GenerateContentResponsePromptFeedback(
            block_reason=types.BlockedReason.SAFETY
        ),
    )
    gw, _ = gateway(resp)
    with pytest.raises(LLMError) as e:
        gw.generate(req())
    assert e.value.kind is ErrorKind.BLOCKED


def test_truncated_output_is_never_treated_as_complete():
    gw, client = gateway(
        response(types.Part.from_text(text='{"word": "h'), finish=types.FinishReason.MAX_TOKENS)
    )
    with pytest.raises(LLMError) as e:
        gw.generate(req(schema=Out))
    assert e.value.kind is ErrorKind.BAD_OUTPUT
    assert len(client.models.calls) == 2  # retried once


def test_no_candidates_is_bad_output():
    gw, _ = gateway(types.GenerateContentResponse(candidates=[]))
    with pytest.raises(LLMError) as e:
        gw.generate(req())
    assert e.value.kind is ErrorKind.BAD_OUTPUT


@pytest.mark.parametrize(
    ("exc", "kind", "retried"),
    [
        (errors.ClientError(429, {"error": {"message": "quota"}}), ErrorKind.RATE_LIMITED, True),
        (errors.ServerError(503, {"error": {"message": "down"}}), ErrorKind.UNAVAILABLE, True),
        (errors.ServerError(504, {"error": {"message": "slow"}}), ErrorKind.TIMEOUT, True),
        (errors.ClientError(403, {"error": {"message": "no permission"}}), ErrorKind.CONFIG, False),
        (errors.ClientError(400, {"error": {"message": "bad request"}}), ErrorKind.CONFIG, False),
        (ReadTimeout("slow"), ErrorKind.TIMEOUT, True),
        (ConnectError("no route"), ErrorKind.UNAVAILABLE, True),
        (DefaultCredentialsError("no ADC"), ErrorKind.CONFIG, False),
        (TimeoutError("t"), ErrorKind.TIMEOUT, True),
        (ValueError("our bug"), ErrorKind.INTERNAL, False),
    ],
)
def test_sdk_and_network_errors_map_to_safe_kinds(exc, kind, retried):
    gw, client = gateway(exc)
    with pytest.raises(LLMError) as e:
        gw.generate(req())
    assert e.value.kind is kind
    assert len(client.models.calls) == (2 if retried else 1)
    assert type(exc).__name__ not in e.value.user_message  # nothing raw reaches users


def test_embeddings_request_and_mapping():
    resp = types.EmbedContentResponse(
        embeddings=[
            types.ContentEmbedding(values=[0.1, 0.2]),
            types.ContentEmbedding(values=[0.3, 0.4]),
        ]
    )
    gw, client = gateway(resp, EMBED_DIMENSIONS="2")
    out = gw.embed(["a", "b"])
    assert out.vectors == [[0.1, 0.2], [0.3, 0.4]]
    call = client.models.embed_calls[0]
    assert call["model"] == "model-embed" and call["contents"] == ["a", "b"]
    assert call["config"].output_dimensionality == 2


def test_embedding_count_mismatch_is_bad_output():
    resp = types.EmbedContentResponse(embeddings=[types.ContentEmbedding(values=[0.1])])
    gw, _ = gateway(resp)
    with pytest.raises(LLMError) as e:
        gw.embed(["a", "b"])
    assert e.value.kind is ErrorKind.BAD_OUTPUT
