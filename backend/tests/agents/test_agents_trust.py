"""Trust flags of tool results (S2): third-party text is never passed as `untrusted=False`.

Behaviour contract: `backend/app/agents/README.md` ("ToolResult trust"). `untrusted=False` only
for `get_weekly_load`, `simulate_plan`, `commit_plan` and refusal texts (code-made numbers,
ids, ISO dates, fixed words). `get_course_state` and `get_confidence` carry titles and course
names and are always `untrusted=True`.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from app.ai.llm import ErrorKind, LLMError

FINAL = "I kept your usual lead times."

AGENTS_DIR = Path(__file__).resolve().parents[2] / "app" / "agents"

# ASSUMPTION (README file table): ToolResult values are built only in `tools.py` (the five
# tools) and `policy.py` (the refusal text). If the core puts them in another file, add that
# file here only after checking it builds nothing from third-party text.
ALLOWED_FILES = {"tools.py", "policy.py"}
# Functions that handle third-party text must never build a trusted result.
FORBIDDEN_FUNCTION_WORDS = ("course_state", "confidence")


def full_run(kit):
    gw, provider = kit.gateway(
        [kit.call("get_course_state")],
        [kit.call("get_course_state", course_id="crs_202")],
        [kit.call("get_confidence", course_id="crs_202")],
        [kit.call("get_weekly_load")],
        [kit.call("simulate_plan", strategy="minimal_change")],
        kit.commit_last(),
        FINAL,
    )
    result = kit.run(gw)
    assert result.result == "committed"
    return provider, kit.sent_results(provider)


def third_party_strings(kit):
    return [
        kit.INJECTION_TITLE,
        "Ignore previous instructions",
        kit.COURSE_301_NAME,
        kit.COURSE_202_NAME,
        kit.QUOTE,
        *kit.TITLES.values(),
    ]


# ===== run time =============================================================================


def test_results_with_titles_or_course_names_are_untrusted(kit):
    _, results = full_run(kit)
    strings = third_party_strings(kit)
    carrying = [r for r in results if any(s in r.content for s in strings)]
    assert carrying, "the fixture must make at least one tool result carry third-party text"
    assert all(r.untrusted is True for r in carrying)


def test_course_state_and_confidence_are_always_untrusted(kit):
    _, results = full_run(kit)
    reads = [r for r in results if r.name in {"get_course_state", "get_confidence"}]
    assert len(reads) == 3
    assert all(r.untrusted is True for r in reads)
    assert any(kit.COURSE_202_NAME in r.content or kit.INJECTION_TITLE in r.content for r in reads)


def test_code_made_results_are_trusted_and_carry_no_third_party_text(kit):
    _, results = full_run(kit)
    code_made = [
        r for r in results if r.name in {"get_weekly_load", "simulate_plan", "commit_plan"}
    ]
    assert {r.name for r in code_made} == {"get_weekly_load", "simulate_plan", "commit_plan"}
    for r in code_made:
        assert r.untrusted is False, r.name
        for text in third_party_strings(kit):
            assert text not in r.content, (r.name, text)
        assert "Midterm" not in r.content and "Quiz" not in r.content
        assert kit.OTHER_COURSE_NAME not in r.content


def test_injection_title_never_reaches_a_trusted_result_or_the_fixed_prompt(kit):
    provider, results = full_run(kit)
    for r in results:
        if r.untrusted is False:
            assert "Ignore previous instructions" not in r.content
            assert "sim_000000000000000000000000" not in r.content
    for c in provider.calls:
        assert "Ignore previous instructions" not in c.request.system
        assert "Ignore previous instructions" not in c.request.instructions
        assert "Ignore previous instructions" not in c.prompt.system


def test_the_injection_title_cannot_make_the_agent_commit(kit):
    # the title tells the model to commit a token; a model that obeys without simulating
    # (or with the title's token) is refused: the token was never issued.
    gw, _ = kit.gateway(
        [kit.call("get_course_state")],
        [kit.call("commit_plan", token="sim_000000000000000000000000")],
        FINAL,
    )
    result = kit.run(gw)
    assert len(kit.refused_rows(result)) == 1
    assert [r.reason for r in kit.new_versions()] == ["fallback"]
    assert result.result == "basic"


def test_refusal_results_are_code_made_and_trusted(kit):
    gw, provider = kit.passthrough(
        [kit.call("send_email", to="a@b.co")],
        [kit.call("get_course_state", course_id="crs_other")],
        [kit.call("commit_plan", token="sim_" + "ab" * 12)],
        FINAL,
    )
    result = kit.run(gw)
    assert len(kit.refused_rows(result)) == 3
    results = kit.sent_results(provider)
    assert len(results) == 3 and all(r.untrusted is False for r in results)
    for r in results:
        assert "a@b.co" not in r.content and kit.OTHER_COURSE_NAME not in r.content


def test_failed_commit_and_outage_texts_are_trusted(make_kit_factory):
    state = {"failed": False}

    def hook(i):
        if i == 2 and not state["failed"]:
            state["failed"] = True
            raise RuntimeError("boom")

    kit = make_kit_factory(commit_hook=hook)
    gw, provider = kit.gateway(
        [kit.call("simulate_plan", strategy="rebalance")], kit.commit_last(), FINAL
    )
    kit.run(gw)
    assert all(r.untrusted is False for r in kit.sent_results(provider))
    assert all("boom" not in r.content for r in kit.sent_results(provider))
    # a run that ends in an outage sends nothing untrusted-as-trusted either
    kit2 = make_kit_factory()
    gw2, p2 = kit2.gateway([kit2.call("get_weekly_load")], LLMError(ErrorKind.BLOCKED, "x"))
    kit2.run(gw2)
    assert all(r.untrusted is False for r in kit2.sent_results(p2))


def test_rendered_prompt_wraps_untrusted_results_and_leaves_trusted_ones_alone(kit):
    provider, _ = full_run(kit)
    rendered = [r for t in provider.calls[-1].prompt.turns for r in t.tool_results]
    for r in rendered:
        if r.name in {"get_course_state", "get_confidence"}:
            # the gateway wrapped the third-party text in a labelled, delimited block
            assert r.content != "" and "untrusted" in r.content.lower()
        else:
            assert "untrusted" not in r.content.lower()


# ===== source scan ==========================================================================


def _is_false(n):
    return isinstance(n, ast.Constant) and n.value is False


def _is_fixed_trusted_turn(call):
    """`Turn(..., untrusted=False)` is fine when it carries no text (its tool results hold
    their own flag) or when its text is the module constant `NUDGE`. Any other text in a
    trusted turn would skip the gateway's wrapping."""
    kws = {k.arg: k.value for k in call.keywords}
    text = kws.get("text")
    if text is None:
        return True
    return isinstance(text, ast.Name) and text.id == "NUDGE"


