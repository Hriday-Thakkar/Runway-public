"""The one door to the model.

Rules this module enforces (see CLAUDE.md):

1. It is the only module that imports a model SDK. Everything else calls `LLMGateway`.
2. Model names come from configuration (environment), never from code.
3. Third-party text enters a prompt only as `UntrustedBlock` (see `untrusted.py`).
4. Every call is logged as a `CallRecord` (sizes and a hash, not the text itself).
5. Failures raise `LLMError` with a message that is safe to show. A call is retried once
   for timeouts, outages, rate limits and unusable output; nothing else is retried.
6. The browser never touches this module. Credentials stay on the server.

Typical use:

    gateway = get_gateway()
    result = gateway.generate(LLMRequest(
        task="announcement_extract", role="extract",
        system="You extract schedule changes.",
        instructions="Return the changes found in the announcement.",
        untrusted=[UntrustedBlock("announcement", body, source="Prof. Lee, STAT 301")],
        schema=AnnouncementExtraction,
    ))
    result.parsed  # an AnnouncementExtraction, already validated
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import secrets
import threading
import time
import traceback
import uuid
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ValidationError

from app.ai.untrusted import (
    UNTRUSTED_PREAMBLE,
    UntrustedBlock,
    render_untrusted_blocks,
    wrap_untrusted,
)

log = logging.getLogger("runway.llm")

Role = Literal["extract", "agent", "chat", "syllabus"]
ROLES: tuple[Role, ...] = ("extract", "agent", "chat", "syllabus")
MAX_ATTEMPTS = 2  # one call plus one retry
LOCAL_ID_PREFIX = "rwy_"  # tool-call ids made up by the gateway; never sent to the provider

# --------------------------------------------------------------------------------------
# Errors
# --------------------------------------------------------------------------------------


class ErrorKind(StrEnum):
    TIMEOUT = "timeout"
    UNAVAILABLE = "unavailable"
    RATE_LIMITED = "rate_limited"
    BAD_OUTPUT = "bad_output"  # empty, not valid JSON, failed the schema, or unknown tool
    BLOCKED = "blocked"  # the provider refused or filtered the request
    CONFIG = "config"  # missing or wrong settings, or a rejected request (4xx)
    INTERNAL = "internal"  # a bug on our side


_RETRYABLE = {
    ErrorKind.TIMEOUT,
    ErrorKind.UNAVAILABLE,
    ErrorKind.RATE_LIMITED,
    ErrorKind.BAD_OUTPUT,
}

_USER_MESSAGES: dict[ErrorKind, str] = {
    ErrorKind.TIMEOUT: "Runway's AI took too long to answer. Your plan and dashboard still work.",
    ErrorKind.UNAVAILABLE: (
        "Runway's AI is unavailable right now. Your plan and dashboard still work."
    ),
    ErrorKind.RATE_LIMITED: "Runway's AI is busy. Try again in a minute.",
    ErrorKind.BAD_OUTPUT: "Runway's AI gave an answer it couldn't use, so nothing was changed.",
    ErrorKind.BLOCKED: "Runway's AI couldn't help with that request.",
    ErrorKind.CONFIG: "Runway's AI isn't set up correctly. Nothing was changed.",
    ErrorKind.INTERNAL: "Something went wrong on our side. Nothing was changed.",
}


class LLMError(Exception):
    """A model call failed. `user_message` is safe to show; `detail` is for logs only."""

    def __init__(
        self,
        kind: ErrorKind,
        detail: str = "",
        *,
        call_id: str | None = None,
        cause: BaseException | None = None,
    ) -> None:
        self.detail = detail[:300]
        super().__init__(f"{kind.value}: {self.detail}" if self.detail else kind.value)
        self.kind = kind
        self.call_id = call_id
        if cause is not None:
            self.__cause__ = cause

    @property
    def retryable(self) -> bool:
        return self.kind in _RETRYABLE

    @property
    def user_message(self) -> str:
        return _USER_MESSAGES[self.kind]


# --------------------------------------------------------------------------------------
# Request and result types
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ToolSpec:
    """A function the model may ask to call. `parameters` is a JSON Schema object."""

    name: str
    description: str
    parameters: Mapping[str, Any] = field(
        default_factory=lambda: {"type": "object", "properties": {}}
    )


@dataclass(frozen=True)
class ToolCall:
    """A function call the model made. `signature` is the provider's opaque "thought signature";
    it must be sent back unchanged with the call in later turns (newer models require it).
    Ids that start with `rwy_` were made up locally and are never sent to the provider."""

    name: str
    args: Mapping[str, Any]
    id: str = ""
    signature: bytes | None = None


@dataclass(frozen=True)
class ToolResult:
    """The result of a tool call, sent back to the model.

    `untrusted` defaults to True: course state, assessment names, file names, calendar titles
    and retrieved chunks are all third-party text, so the content is sanitised and wrapped.
    Pass `untrusted=False` only for values our own code computed (numbers, ids).
    """

    call_id: str
    name: str
    content: str
    untrusted: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.content, str):
            raise TypeError("ToolResult.content must be a str")
        if not isinstance(self.call_id, str) or not isinstance(self.name, str):
            raise TypeError("ToolResult.call_id and name must be str")


@dataclass(frozen=True)
class Turn:
    """One earlier turn of a conversation. Text in a `user` turn is third-party (a student's chat
    message) and is wrapped unless `untrusted=False`. Text in `model` turns is never wrapped."""

    role: Literal["user", "model"]
    text: str | None = None
    tool_calls: tuple[ToolCall, ...] = ()
    tool_results: tuple[ToolResult, ...] = ()
    untrusted: bool = True

    def __post_init__(self) -> None:
        if self.text is not None and not isinstance(self.text, str):
            raise TypeError("Turn.text must be a str or None")


@dataclass(frozen=True)
class LLMRequest:
    """One model call.

    `system` and `instructions` are trusted text written in our code. Everything from outside
    goes in `untrusted`. For an agent loop, pass earlier model and tool turns in `history`.
    Use either `schema` (structured output) or `tools`, not both.
    """

    task: str
    role: Role
    system: str
    instructions: str = ""
    untrusted: Sequence[UntrustedBlock] = ()
    history: Sequence[Turn] = ()
    schema: type[BaseModel] | None = None
    tools: Sequence[ToolSpec] = ()
    temperature: float = 0.0
    max_output_tokens: int | None = None
    timeout_s: float | None = None

    def __post_init__(self) -> None:
        if not all(isinstance(v, str) for v in (self.task, self.system, self.instructions)):
            raise TypeError("LLMRequest.task, system and instructions must be str")
        if not self.task.strip():
            raise ValueError("LLMRequest.task is required (it names the call in logs)")
        if self.role not in ROLES:
            raise ValueError(f"LLMRequest.role must be one of {ROLES}")
        if self.schema is not None and self.tools:
            raise ValueError("Use either schema or tools in one request, not both")
        if not (self.instructions.strip() or self.untrusted or self.history):
            raise ValueError("LLMRequest needs instructions, untrusted blocks or history")
        names = [t.name for t in self.tools]
        if len(names) != len(set(names)):
            raise ValueError("Tool names must be unique")
        if not all(isinstance(b, UntrustedBlock) for b in self.untrusted):
            raise TypeError("LLMRequest.untrusted must contain only UntrustedBlock items")
        if not all(isinstance(t, Turn) for t in self.history):
            raise TypeError("LLMRequest.history must contain only Turn items")
        if not (isinstance(self.temperature, (int, float)) and 0 <= self.temperature <= 2):
            raise ValueError("LLMRequest.temperature must be between 0 and 2")
        if self.timeout_s is not None and not (
            math.isfinite(self.timeout_s) and self.timeout_s > 0
        ):
            raise ValueError("LLMRequest.timeout_s must be a positive number or None")
        if self.max_output_tokens is not None and self.max_output_tokens <= 0:
            raise ValueError("LLMRequest.max_output_tokens must be positive or None")


@dataclass(frozen=True)
class RenderedPrompt:
    system: str
    turns: tuple[Turn, ...]

    def fingerprint(self) -> str:
        payload = json.dumps(
            {"s": self.system, "t": [asdict(t) for t in self.turns]}, sort_keys=True, default=str
        )
        return hashlib.sha256(payload.encode()).hexdigest()

    def char_count(self) -> int:
        n = len(self.system)
        for t in self.turns:
            n += len(t.text or "") + sum(len(r.content) for r in t.tool_results)
            n += sum(len(json.dumps(dict(c.args), default=str)) for c in t.tool_calls)
        return n


def render_prompt(req: LLMRequest, boundary: str | None = None) -> RenderedPrompt:
    """Build the final prompt. The only way third-party text gets in is through
    `req.untrusted` and untrusted tool results, both wrapped here."""
    system = f"{req.system.strip()}\n\n{UNTRUSTED_PREAMBLE}"
    first_parts = [req.instructions.strip(), render_untrusted_blocks(req.untrusted, boundary)]
    first = "\n\n".join(p for p in first_parts if p)
    turns: list[Turn] = [Turn(role="user", text=first)] if first else []
    for t in req.history:
        if t.role == "user" and t.text and t.untrusted:
            t = replace(t, text=wrap_untrusted("chat_message", t.text, boundary=boundary))
        if t.tool_results:
            safe = tuple(
                replace(
                    r,
                    content=wrap_untrusted(f"tool_{r.name}", r.content, boundary=boundary),
                    untrusted=False,
                )
                if r.untrusted
                else r
                for r in t.tool_results
            )
            turns.append(replace(t, tool_results=safe))
        else:
            turns.append(t)
    return RenderedPrompt(system=system, turns=tuple(turns))


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True)
class CallRecord:
    """What we log about a call. No prompt or response text: only sizes and a hash, so logs
    never hold student data."""

    call_id: str
    task: str
    kind: Literal["generate", "embed"]
    provider: str
    model: str
    started_at: str
    latency_ms: int
    attempts: int
    status: Literal["ok", "error"]
    error_kind: str | None
    input_tokens: int
    output_tokens: int
    prompt_chars: int
    prompt_sha256: str
    response_chars: int
    schema: str | None
    tool_calls: tuple[str, ...]


@dataclass(frozen=True)
class LLMResult:
    text: str | None
    parsed: BaseModel | None
    tool_calls: tuple[ToolCall, ...]
    usage: Usage
    call: CallRecord


@dataclass(frozen=True)
class EmbedResult:
    vectors: list[list[float]]
    usage: Usage
    call: CallRecord


@dataclass(frozen=True)
class RawReply:
    """What a provider returns before the gateway validates it."""

    text: str | None = None
    tool_calls: tuple[ToolCall, ...] = ()
    usage: Usage = Usage()
    blocked: bool = False


@dataclass(frozen=True)
class RawEmbedding:
    vectors: list[list[float]]
    usage: Usage = Usage()


class Provider(Protocol):
    name: str

    def generate(
        self, *, model: str, prompt: RenderedPrompt, request: LLMRequest, timeout_s: float
    ) -> RawReply: ...

    def embed(
        self,
        *,
        model: str,
        texts: Sequence[str],
        timeout_s: float,
        dimensions: int | None,
        purpose: str = "document",
    ) -> RawEmbedding: ...


CallSink = Callable[[CallRecord], None]


def logging_sink(record: CallRecord) -> None:
    """Default sink: one JSON line per call on the `runway.llm` logger."""
    level = logging.INFO if record.status == "ok" else logging.WARNING
    log.log(level, json.dumps(asdict(record), default=str))


class InMemorySink:
    """Collects records; used by tests and by the admin trace later."""

    def __init__(self) -> None:
        self.records: list[CallRecord] = []

    def __call__(self, record: CallRecord) -> None:
        self.records.append(record)


# --------------------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class LLMConfig:
    provider: Literal["mock", "vertex"]
    models: Mapping[str, str]
    embed_model: str | None = None
    project: str | None = None
    location: str = "us-central1"
    timeout_s: float = 30.0
    retry_delay_s: float = 1.0
    embed_dimensions: int | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> LLMConfig:
        """Read settings. `MODEL_PROVIDER` must be set explicitly: `mock` (tests, CI, local
        work without credentials) or `vertex` (Gemini on Vertex AI)."""
        e = os.environ if env is None else env
        provider = e.get("MODEL_PROVIDER", "").strip().lower()
        if provider not in ("mock", "vertex"):
            raise LLMError(ErrorKind.CONFIG, "MODEL_PROVIDER must be set to 'mock' or 'vertex'")
        try:
            timeout_s = float(e.get("LLM_TIMEOUT_S", "120"))  # gemini-3.8-flash takes ~20 s a call
            retry_delay_s = float(e.get("LLM_RETRY_DELAY_S", "1"))
            dims_raw = e.get("EMBED_DIMENSIONS", "").strip()
            dims = int(dims_raw) if dims_raw else None
        except ValueError as exc:
            raise LLMError(
                ErrorKind.CONFIG,
                "LLM_TIMEOUT_S, LLM_RETRY_DELAY_S or EMBED_DIMENSIONS is not a number",
            ) from exc
        if not (math.isfinite(timeout_s) and math.isfinite(retry_delay_s)):
            raise LLMError(ErrorKind.CONFIG, "timeout or retry delay is not a finite number")
        if timeout_s <= 0 or retry_delay_s < 0 or (dims is not None and dims <= 0):
            raise LLMError(ErrorKind.CONFIG, "timeout, retry delay or dimensions out of range")

        if provider == "mock":
            return cls(
                provider="mock",
                models={r: e.get(f"LLM_MODEL_{r.upper()}", "mock-model") for r in ROLES},
                embed_model=e.get("EMBED_MODEL", "mock-embed"),
                timeout_s=timeout_s,
                retry_delay_s=retry_delay_s,
                embed_dimensions=dims,
            )

        missing = [
            v
            for v in ("LLM_MODEL_EXTRACT", "LLM_MODEL_AGENT", "EMBED_MODEL", "GOOGLE_CLOUD_PROJECT")
            if not e.get(v, "").strip()
        ]
        if missing:
            raise LLMError(ErrorKind.CONFIG, f"missing settings: {', '.join(missing)}")
        agent = e["LLM_MODEL_AGENT"].strip()
        return cls(
            provider="vertex",
            models={
                "extract": e["LLM_MODEL_EXTRACT"].strip(),
                "agent": agent,
                "chat": e.get("LLM_MODEL_CHAT", "").strip() or agent,
                # A syllabus is read once per class when its text changes, so a slower, stronger
                # model fits; it defaults to the extract model (measured: eval/syllabus/RESULTS.md).
                "syllabus": e.get("LLM_MODEL_SYLLABUS", "").strip()
                or e["LLM_MODEL_EXTRACT"].strip(),
            },
            embed_model=e["EMBED_MODEL"].strip(),
            project=e["GOOGLE_CLOUD_PROJECT"].strip(),
            location=e.get("GOOGLE_CLOUD_LOCATION", "").strip() or "us-central1",
            timeout_s=timeout_s,
            retry_delay_s=retry_delay_s,
            embed_dimensions=dims,
        )


# --------------------------------------------------------------------------------------
# Gateway
# --------------------------------------------------------------------------------------

_FENCE = re.compile(r"^\s*```(?:json)?\s*\n(.*?)\n\s*```\s*$", re.DOTALL)


def _strip_fence(text: str) -> str:
    m = _FENCE.match(text)
    return m.group(1) if m else text.strip()


class LLMGateway:
    def __init__(
        self,
        config: LLMConfig,
        provider: Provider,
        *,
        sinks: Sequence[CallSink] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.config = config
        self.provider = provider
        self._sinks: list[CallSink] = [logging_sink] if sinks is None else list(sinks)
        self._sleep = sleep
        self._clock = clock  # measures latency only; tests pass a fixed one

    def add_sink(self, sink: CallSink) -> None:
        self._sinks.append(sink)

    # -- public API --------------------------------------------------------------------

    def generate(self, req: LLMRequest) -> LLMResult:
        model = self.config.models[req.role]
        try:
            prompt = render_prompt(req)
            # The hash must be the same for the same request, so use a fixed boundary for it.
            prompt_sha256 = render_prompt(req, boundary="0" * 16).fingerprint()
        except Exception as exc:  # validated inputs should never get here; never crash a caller
            raise LLMError(
                ErrorKind.INTERNAL, f"could not build the prompt: {type(exc).__name__}"
            ) from None
        timeout_s = req.timeout_s if req.timeout_s is not None else self.config.timeout_s

        def attempt() -> LLMResult:
            raw = self.provider.generate(
                model=model, prompt=prompt, request=req, timeout_s=timeout_s
            )
            return self._finish(req, raw)

        def record_for(*, call_id, started, t0, attempts, error, res):  # noqa: ANN001
            return CallRecord(
                call_id=call_id,
                task=req.task,
                kind="generate",
                provider=self.provider.name,
                model=model,
                started_at=started,
                latency_ms=int((self._clock() - t0) * 1000),
                attempts=attempts,
                status="error" if error else "ok",
                error_kind=error.kind.value if error else None,
                input_tokens=res.usage.input_tokens if res else 0,
                output_tokens=res.usage.output_tokens if res else 0,
                prompt_chars=prompt.char_count(),
                prompt_sha256=prompt_sha256,
                response_chars=len(res.text or "") if res else 0,
                schema=req.schema.__name__ if req.schema else None,
                tool_calls=tuple(c.name for c in res.tool_calls) if res else (),
            )

        return self._run(attempt, record_for)

    def embed(
        self,
        texts: Sequence[str],
        *,
        task: str = "embed",
        purpose: Literal["document", "query"] = "document",
    ) -> EmbedResult:
        """Embed texts for retrieval. Use purpose="document" for chunks you store and
        purpose="query" for the question you search with."""
        if isinstance(texts, str):
            raise TypeError("embed() takes a list of texts, not a single str")
        if not texts:
            raise ValueError("embed() needs at least one text")
        if not all(isinstance(t, str) for t in texts):
            raise TypeError("embed() texts must all be str")
        if purpose not in ("document", "query"):
            raise ValueError("embed() purpose must be 'document' or 'query'")
        model = self.config.embed_model
        if not model:
            raise LLMError(ErrorKind.CONFIG, "EMBED_MODEL is not set")
        fingerprint = hashlib.sha256("\x00".join(texts).encode()).hexdigest()
        chars = sum(len(t) for t in texts)

        def attempt() -> EmbedResult:
            raw = self.provider.embed(
                model=model,
                texts=texts,
                timeout_s=self.config.timeout_s,
                dimensions=self.config.embed_dimensions,
                purpose=purpose,
            )
            dims = self.config.embed_dimensions
            if (
                len(raw.vectors) != len(texts)
                or any(not v for v in raw.vectors)
                or (dims is not None and any(len(v) != dims for v in raw.vectors))
            ):
                raise LLMError(ErrorKind.BAD_OUTPUT, "embedding count or size mismatch")
            return EmbedResult(vectors=raw.vectors, usage=raw.usage, call=_PLACEHOLDER)

        def record_for(*, call_id, started, t0, attempts, error, res):  # noqa: ANN001
            return CallRecord(
                call_id=call_id,
                task=task,
                kind="embed",
                provider=self.provider.name,
                model=model,
                started_at=started,
                latency_ms=int((self._clock() - t0) * 1000),
                attempts=attempts,
                status="error" if error else "ok",
                error_kind=error.kind.value if error else None,
                input_tokens=res.usage.input_tokens if res else 0,
                output_tokens=0,
                prompt_chars=chars,
                prompt_sha256=fingerprint,
                response_chars=0,
                schema=None,
                tool_calls=(),
            )

        return self._run(attempt, record_for)

    # -- internals ---------------------------------------------------------------------

    def _run(self, attempt: Callable[[], Any], record_for: Callable[..., CallRecord]) -> Any:
        call_id = uuid.uuid4().hex[:12]
        started = datetime.now(UTC).isoformat()
        t0 = self._clock()
        attempts = 0
        while True:
            attempts += 1
            try:
                res = attempt()
            except LLMError as exc:
                err = exc
            except MockScriptExhausted:
                raise  # a test asked for a reply nobody scripted: surface it, do not hide it
            except Exception as exc:  # a bug or an SDK error we did not map: never crash the caller
                # Record only the type and the stack frames. The message may contain prompt or
                # response text, so it is neither logged nor chained.
                frames = "".join(traceback.format_tb(exc.__traceback__)[-3:])
                log.error("unexpected %s in model call\n%s", type(exc).__name__, frames)
                err = LLMError(ErrorKind.INTERNAL, type(exc).__name__)
            else:
                rec = record_for(
                    call_id=call_id, started=started, t0=t0, attempts=attempts, error=None, res=res
                )
                self._emit(rec)
                return replace(res, call=rec)
            if err.retryable and attempts < MAX_ATTEMPTS:
                self._sleep(self.config.retry_delay_s)
                continue
            err.call_id = call_id
            rec = record_for(
                call_id=call_id, started=started, t0=t0, attempts=attempts, error=err, res=None
            )
            self._emit(rec)
            raise err

    def _emit(self, record: CallRecord) -> None:
        for sink in self._sinks:
            try:
                sink(record)
            except Exception:  # logging must never break a call
                log.exception("call sink failed")

    @staticmethod
    def _finish(req: LLMRequest, raw: RawReply) -> LLMResult:
        if raw.blocked:
            raise LLMError(ErrorKind.BLOCKED, "provider blocked the request or response")
        text = raw.text.strip() if raw.text else None
        parsed: BaseModel | None = None
        if req.schema is not None:
            if not text:
                raise LLMError(ErrorKind.BAD_OUTPUT, "empty response for structured output")
            try:
                parsed = req.schema.model_validate_json(_strip_fence(text))
            except (ValidationError, ValueError):
                # `from None`: pydantic's error carries the model output (may hold student text).
                raise LLMError(
                    ErrorKind.BAD_OUTPUT, f"response failed {req.schema.__name__}"
                ) from None
        elif req.tools:
            allowed = {t.name for t in req.tools}
            unknown = [c.name for c in raw.tool_calls if c.name not in allowed]
            if unknown:
                raise LLMError(
                    ErrorKind.BAD_OUTPUT, f"model called an unknown tool: {unknown[0][:60]}"
                )
            if not text and not raw.tool_calls:
                raise LLMError(ErrorKind.BAD_OUTPUT, "empty response")
        elif not text:
            raise LLMError(ErrorKind.BAD_OUTPUT, "empty response")
        # Calls the provider did not give an id get a local one, unique across turns. It is never
        # sent back to the provider (see `LOCAL_ID_PREFIX`).
        calls = tuple(
            c if c.id else replace(c, id=f"{LOCAL_ID_PREFIX}{secrets.token_hex(4)}_{i}")
            for i, c in enumerate(raw.tool_calls)
        )
        return LLMResult(
            text=text, parsed=parsed, tool_calls=calls, usage=raw.usage, call=_PLACEHOLDER
        )


_PLACEHOLDER = CallRecord(
    call_id="", task="", kind="generate", provider="", model="", started_at="", latency_ms=0,
    attempts=0, status="ok", error_kind=None, input_tokens=0, output_tokens=0, prompt_chars=0,
    prompt_sha256="", response_chars=0, schema=None, tool_calls=(),
)  # fmt: skip


# --------------------------------------------------------------------------------------
# Mock provider (tests, CI, local work without credentials)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class MockCall:
    model: str
    prompt: RenderedPrompt
    request: LLMRequest
    timeout_s: float = 0.0


MockStep = (
    str
    | BaseModel
    | Mapping[str, Any]
    | list[Any]
    | Sequence[ToolCall]
    | RawReply
    | BaseException
    | Callable[[MockCall], Any]
)


class MockScriptExhausted(AssertionError):
    """A test made a model call that its script did not cover. It is never turned into an
    `LLMError`, so it cannot be hidden by a caller that handles model failures."""


class MockProvider:
    """Replies from a script, in order. A step may be text, a pydantic object or dict (sent as
    JSON), a list of `ToolCall`, a `RawReply`, an exception to raise (use it to test failures),
    or a function of the call. Running out of steps raises `MockScriptExhausted`, so tests never
    pass by accident on a call they did not expect, unless a `default` responder was given (the
    mock built from `MODEL_PROVIDER=mock` has one, so the app runs without a model).
    """

    name = "mock"

    def __init__(
        self,
        script: Sequence[MockStep] = (),
        *,
        embed_dimensions: int = 8,
        default: Callable[[MockCall], Any] | None = None,
    ) -> None:
        self._queue: deque[MockStep] = deque(script)
        self._default = default
        self.calls: list[MockCall] = []
        self.embed_calls: list[list[str]] = []
        self.embed_purposes: list[str] = []
        self.embed_timeouts: list[float] = []
        self._dims = embed_dimensions

    def push(self, *steps: MockStep) -> MockProvider:
        self._queue.extend(steps)
        return self

    def generate(
        self, *, model: str, prompt: RenderedPrompt, request: LLMRequest, timeout_s: float
    ) -> RawReply:
        call = MockCall(model=model, prompt=prompt, request=request, timeout_s=timeout_s)
        self.calls.append(call)
        if not self._queue:
            if self._default is None:
                raise MockScriptExhausted(
                    f"MockProvider: no scripted reply left for task '{request.task}'"
                )
            return self._to_reply(self._default(call))
        step = self._queue.popleft()
        if isinstance(step, BaseException):
            raise step
        if callable(step) and not isinstance(step, BaseModel):
            step = step(call)
            if isinstance(step, BaseException):
                raise step
        return self._to_reply(step)

    @staticmethod
    def _to_reply(step: Any) -> RawReply:
        if isinstance(step, RawReply):
            return step
        if isinstance(step, str):
            return RawReply(text=step, usage=Usage(len(step) // 4, 1))
        if isinstance(step, BaseModel):
            return RawReply(text=step.model_dump_json(), usage=Usage(10, 10))
        if isinstance(step, Mapping):
            return RawReply(text=json.dumps(dict(step)), usage=Usage(10, 10))
        if isinstance(step, (list, tuple)) and step and all(isinstance(s, ToolCall) for s in step):
            return RawReply(tool_calls=tuple(step), usage=Usage(10, 10))
        if isinstance(step, list):
            return RawReply(text=json.dumps(step), usage=Usage(10, 10))
        raise TypeError(f"Unsupported mock step: {type(step).__name__}")

    def embed(
        self,
        *,
        model: str,
        texts: Sequence[str],
        timeout_s: float,
        dimensions: int | None,
        purpose: str = "document",
    ) -> RawEmbedding:
        self.embed_calls.append(list(texts))
        self.embed_purposes.append(purpose)
        self.embed_timeouts.append(timeout_s)
        dims = dimensions or self._dims
        return RawEmbedding(
            vectors=[self._vector(t, dims) for t in texts],
            usage=Usage(sum(len(t) // 4 + 1 for t in texts), 0),
        )

    @staticmethod
    def _vector(text: str, dims: int) -> list[float]:
        """Deterministic unit vector from a hash: the same text always gives the same vector."""
        out: list[float] = []
        counter = 0
        while len(out) < dims:
            digest = hashlib.sha256(f"{counter}:{text}".encode()).digest()
            out.extend((b - 127.5) / 127.5 for b in digest)
            counter += 1
        vec = out[:dims]
        norm = sum(x * x for x in vec) ** 0.5 or 1.0
        return [x / norm for x in vec]


# --------------------------------------------------------------------------------------
# Vertex AI provider (Gemini through the google-genai SDK)
# --------------------------------------------------------------------------------------


_BLOCKED_FINISH_REASONS = {
    "SAFETY",
    "BLOCKLIST",
    "PROHIBITED_CONTENT",
    "SPII",
    "RECITATION",
    "MODEL_ARMOR",
    "IMAGE_SAFETY",
    "IMAGE_PROHIBITED_CONTENT",
}
_COMPLETE_FINISH_REASONS = {"", "STOP", "FINISH_REASON_UNSPECIFIED"}


def _provider_id(call_id: str) -> str | None:
    """The id to send to the provider: its own, never one we made up."""
    return None if not call_id or call_id.startswith(LOCAL_ID_PREFIX) else call_id


class VertexProvider:
    """Gemini on Vertex AI. The SDK is imported here and nowhere else.

    Authentication uses the VM's service account (Application Default Credentials). No key
    is read from the environment or the repository.
    """

    name = "vertex"

    def __init__(self, project: str, location: str, *, client: Any | None = None) -> None:
        from google import genai  # the only SDK import in the codebase
        from google.genai import types

        self._types = types
        if client is not None:
            self._client = client
        else:
            try:
                self._client = genai.Client(vertexai=True, project=project, location=location)
            except Exception as exc:  # for example: no Application Default Credentials
                raise LLMError(ErrorKind.CONFIG, f"{type(exc).__name__}: {exc}", cause=exc) from exc

    # -- request building --------------------------------------------------------------

    def _http_options(self, timeout_s: float) -> Any:
        t = self._types
        # The gateway owns retrying (exactly once), so turn the SDK's own retries off.
        return t.HttpOptions(
            timeout=int(timeout_s * 1000), retry_options=t.HttpRetryOptions(attempts=1)
        )

    def _contents(self, prompt: RenderedPrompt) -> list[Any]:
        t = self._types
        out: list[Any] = []
        for turn in prompt.turns:
            parts: list[Any] = []
            if turn.text:
                parts.append(t.Part.from_text(text=turn.text))
            for c in turn.tool_calls:
                parts.append(
                    t.Part(
                        function_call=t.FunctionCall(
                            name=c.name, args=dict(c.args), id=_provider_id(c.id)
                        ),
                        thought_signature=c.signature,
                    )
                )
            for r in turn.tool_results:
                parts.append(
                    t.Part(
                        function_response=t.FunctionResponse(
                            id=_provider_id(r.call_id),
                            name=r.name,
                            response={"result": r.content},
                        )
                    )
                )
            if not parts:
                continue
            # Gemini expects function responses in a "user" turn.
            role = "user" if (turn.role == "user" or turn.tool_results) else "model"
            out.append(t.Content(role=role, parts=parts))
        return out

    def _config(self, prompt: RenderedPrompt, request: LLMRequest, timeout_s: float) -> Any:
        t = self._types
        kwargs: dict[str, Any] = {
            "system_instruction": prompt.system,
            "temperature": request.temperature,
            "http_options": self._http_options(timeout_s),
        }
        if request.max_output_tokens:
            kwargs["max_output_tokens"] = request.max_output_tokens
        if request.schema is not None:
            kwargs["response_mime_type"] = "application/json"
            kwargs["response_json_schema"] = request.schema.model_json_schema()
        if request.tools:
            kwargs["tools"] = [
                t.Tool(
                    function_declarations=[
                        t.FunctionDeclaration(
                            name=s.name,
                            description=s.description,
                            parameters_json_schema=dict(s.parameters),
                        )
                        for s in request.tools
                    ]
                )
            ]
            kwargs["automatic_function_calling"] = t.AutomaticFunctionCallingConfig(disable=True)
        return t.GenerateContentConfig(**kwargs)

    # -- calls -------------------------------------------------------------------------

    def generate(
        self, *, model: str, prompt: RenderedPrompt, request: LLMRequest, timeout_s: float
    ) -> RawReply:
        try:
            resp = self._client.models.generate_content(
                model=model,
                contents=self._contents(prompt),
                config=self._config(prompt, request, timeout_s),
            )
        except Exception as exc:
            raise _map_sdk_error(exc) from None
        return self._reply(resp)

    def _reply(self, resp: Any) -> RawReply:
        fb = getattr(resp, "prompt_feedback", None)
        if fb is not None and getattr(fb, "block_reason", None):
            return RawReply(blocked=True)
        cands = getattr(resp, "candidates", None) or []
        usage_md = getattr(resp, "usage_metadata", None)
        usage = Usage(
            input_tokens=int(getattr(usage_md, "prompt_token_count", 0) or 0),
            output_tokens=int(getattr(usage_md, "candidates_token_count", 0) or 0)
            + int(getattr(usage_md, "thoughts_token_count", 0) or 0),
        )
        if not cands:
            return RawReply(usage=usage)
        cand = cands[0]
        reason = str(
            getattr(
                getattr(cand, "finish_reason", None), "name", getattr(cand, "finish_reason", "")
            )
            or ""
        )
        if reason in _BLOCKED_FINISH_REASONS:
            return RawReply(blocked=True, usage=usage)
        if reason not in _COMPLETE_FINISH_REASONS:
            # Only STOP is a finished answer. A cut-off, malformed or unknown ending (including
            # reasons added by future SDK versions) must not be treated as complete.
            raise LLMError(ErrorKind.BAD_OUTPUT, f"finish reason {reason[:40]}")
        content = getattr(cand, "content", None)
        texts: list[str] = []
        calls: list[ToolCall] = []
        for part in getattr(content, "parts", None) or []:
            if getattr(part, "thought", False):
                continue
            if getattr(part, "text", None):
                texts.append(part.text)
            fc = getattr(part, "function_call", None)
            if fc is not None and getattr(fc, "name", None):
                calls.append(
                    ToolCall(
                        name=fc.name,
                        args=dict(fc.args or {}),
                        id=getattr(fc, "id", None) or "",
                        signature=getattr(part, "thought_signature", None),
                    )
                )
        return RawReply(text="".join(texts) or None, tool_calls=tuple(calls), usage=usage)

    def embed(
        self,
        *,
        model: str,
        texts: Sequence[str],
        timeout_s: float,
        dimensions: int | None,
        purpose: str = "document",
    ) -> RawEmbedding:
        t = self._types
        cfg_kwargs: dict[str, Any] = {
            "http_options": self._http_options(timeout_s),
            "task_type": "RETRIEVAL_QUERY" if purpose == "query" else "RETRIEVAL_DOCUMENT",
        }
        if dimensions:
            cfg_kwargs["output_dimensionality"] = dimensions
        try:
            resp = self._client.models.embed_content(
                model=model, contents=list(texts), config=t.EmbedContentConfig(**cfg_kwargs)
            )
        except Exception as exc:
            raise _map_sdk_error(exc) from None
        vectors = [list(e.values or []) for e in (getattr(resp, "embeddings", None) or [])]
        md = getattr(resp, "usage_metadata", None)
        tokens = int(getattr(md, "prompt_token_count", 0) or 0) if md else 0
        return RawEmbedding(vectors=vectors, usage=Usage(input_tokens=tokens))


_TIMEOUT_NAMES = {
    "TimeoutException",
    "ReadTimeout",
    "ConnectTimeout",
    "WriteTimeout",
    "PoolTimeout",
}
_NETWORK_NAMES = {
    "TransportError",
    "NetworkError",
    "ProtocolError",
    "ConnectionError",
    "ConnectError",
    "ReadError",
    "WriteError",
    "RemoteProtocolError",
    "CloseError",
}
_AUTH_WORDS = ("Credentials", "RefreshError", "Unauthenticated", "PermissionDenied")


def _map_sdk_error(exc: Exception) -> LLMError:
    """Turn SDK and network exceptions into LLMError kinds. No SDK type leaks out of this module,
    and the exception is never chained: only its type name (and, for a rejected request, a short
    server message) is kept."""
    if isinstance(exc, LLMError):
        return exc
    name = type(exc).__name__
    names = {c.__name__ for c in type(exc).__mro__}
    code = getattr(exc, "code", None)
    if isinstance(exc, TimeoutError) or names & _TIMEOUT_NAMES or "Timeout" in name:
        return LLMError(ErrorKind.TIMEOUT, name)
    if any(w in name for w in _AUTH_WORDS):
        return LLMError(ErrorKind.CONFIG, name)
    if isinstance(code, int) and not isinstance(code, bool):
        if code == 429:
            return LLMError(ErrorKind.RATE_LIMITED, f"{name} {code}")
        if code in (408, 504):
            return LLMError(ErrorKind.TIMEOUT, f"{name} {code}")
        if code >= 500:
            return LLMError(ErrorKind.UNAVAILABLE, f"{name} {code}")
        if 400 <= code < 500:
            # A rejected request will not work on a retry. Keep a short server message to help
            # whoever fixes the setting (permissions, model name, quota).
            message = str(getattr(exc, "message", "") or "")[:150]
            return LLMError(ErrorKind.CONFIG, f"{name} {code} {message}".strip())
        return LLMError(ErrorKind.UNAVAILABLE, f"{name} {code}")
    if isinstance(exc, (ConnectionError, OSError)) or names & _NETWORK_NAMES:
        return LLMError(ErrorKind.UNAVAILABLE, name)
    if "Connect" in name or "Transport" in name:
        return LLMError(ErrorKind.UNAVAILABLE, name)
    return LLMError(ErrorKind.INTERNAL, name)


# --------------------------------------------------------------------------------------
# Construction
# --------------------------------------------------------------------------------------


def stub_for_schema(schema: type[BaseModel]) -> dict[str, Any]:
    """A minimal JSON object that satisfies a pydantic model, for the mock provider: required
    fields get a type-based stub (text "", numbers 0, flags false, lists [], optional fields null,
    enums and literals their first value, nested models recursively)."""
    js = schema.model_json_schema()
    defs = js.get("$defs", {})

    def walk(node: Mapping[str, Any], depth: int) -> Any:
        if depth > 8:
            return None
        if "$ref" in node:
            return walk(defs[node["$ref"].split("/")[-1]], depth + 1)
        if "const" in node:
            return node["const"]
        if "enum" in node:
            return node["enum"][0]
        if "default" in node:
            return node["default"]
        if "allOf" in node:
            return walk(node["allOf"][0], depth + 1)
        if "anyOf" in node:
            options = node["anyOf"]
            if any(o.get("type") == "null" for o in options):
                return None
            return walk(options[0], depth + 1)
        kind = node.get("type")
        if kind == "object" or "properties" in node:
            required = set(node.get("required", []))
            return {
                k: walk(v, depth + 1)
                for k, v in node.get("properties", {}).items()
                if k in required
            }
        if kind == "array":
            return []
        if kind == "string":
            return {"date": "1970-01-01", "date-time": "1970-01-01T00:00:00"}.get(
                node.get("format", ""), ""
            )
        if kind in ("integer", "number"):
            return node.get("minimum", 0)
        if kind == "boolean":
            return False
        return None

    result = walk(js, 0)
    return result if isinstance(result, dict) else {}


def default_mock_reply(call: MockCall) -> Any:
    """What the mock built from `MODEL_PROVIDER=mock` answers when nothing is scripted."""
    if call.request.schema is not None:
        return stub_for_schema(call.request.schema)
    return "Mock reply. No model is configured."


def build_gateway(
    config: LLMConfig | None = None,
    *,
    provider: Provider | None = None,
    sinks: Sequence[CallSink] | None = None,
) -> LLMGateway:
    cfg = config or LLMConfig.from_env()
    if provider is None:
        if cfg.provider == "mock":
            provider = MockProvider(default=default_mock_reply)
        else:
            assert cfg.project  # guaranteed by from_env
            provider = VertexProvider(cfg.project, cfg.location)
    return LLMGateway(cfg, provider, sinks=sinks)


_gateway: LLMGateway | None = None
_gateway_lock = threading.Lock()


def get_gateway() -> LLMGateway:
    """The process-wide gateway, built from the environment on first use (thread-safe)."""
    global _gateway
    if _gateway is None:
        with _gateway_lock:
            if _gateway is None:
                _gateway = build_gateway()
    return _gateway


def set_gateway(gateway: LLMGateway | None) -> None:
    """Replace (or clear, with None) the process-wide gateway. For tests and startup."""
    global _gateway
    with _gateway_lock:
        _gateway = gateway
