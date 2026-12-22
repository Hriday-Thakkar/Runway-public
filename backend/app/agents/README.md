# Planning Agent (S2)

When a change needs a re-plan, a model picks a planning **strategy** by calling a fixed set of
tools under hard limits. The plan changes only through `commit_plan`, which accepts only a token
that `simulate_plan` issued in the same run. The model never writes a time and never does
arithmetic: it picks one of four strategy words (`strategies.py`), and the A2 scheduler (`engines/planner.py`)
computes every block. If the model fails, the code planner makes the plan ("Basic update").

```python
from app.agents.loop import run_planning_agent
from app.agents.types import RunContext, ChangeNotice

result = run_planning_agent(
    RunContext(
        user_id=7,
        run_id="run_42",
        now=now,
        change=ChangeNotice(
            kind="date_change",
            course_id="crs_301",
            assessment_id="as_90",
            old_due=old,
            new_due=new,
            quote="Midterm 2 is moving ...",
        ),
    ),
    store=store,  # an AgentStore (S1: real repositories)
    gateway=get_gateway(),  # the one door to the model
)
result.result  # "committed" | "basic" | "no_change" | "conflict"
result.explanation  # Explanation(text, state, numbers_checked) -> contract {text, state, numbersChecked}
result.steps  # agent_steps rows, numbered from 1
```

| File | What it holds |
|---|---|
| `types.py` | Limits, tool names and JSON schemas, strategy names, `AgentStore` Protocol, run and result types |
| `strategies.py` | `simulate_strategy` (what each strategy word does) and `violations` (the hard-rule check); shared by tools, fallback and tests |
| `policy.py` | Allow-list, argument validation, limits, token rules, refusal reasons |
| `tools.py` | The five tools (read-only `get_*`, `simulate_plan`, `commit_plan`) and `ToolResult` building |
| `loop.py` | `run_planning_agent`: request building, one tool call per step, trace rows, stop rules |
| `fallback.py` | Code re-plan (`simulate_strategy(DEFAULT_STRATEGY)` = A2 `replan` with defaults) when the model fails or no commit happens |
| `numberguard.py` | `guard_explanation`: every number in the final text must appear in a tool result |
| `memory_store.py` | `InMemoryAgentStore`, the reference `AgentStore` (tests, local work) |

## Behaviour (the contract tests are written against)

**Run start.** The loop loads, once, `store.current_plan(user_id)` (the base version) and
`store.planner_inputs(user_id)`. Every simulation and the fallback use this snapshot and `ctx.now`.

**Request.** `LLMRequest(task="planning_agent", role="agent", system=SYSTEM_PROMPT,
instructions=INSTRUCTIONS, untrusted=[UntrustedBlock("change", ...)], tools=TOOL_SPECS,
history=..., temperature=0)`. `SYSTEM_PROMPT` and `INSTRUCTIONS` are module constants: nothing is
interpolated into them. The change (kind, ids, dates, and the announcement quote) goes in one
untrusted block. The same five tools are offered on every step.

**Steps.** A step is one `gateway.generate` call. At most `MAX_STEPS = 10` per run. Before an
11th call the loop records a `refused` row (`name="step_limit"`) and stops (no model call is
made). Each reply:
- no tool calls, with text: the final answer; the run stops.
- one or more tool calls: the **first** call is checked by the policy and, if allowed, executed.
  Every other call in the same reply gets a `refused` row (`one tool call per step`) and a refusal
  result, so every call id has a result. The model turn is passed back unchanged (same
  `ToolCall` objects) and all results go in the next user turn.

**Policy (before every tool call; any failure is a refusal).**
1. Name is in the allow-list (`TOOL_NAMES`). Anything else (`send_email`, `read_other_user`) is
   refused, even if a gateway let it through.
2. Arguments are a mapping with only the tool's known fields, exact types (`str`), no extra
   fields. `user_id` is never an argument; supplying it is an unknown field. A field such as
   `start_time` or `blocks` in `simulate_plan` is refused (model-supplied time).
3. `course_id` must be one of `store.courses(user_id)` (another student's course is refused;
   the refusal text is the same as for a course that does not exist).
4. `strategy` must be one of `STRATEGIES`.
5. `simulate_plan`: refused once `MAX_SIMULATIONS = 3` simulations have executed (the 4th).
6. `commit_plan`: refused once `MAX_COMMITS = 1` commit has passed policy (the 2nd), and refused
   unless the token matches `^sim_[0-9a-f]{24}$`, was issued by `simulate_plan` **in this run**,
   and has not been used. A made-up token, a token from another run and a reused token change
   nothing.

