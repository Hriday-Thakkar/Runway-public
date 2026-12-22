# AI layer

`llm.py` is the **only** module that talks to a model. Everything else calls `LLMGateway`.
`tests/ai/test_ai_architecture.py` fails the build if another module imports a model SDK or
hardcodes a model name.

## Use

```python
from app.ai.llm import get_gateway, LLMRequest
from app.ai.untrusted import UntrustedBlock

result = get_gateway().generate(
    LLMRequest(
        task="announcement_extract",  # names the call in logs
        role="extract",  # extract | agent | chat -> model from config
        system="You extract schedule changes.",  # trusted: written in our code
        instructions="Return the changes found.",  # trusted
        untrusted=[UntrustedBlock("announcement", body, source="Prof. Lee, STAT 301")],
        schema=AnnouncementExtraction,  # pydantic model; result.parsed is validated
    )
)
```

- **Third-party text** (announcements, syllabi, comments, file names, calendar titles, retrieved
  chunks, student chat input) goes only in `untrusted=`, in a tool result, or in a user turn of
  `history=`. All three are wrapped in `<untrusted id="<random>">` blocks and cannot close their
  own block. The system prompt tells the model that a block ends only at the matching id and that
  its content is data.
- **Safe by default.** `ToolResult.untrusted` and `Turn.untrusted` default to `True`. Pass
  `untrusted=False` only for values our own code computed (numbers, ids). Model turns are never
  wrapped.
- **What the sanitiser does** (`untrusted.sanitize_text`): removes control, format (zero-width,
  bidi, Unicode tag), private-use and unassigned characters; turns NEL, U+2028 and U+2029 into
  newlines; replaces anything that looks like an `<untrusted` tag, including look-alikes made from
  other bracket characters or with combining marks inside; cuts to `max_chars`. It does **not**
  normalise the text (no NFKC), so quotes still match the original wording. The model sees the
  sanitised text, so a verifier checking a model quote should accept a match against
  `sanitize_text(original)` as well as the raw text, and must scan the **raw** text for attacks
  (the invisible characters may be the attack) and the full text, not only the first
  `max_chars` characters.
- **Structured output** (`schema=`) is validated; a bad answer is retried once, then raises.
- **Tools** (`tools=[ToolSpec(...)]`): one step per call. The agent loop (S2) calls `generate`
  repeatedly, passing earlier turns in `history=`. A call to a tool that was not offered is
  rejected. A `ToolCall` carries the provider's `signature`; pass the same `ToolCall` objects back
  in `history=` so it is returned unchanged (newer models require it). Calls the provider gave no
  id get a local id starting `rwy_`; those are never sent to the provider.
- **`embed(texts, purpose="document" | "query")`** returns vectors for retrieval. Use `document`
  for chunks you store and `query` for the question you search with.
- **Bad inputs** (wrong types, a negative timeout, empty text) raise `ValueError` or `TypeError`
  when the request is built. They are programmer errors, not model failures.

## Failures

Every failure raises `LLMError` with a `kind` and a `user_message` that is safe to show.
Never show `detail` to a user.

| Kind | Retried once? | Typical cause |
|---|---|---|
| `timeout`, `unavailable`, `rate_limited` | yes | model slow or down |
| `bad_output` | yes | empty, not JSON, failed the schema, unknown tool, cut off, or any finish reason other than STOP |
| `blocked` | no | provider safety filter |
| `config` | no | missing setting, no credentials, any rejected request (4xx except 408 and 429) |
| `internal` | no | a bug on our side; `detail` holds only the exception type |

Callers decide what to do: the worker keeps an announcement queued; the planner falls back to
code and posts a "Basic update" card; Study Buddy shows "try again shortly".

An error never carries prompt or response text: SDK exceptions are not chained and their messages
are not kept (except a short server message for a rejected request). A retry sends the same prompt
again, so worst-case latency is about two timeouts plus the retry delay.

## Configuration

`MODEL_PROVIDER` must be set: `mock` (tests, CI, local work) or `vertex`. Model names come from
`LLM_MODEL_EXTRACT`, `LLM_MODEL_AGENT`, `LLM_MODEL_CHAT` (defaults to the agent model),
`LLM_MODEL_SYLLABUS` (defaults to the extract model; the syllabus reader, `app/ai/syllabus.py`) and
`EMBED_MODEL`. See `backend/.env.template`. Vertex uses Application Default Credentials: the VM's
service account in production, `gcloud auth application-default login` on a laptop. No key file.

## Testing with the mock

```python
provider = MockProvider([{"word": "hi"}, LLMError(ErrorKind.TIMEOUT), "plain text"])
gw = LLMGateway(LLMConfig.from_env({"MODEL_PROVIDER": "mock"}), provider)
```

Steps are consumed in order. A step can be text, a pydantic object or dict (sent as JSON), a list
of `ToolCall`, a `RawReply`, an exception to raise, or a function of the call. Running out of steps
raises `MockScriptExhausted`, which the gateway does **not** turn into an `LLMError`, so a test can
never pass by accident on a call it did not script. Use `provider.calls` (model, prompt, request,
timeout) to assert what was sent.

The mock built from `MODEL_PROVIDER=mock` (`build_gateway()` / `get_gateway()`) has a default
responder instead: plain requests get "Mock reply. No model is configured." and structured requests
get a minimal valid stub of the schema (`stub_for_schema`), so the app and a compose smoke test run
without a model.

## Logging

Each call produces a `CallRecord` (task, model, latency, attempts, tokens, sizes, a SHA-256 of the
prompt, error kind). The hash is the same for the same request. No prompt or response text is
logged. Unexpected errors are logged with their type and stack frames only. Add a sink with `gw.add_sink(fn)`; the
admin trace (agent runs) will use one.

## Not done yet

- Live check against Vertex AI: needs a project and credentials. Run `scripts/smoke_llm.py` once.
- Streaming responses for Study Buddy (task B1).
- Cost estimate per call (needs the price list for the chosen models).
- `contracts.py` holds the shared types for the announcement pipeline (tasks A3, A4).