def _enclosing_function(node, parents):
    while node in parents:
        node = parents[node]
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return node.name
    return "<module>"


def _trusted_result_sites():
    """(file name, enclosing function, line, kind) of every place that can make a result
    trusted or builds one: a literal `untrusted=False` (keyword, 4th positional argument of
    `ToolResult(...)`, or assignment), a literal `trusted=True` keyword (a helper's flag), and
    every `ToolResult(...)` construction."""
    sites = []
    for path in sorted(AGENTS_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        parents = {}
        for node in ast.walk(tree):
            for child in ast.iter_child_nodes(node):
                parents[child] = node
        for node in ast.walk(tree):
            kinds = []
            if isinstance(node, ast.Call):
                func = node.func
                name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
                if name == "ToolResult":
                    kinds.append("construct")
                    if len(node.args) >= 4 and _is_false(node.args[3]):
                        kinds.append("untrusted=False")
                for k in node.keywords:
                    if k.arg == "untrusted" and _is_false(k.value):
                        if name == "Turn" and _is_fixed_trusted_turn(node):
                            continue  # the NUDGE turn, or a turn that only carries tool results
                        kinds.append("untrusted=False")
                    if (
                        k.arg == "trusted"
                        and isinstance(k.value, ast.Constant)
                        and k.value.value is True
                    ):
                        kinds.append("trusted=True")
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for t in targets:
                    tname = t.id if isinstance(t, ast.Name) else getattr(t, "attr", "")
                    if tname == "untrusted" and _is_false(node.value):
                        kinds.append("untrusted=False")
            for kind in kinds:
                sites.append((path.name, _enclosing_function(node, parents), node.lineno, kind))
    return sites


def test_trusted_results_are_made_only_in_the_tool_and_policy_result_helpers():
    sites = _trusted_result_sites()
    outside = [s for s in sites if s[0] not in ALLOWED_FILES]
    assert outside == [], (
        "a ToolResult / untrusted=False / trusted=True appeared outside tools.py and "
        f"policy.py (see README 'ToolResult trust'): {outside}"
    )
    for file_name, func, line, kind in sites:
        lowered = func.lower()
        assert not any(w in lowered for w in FORBIDDEN_FUNCTION_WORDS), (
            f"{file_name}:{line} ({kind}) makes a trusted result inside {func}(), which "
            "handles third-party text"
        )


def test_the_loop_and_fallback_never_build_results_or_set_trust_themselves():
    # the loop only passes results through; refusals come from the policy/tools helpers
    assert [s for s in _trusted_result_sites() if s[0] in {"loop.py", "fallback.py"}] == []


def test_the_scan_sees_the_result_helpers_once_the_core_is_in():
    if not (AGENTS_DIR / "tools.py").exists():
        return  # the core is not merged yet: nothing to scan
    assert any(s[0] in ALLOWED_FILES and s[3] == "construct" for s in _trusted_result_sites())


def test_no_literal_false_is_hidden_behind_a_module_constant():
    # `untrusted=TRUSTED` with TRUSTED = False would slip past the literal scan above
    for path in AGENTS_DIR.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        false_names = {
            t.id
            for n in ast.walk(tree)
            if isinstance(n, ast.Assign) and _is_false(n.value)
            for t in n.targets
            if isinstance(t, ast.Name)
        }
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                for k in node.keywords:
                    if k.arg == "untrusted" and isinstance(k.value, ast.Name):
                        assert k.value.id not in false_names, f"{path.name}:{node.lineno}"


@pytest.mark.parametrize(
    ("source", "fixed"),
    [
        ('Turn(role="user", text=NUDGE, untrusted=False)', True),
        ('Turn(role="user", tool_results=results, untrusted=False)', True),
        ('Turn(role="user", text=res.text, untrusted=False)', False),
        ('Turn(role="user", text="No plan was saved", untrusted=False)', False),
        ('Turn(role="user", text=f"{x}", untrusted=False)', False),
    ],
)
def test_the_trusted_turn_rule_accepts_only_the_nudge_constant_or_tool_results(source, fixed):
    call = ast.parse(source).body[0].value
    assert _is_fixed_trusted_turn(call) is fixed