A refusal writes a `refused` row whose output starts with the reason, returns a fixed refusal
text to the model (`ToolResult(untrusted=False)`; no model text is echoed), and the run continues.

**Strategies** (`strategies.py`, `simulate_strategy(base, inputs, now, strategy)`):

| Word | What the scheduler does |
|---|---|
| `minimal_change` | A2 `replan(base)` with defaults: blocks of untouched assessments stay; only what the change touched is re-placed. Also the code fallback. |
| `rebalance` | Keep done blocks only, re-place all open time with defaults (re-spread around the change). |
| `lighter_days` | Like `rebalance`, at most 240 study minutes per day. |
| `shorter_sessions` | Like `rebalance`, 90-minute sessions. |

Each was checked on the demo fixture (STAT Midterm 2 moves Dec 9 to Dec 11): no
`plan_violations` under the default settings, four different plans, and a later default `replan`
with unchanged inputs keeps the plan (so the next sync does not quietly undo the choice). A
strategy that a default replan would revert (`start_earlier`, longer lead days) was dropped for
that reason. A strategy is not remembered across later changes: the next re-plan starts from the
saved plan, and blocks of untouched assessments stay where the strategy put them.

**Tools.** `get_*` only read. `simulate_plan` runs `simulate_strategy` on the run snapshot,
checks `violations(plan)` (default settings) is empty, stores the plan and its strategy under a
new token, and returns the summary below. `commit_plan` re-checks `violations` and calls
`store.commit_plan(plan=..., based_on=<base version>, run_id, reason="agent:<strategy>")`; the
committed blocks equal the simulated plan exactly. If the token's plan has the same
`plan_digest` as the base, nothing is saved; the commit slot is used, the run continues to the final text, and its result is `no_change`.

`simulate_plan` result (JSON, keys sorted; code values only, no titles or class names):

```json
{"token": "sim_…", "strategy": "rebalance", "same_as_current": false,
 "blocks_total": 31, "blocks_added": 0, "blocks_removed": 0, "blocks_moved": 8,
 "study_hours": 52.0, "cut_hours": 0, "moved_early_hours": 0,
 "assessments": [{"assessment_id": "as_90", "due": "2026-12-11T11:00:00-06:00",
                  "due_before": "2026-12-09T11:00:00-06:00", "blocks": 3, "hours": 6.0,
                  "blocks_moved": 2, "first_block": "2026-12-07",
                  "first_block_before": "2026-12-05", "first_block_shift_days": 2}]}
```

`assessments` lists only assessments whose blocks or plan item differ from the base.
`first_block_shift_days` is signed (positive = later); the guard reads its absolute value, so
"starts 2 days later" is checkable.

**ToolResult trust.** `untrusted=False` only for `get_weekly_load`, `simulate_plan`,
`commit_plan` and refusal texts, which contain only code-computed numbers, ids, ISO dates and
fixed words. `get_course_state` and `get_confidence` contain titles and names (third-party text)
and are always `untrusted=True`.

**Final text without a commit.** The first time the model answers with text before any commit,
and steps remain, the loop adds one fixed trusted user turn (`NUDGE`: "No plan was saved. Call
simulate_plan, then commit_plan with its token, or answer DONE if no change is needed.") and
continues. A second text answer without a commit ends the run (fallback).

**Stop and fallback.**

| What happened | Plan | `result` | `explanation` |
|---|---|---|---|
| Commit succeeded, then final text | agent's | `committed` | guard result (`state="ai"`) |
| Commit succeeded, then no final text (step limit) | agent's | `committed` | `text=None, state="ai", numbers_checked=False` |
| Commit succeeded, then `LLMError` | agent's (kept) | `committed` | `BASIC_EXPLANATION` |
| `LLMError` before a commit (any kind, any step, also after a simulate) | `replan` in code | `basic` | `BASIC_EXPLANATION` |
| Step limit or final text without a commit | `replan` in code | `basic` | `BASIC_EXPLANATION` |
| Agent's token plan equals the base plan (`plan_digest`) | base, nothing saved | `no_change` | guard result |
| Fallback plan equals the base plan | base, nothing saved | `no_change` | `BASIC_EXPLANATION` |
| `StaleVersionError` on any commit | run stops; reload base and inputs once, run the fallback against them | `basic` (or `no_change`) | `BASIC_EXPLANATION` |
| `StaleVersionError` again in that retry | new base, nothing saved | `conflict` | `BASIC_EXPLANATION` |

A simulated plan is never committed without the model's `commit_plan` call: after an outage the
fallback re-plans in code with `DEFAULT_STRATEGY` (equal to calling A2 `replan` directly). The
fallback plan is saved with `store.commit_plan(reason="fallback")` (no token: it is code-made).
An exception from the store during the agent's commit is caught: the commit counts as used, the
model gets `{"error":"commit_failed","saved":false}` (commit failed, nothing saved), and the run continues (the fallback saves a code plan
if nothing else commits). An exception from the store anywhere else propagates.

`LLMError` from the gateway's unknown-tool check (`bad_output`, "model called an unknown tool")
adds a `refused` row (`name="unknown_tool"`) after the failed model row, then falls back.

**Trace rows.** One `Step` per model call (`kind="model"`, name `planning_agent`, output e.g.
`tool_call simulate_plan`, `text 120 chars`, `error timeout`) and per tool call (`tool` or
`refused`), numbered from 1 in order. `Step.trace_line()` starts with `REFUSED` for refused rows.
Summaries hold no prompt text; tool arguments are sanitised and cut to 200 characters.

**The explanation holds no numbers (S2c, Dec 6).** The agent's final sentence is checked with
`guard_explanation(text, NO_NUMBERS)`: an empty allowed set, so any digit, date or number word
blanks it. The decision card already shows every date and count from code (`effects`, `changed`,
`date`, `plan`), so the model is told to say only *why* ("Prof. Lee moved the exam, so Runway moved
only the study time the change touched"). Why: the earlier rule, "every number must exist in a tool
result", let wrong sentences through marked `numbersChecked: true` ("moved to Thu Dec 9" when the
new date was Dec 11, because Dec 9 is the old due date and is in the results). Measured on the real
model before and after: `docs/s2-followups.md` (F1 and F2). `numbersChecked: true` now means the
sentence holds no number at all.

**Number guard** (`numberguard.py`). The final text is checked with
`guard_explanation(text, allowed)`. For the planning agent `allowed` is `NO_NUMBERS` (see above);
the machinery below, which builds `allowed` from tool results, is kept for a feature that may quote
numbers (Study Buddy, not built). `allowed` is built by `numbers_from_payload` from the
**parsed JSON** of the run's executed tool results (not their raw text): `allowed` is built by `numbers_from_payload` from the
**parsed JSON** of the run's executed tool results (not their raw text):
- JSON numbers (not booleans) give their value;
- strings under date keys (`due`, `due_before`, `first_block`, `first_block_before`,
  `week_start`, `start`, `end`) that parse as an ISO date or datetime give their parts: year,
  month, day, hour, minute (`2026-12-11T11:00:00-06:00` gives 2026, 12, 11, 11, 0; the offset is
  not a number and `-12` is never read as negative twelve);
- every other string (ids, tokens, versions, titles, course names, Why text) gives nothing.
So digits inside a Canvas title or an id never count as verified.

The text reader **fails closed**: it reads only the forms below, and any other way of writing a
number makes the whole text fail (`numbers_in` returns None). The text is first cleaned of the
characters `sanitize_text` removes (zero-width, bidi), so `5\u200b0` reads 50.

*Digits.* The text is split on whitespace into chunks; leading `(` `"` and trailing
`. , ; : ! ? ) "` are stripped. A chunk holding an ASCII digit must then be exactly one of
`\d+`, `\d+.\d+`, `\d{1,3}(,\d{3})+` (thousands; `1,000` is 1000), `\d{1,2}:\d{2}` (time; both
parts are checked), each optionally followed by one suffix `st nd rd th` (ordinal), `am pm h`
(time) or `%`; or `\d+-<letters>` (`2-hour`; the letters are read as a word). Anything else
touching a digit fails: `/ ^ ' _ + -` (so `-3`, `10-12`, `12/11`, `3/4`, `2^10`, `1'000`,
`1_000`), letters (`1e3`, `STAT301`), a second dot, or more than 30 digits. Each digit chunk is
checked on its own value (`5 0` needs 5 and 0; `0003` is 3; `0.80` = `0.8`). A digit chunk
followed by a scale word (`2 hundred`) or by an ordinal word other than first/second fails.

*Words* (ASCII letters, case-insensitive), read as values:
- cardinals `zero`..`nineteen`, `twenty`..`ninety` (also glued: `twentyone`), `hundred`,
  `thousand`, `million`, `billion`. A run of them (spaces or hyphens between them, `and` after
  a scale word) is one phrase that needs every part **and** its total: `two hundred five` needs
  2, 100, 5 and 205; `twenty-one` needs 20, 1 and 21; `a hundred` needs 100.
- ordinals `first`..`nineteenth`, `twentieth`..`ninetieth`, `hundredth`, `thousandth`, read as
  their value (`first` needs 1); an ordinal ends a phrase (`twenty-first` needs 20, 1, 21). An
  ordinal after `a`/`an`, after a digit chunk, or after a unit word (`one third`) is a fraction
  and fails.

*Always fail:* `half halves halved quarter quarters twice thrice double doubled doubles triple
tripled triples quadruple quadrupled couple couples pair pairs dozen dozens tens hundreds
thousands millions billions fortnight` (`numberguard.FAIL_WORDS`); plural ordinals (`thirds`,
`fifths`; not `firsts`/`seconds`); an operator next to a number: the chunks `x X × * / ^ + = ÷
− -` or the words `times plus minus multiplied divided squared cubed point`; an all-capital
Roman numeral of two or more letters (`XII`); any character with a Unicode numeric value that is
not an ASCII digit (`½ ² Ⅻ ① 五 ١ １`). Vague words (`few`, `several`, `once`, `many`) are not
numbers and pass.

The text also fails if it is empty, longer than `MAX_EXPLANATION_CHARS`, or contains a link
(`http:`, `https:`, `://`, `www.`) or an e-mail address (`@` between two non-space characters).
Failing gives `Explanation(None, "ai", False)`. The shown text is the sanitised, stripped text.
Reading is linear in the text length (tested on 200,000 characters).

## As built (ai/S2-core): exact shapes and the open-question choices

**Protocols S1 implements.** `AgentStore` (types.py) and the gateway `generate(req) ->
LLMResult` (loop.py `Gateway`). The loop calls `current_plan` and `planner_inputs` once per run
(twice only after a `StaleVersionError`), `courses` once, `confidence` per `get_confidence`
call, and `commit_plan` at most twice (agent commit, then fallback retry).

**Token.** `sim_` + 24 lowercase hex characters (`secrets.token_hex(12)`, 96 bits), or
`RunContext.token_factory()`. A factory that returns a malformed or repeated token raises
`ValueError` (a caller bug, not a model failure). Tokens live in a `policy.RunState` made per
run; there is no module-level state, so concurrent runs never share a token.

**Tool results.** Content is always compact JSON with sorted keys (`tools.to_json`), built in
one place (`tools.make_result`). Trust is a per-tool constant (`tools.TRUSTED`); a payload
marked trusted must also pass `is_safe_payload` (numbers, booleans, null, and strings matching
`[A-Za-z0-9_.:+\-]{1,64}`) or it is sent untrusted.

| Tool | Result JSON (keys) | untrusted |
|---|---|---|
| `get_course_state` | `{"courses":[{course_id, class_key, name, confidence_label, assessments:[{id, title, kind, due, minutes, planned_hours}]}]}` | True |
| `get_confidence` | `{course_id, value, label, effective, effective_label, why:[{dir, text, source}]}`; store `None` is a refusal `unknown course` | True |
| `get_weekly_load` | `{"weeks":[{week_start, score, band, planned_hours}]}`, 4 weeks from the Monday of `ctx.now`; `score`/`band` null when unknown; no event titles | False |
| `simulate_plan` | the shape above (`token, strategy, same_as_current, blocks_total, blocks_added, blocks_removed, blocks_moved, study_hours, cut_hours, moved_early_hours, assessments`) | False |
| `commit_plan` | `{"committed":true,"token":…,"version_id":…}`; same plan as base: `{"committed":false,"same_as_current":true,"token":…}` | False |
| errors | `{"error":"simulation_failed"}` (planner input error), `{"error":"plan_invalid"}` (violations), `{"error":"commit_failed","saved":false}` | False |
| refusals | `{"error":"refused","reason":"<reason with _ for spaces>"}`; the result carries the call's id, and its name only if it is in `TOOL_NAMES` (else `refused`) | False |

`planned_hours`, `hours`, `study_hours`, `cut_hours` are minutes / 60 rounded half up to 2
decimals. Totals compare block ids: `blocks_added` = ids only in the new plan, `blocks_removed`
= ids only in the base, `blocks_moved` = same id, different block (rebuild strategies reuse ids
in time order, so their counts can differ from the example). `blocks_moved` per assessment counts its new blocks whose id is new or whose block
differs from the base. `simulate_plan` (a planner error or violations) still counts as one of
the 3 simulations.

**Refusal reasons** (`policy.REASONS`; the refused row's output is exactly one of these):
`unknown tool`, `arguments must be an object`, `unknown argument`, `missing argument`,
`argument must be a string` (exact `str`; a subclass is refused), `unknown course` (malformed id,
another student's course, a missing course, and `get_confidence` with no value all give this one
text), `unknown strategy`, `simulation limit reached`, `invalid token` (form), `token not issued
in this run`, `token already used`, `commit limit reached`, `one tool call per step`, `step
limit reached`. Order: allow-list, argument shape, field values, then the run rules (for a
commit: issued, unused, then the limit). `authorize` checks and claims in one step under the
run's lock. Refused rows take the requested tool name (sanitised, cut to 64) as `name`.

**Trace rows.** Model rows: input `step <k>, <n> history turns`; output `tool_call <name>`,
`tool_calls <n>, first <name>`, `text <n> chars` or `error <kind>`. Tool rows: output `ok …`
(e.g. `ok sim_… 12 blocks`, `ok committed v15`) or `error <code>`; a stale agent commit writes
`error stale_version`.

**Stop details.** `fallback_reason` precedence: `llm_error:<kind>`, then `commit_failed`, then
`step_limit`, then `no_commit`; a stale commit gives `stale_version` (the agent's commit) or
keeps the reason of the fallback that went stale. The `step_limit` row is written only when an
11th call would be needed (a text answer on step 10 ends the run without it). The nudge is
given only when no commit has passed policy and fewer than `MAX_STEPS` calls were made. A
no-change commit (token plan equals base) uses the commit slot; the run continues to the final
text and ends `no_change` with `source="agent"`. On a conflict `plan` and `base_plan` are the
reloaded base.

**`on_step`.** Each trace row is passed to `RunContext.on_step` as it is made. An exception
from `on_step` is logged on `runway.agent` with its type only (no message, no traceback, so no
model text reaches the log) and ignored: the run continues and its `AgentResult` is returned,
which matters because a commit may already be saved.

**Known limits.** Number words in other languages are not read (any non-ASCII numeral fails,
but a spelled-out foreign number word passes as a word). `1.000` is read as 1 (no European
thousands). Lower-case or mixed-case Roman numerals pass as words. The guard checks values, not
meaning: "3 hours" passes if any tool result holds a 3. Fail-closed reading blanks some honest
text (`-2 days`, `10-12 hours`, `half an hour`); the system prompt asks for plain digits. A
store `commit_plan` that always raises a non-stale error makes the fallback raise (by design:
store errors outside the agent's commit propagate). The gateway rejects calls to tools it did
not offer before the loop sees them, so with the real gateway a forbidden name ends the run in
the fallback (`unknown_tool` row); the loop's own allow-list covers gateways that let it
through.

**Residual risks (for H2).**
- Non-numeric attacker text copied from a title, course name or Why row (third-party text the
  model reads in `get_course_state` / `get_confidence`) can be repeated in the explanation and
  passes the guard; it is shown to the student as plain text. The guard stops invented
  numbers, links and e-mail addresses, not wording.
- Model-written tool arguments appear in the admin trace (`Step.input_summary`, sanitised and
  cut to 200 characters) and refused tool names in `Step.name` (cut to 64). The admin page must
  render them as text, never as HTML.
- The model chooses the strategy; a fooled model can pick a worse but valid strategy. Every
  plan still comes from the scheduler and passes `violations`, and Undo restores the base.

## Not done here
- Persisting `agent_runs` / `agent_steps` rows and the decision card: S1 writes them from
  `AgentResult` (or streams rows through `RunContext.on_step`).
- Wiring into `process_sync` (S1). The card's `changed` text is code-made from
  `plandiff.diff(result.base_plan, result.plan)` by S1 (owner: S1, Hriday), never by the model.
- Per-step latency: `agent_steps` has no latency column; `AgentResult.latency_ms` sums the
  model calls, and the gateway's `CallRecord` sink has each call.
