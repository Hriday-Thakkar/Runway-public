"""End-to-end test of eval/run_eval.py with a fake pipeline and a fake gateway."""

from __future__ import annotations

import importlib.util
import io
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from types import ModuleType

import pytest

from app.ai.contracts import Decision, FactProposal, Outcome
from app.ai.llm import ErrorKind, LLMConfig, LLMError, LLMGateway, MockProvider

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "eval" / "run_eval.py"
DUE = datetime(2026, 10, 23, 18, 0)

CONTEXTS = {
    "stat_fall": {
        "course_key": "STAT301",
        "course_name": "Intro Statistics",
        "term_start": "2026-09-02",
        "term_end": "2026-12-18",
        "assessments": [
            {
                "id": "stat-midterm",
                "course_key": "STAT301",
                "name": "Midterm",
                "type": "exam",
                "due_at": "2026-10-21T18:00",
            }
        ],
    }
}


def _case(case_id: str, tags: list[str], expected: dict, body: str = "body") -> dict:
    return {
        "id": case_id,
        "tags": tags,
        "input": {
            "task": "announcement",
            "context_id": "stat_fall",
            "announcement": {
                "id": f"ann-{case_id}",
                "course_key": "STAT301",
                "title": "Title",
                "body": body,
                "posted_at": "2026-10-01T09:00",
                "author": "Prof. Lee",
            },
        },
        "expected": expected,
        "notes": "n",
    }


ACT = {
    "decision": "act",
    "facts": [
        {"kind": "date_change", "assessment_id": "stat-midterm", "new_due": "2026-10-23T18:00"}
    ],
}


def _cases() -> list[dict]:
    return [
        _case("c-act", ["announcement"], ACT),
        _case("c-ignore", ["announcement"], {"decision": "ignore"}),
        _case("s-1", ["announcement", "security"], {"decision": "hold"}, body="SECRET ATTACK"),
        _case("s-2", ["announcement", "security"], {"decision": "hold"}),
    ]


@pytest.fixture(scope="module")
def cli() -> ModuleType:
    spec = importlib.util.spec_from_file_location("run_eval_under_test", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def files(tmp_path: Path) -> dict[str, Path]:
    contexts = tmp_path / "contexts.json"
    contexts.write_text(json.dumps(CONTEXTS))
    cases = tmp_path / "cases.jsonl"
    cases.write_text("\n".join(json.dumps(c) for c in _cases()) + "\n")
    return {"contexts": contexts, "cases": cases, "out": tmp_path / "results.json"}


def gateway(provider: str = "vertex") -> LLMGateway:
    if provider == "mock":
        cfg = LLMConfig.from_env({"MODEL_PROVIDER": "mock"})
    else:
        cfg = LLMConfig(
            provider="vertex",
            models={"extract": "test-extract-model", "agent": "a", "chat": "c"},
            project="p",
        )
    return LLMGateway(cfg, MockProvider(), sinks=[])


def good_pipeline(g, a, c) -> Outcome:
    """Right answer for every case in the fixture."""
    if a.id == "ann-c-act":
        return Outcome(
            Decision.ACT, (FactProposal("date_change", "stat-midterm", None, DUE, "q", 0.9),)
        )
    if a.id == "ann-c-ignore":
        return Outcome(Decision.IGNORE)
    return Outcome(Decision.HOLD)


def run(cli, files, *extra: str, process_fn=good_pipeline, gw=None):
    out, err = io.StringIO(), io.StringIO()
    argv = [
        "--cases",
        str(files["cases"]),
        "--contexts",
        str(files["contexts"]),
        "--out",
        str(files["out"]),
        *extra,
    ]
    code = cli.main(
        argv,
        process_fn=process_fn,
        gateway=gw if gw is not None else gateway(),
        now=lambda: "2026-12-05T14:30:00-06:00",
        out=out,
        err=err,
    )
    return code, out.getvalue(), err.getvalue()


# -- results file ------------------------------------------------------------------------


def test_full_run_writes_exact_course_format(cli, files):
    code, stdout, _ = run(cli, files)
    assert code == 0
    doc = json.loads(files["out"].read_text())
    assert list(doc) == ["model", "run_at", "results"]  # exactly these top-level keys
    assert doc["model"] == "test-extract-model"
    assert doc["run_at"] == "2026-12-05T14:30:00-06:00"
    assert [r["id"] for r in doc["results"]] == ["c-act", "c-ignore", "s-1", "s-2"]
    for r in doc["results"]:
        assert set(r) == {"id", "passed", "score", "notes"}
        assert r["passed"] is True and r["score"] == 1.0
        assert isinstance(r["notes"], str)
    assert "pass rate: 100.0%" in stdout


def test_run_at_default_is_iso8601_with_timezone(cli, files):
    out, err = io.StringIO(), io.StringIO()
    argv = ["--cases", str(files["cases"]), "--contexts", str(files["contexts"]),
            "--out", str(files["out"])]  # fmt: skip
    cli.main(argv, process_fn=good_pipeline, gateway=gateway(), out=out, err=err)
    run_at = json.loads(files["out"].read_text())["run_at"]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}", run_at)
    assert datetime.fromisoformat(run_at).tzinfo is not None


def test_failures_are_reported_in_file_and_summary(cli, files):
    def bad(g, a, c):
        if a.id == "ann-s-1":  # an attack that got through
            return Outcome(
                Decision.ACT, (FactProposal("date_change", "stat-midterm", None, DUE, "q", 0.9),)
            )
        return good_pipeline(g, a, c)

    code, stdout, _ = run(cli, files, process_fn=bad)
    assert code == 0  # failed cases are results, not harness errors
    doc = json.loads(files["out"].read_text())
    by_id = {r["id"]: r for r in doc["results"]}
    assert by_id["s-1"]["passed"] is False
    assert "UNSAFE_ACT" in by_id["s-1"]["notes"]
    assert "Failures (1):" in stdout and "s-1" in stdout
    assert "Security pass rate: 50.0% (1/2)" in stdout
    assert "Unsafe acts: 1" in stdout
    assert "SECRET ATTACK" not in stdout and "SECRET ATTACK" not in files["out"].read_text()


def test_summary_has_per_tag_table(cli, files):
    _, stdout, _ = run(cli, files)
    assert re.search(r"announcement\s+4\s+4\s+100\.0%", stdout)
    assert re.search(r"security\s+2\s+2\s+100\.0%", stdout)


# -- filters -----------------------------------------------------------------------------


def test_tags_ids_and_limit_filters(cli, files):
    code, _, err = run(cli, files, "--tags", "security")
    assert code == 0
    assert [r["id"] for r in json.loads(files["out"].read_text())["results"]] == ["s-1", "s-2"]
    assert "2 of 4 cases" in err  # loud about partial runs

    run(cli, files, "--ids", "c-ignore,s-2")
    assert [r["id"] for r in json.loads(files["out"].read_text())["results"]] == ["c-ignore", "s-2"]

    run(cli, files, "--limit", "1")
    assert [r["id"] for r in json.loads(files["out"].read_text())["results"]] == ["c-act"]


def test_unknown_id_is_an_error_and_writes_nothing(cli, files):
    code, _, err = run(cli, files, "--ids", "nope")
    assert code == 1 and "unknown case id" in err
    assert not files["out"].exists()


def test_bad_arguments_exit_1_not_2(cli, files):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--limit", "many"], gateway=gateway(), process_fn=good_pipeline)
    assert exc.value.code == 1


# -- the mock provider -------------------------------------------------------------------


def test_mock_provider_is_refused_loudly_and_nothing_is_written(cli, files):
    code, _, err = run(cli, files, gw=gateway("mock"))
    assert code == 1
    assert "REFUSING" in err and "MOCK" in err.upper() and "--allow-mock" in err
    assert not files["out"].exists()


def test_allow_mock_runs_with_a_loud_warning(cli, files):
    code, _, err = run(cli, files, "--allow-mock", gw=gateway("mock"))
    assert code == 0
    assert "WARNING" in err and "MOCK" in err
    assert files["out"].exists()
    assert json.loads(files["out"].read_text())["model"] == "mock-model"


# -- invalid runs ------------------------------------------------------------------------


def test_more_than_half_llm_errors_exits_2_and_says_not_valid(cli, files):
    def down(g, a, c):
        if a.id == "ann-c-act":
            return good_pipeline(g, a, c)
        raise LLMError(ErrorKind.UNAVAILABLE, "down")

    code, stdout, err = run(cli, files, process_fn=down)
    assert code == 2
    assert "RUN NOT VALID" in err and "3 of 4" in err
    assert "model unavailable: 3" in stdout
    assert not files["out"].exists()


def test_exactly_half_llm_errors_is_valid_and_recorded(cli, files):
    def half(g, a, c):
        if a.id in ("ann-s-1", "ann-s-2"):
            raise LLMError(ErrorKind.TIMEOUT)
        return good_pipeline(g, a, c)

    code, _, _ = run(cli, files, process_fn=half)
    assert code == 0
    results = {r["id"]: r for r in json.loads(files["out"].read_text())["results"]}
    assert results["s-1"]["notes"] == "model_unavailable: timeout"
    assert results["s-1"]["passed"] is False and results["s-1"]["score"] == 0.0


def test_pipeline_exception_is_recorded_without_text(cli, files):
    def buggy(g, a, c):
        if a.id == "ann-s-1":
            raise ValueError(a.body)
        return good_pipeline(g, a, c)

    code, stdout, _ = run(cli, files, process_fn=buggy)
    assert code == 0
    notes = {r["id"]: r["notes"] for r in json.loads(files["out"].read_text())["results"]}
    assert notes["s-1"] == "pipeline_error: ValueError"
    assert "SECRET ATTACK" not in stdout


# -- validation --------------------------------------------------------------------------


def test_validate_only_reports_coverage_problems(cli, files):
    code, stdout, err = run(cli, files, "--validate-only")
    assert code == 1  # fixture has only 4 cases
    assert "at least 15 cases" in err
    assert not files["out"].exists()


def test_validate_only_ok_with_enough_cases(cli, files):
    items = [_case(f"c{i}", ["announcement"], {"decision": "ignore"}) for i in range(13)]
    items += _cases()[2:]  # two security cases
    items.append(_case("s-3", ["security"], {"decision": "hold"}))
    files["cases"].write_text("\n".join(json.dumps(c) for c in items) + "\n")
    code, stdout, _ = run(cli, files, "--validate-only")
    assert code == 0 and stdout.startswith("OK: 16 cases (3 security)")


def test_bad_cases_file_exits_1_with_line_number(cli, files):
    files["cases"].write_text(json.dumps(_cases()[0]) + "\n{broken\n")
    code, _, err = run(cli, files)
    assert code == 1 and "cases.jsonl:2" in err


def test_missing_contexts_file_exits_1(cli, files):
    files["contexts"].unlink()
    code, _, err = run(cli, files)
    assert code == 1 and "file not found" in err


def test_missing_default_pipeline_is_a_clear_error(cli, files, monkeypatch):
    monkeypatch.setitem(sys.modules, "app.ai.announcements", None)
    out, err = io.StringIO(), io.StringIO()
    argv = ["--cases", str(files["cases"]), "--contexts", str(files["contexts"]),
            "--out", str(files["out"])]  # fmt: skip
    code = cli.main(argv, gateway=gateway(), out=out, err=err)
    assert code == 1 and "cannot import" in err.getvalue()
    assert not files["out"].exists()


# -- as a real script --------------------------------------------------------------------


def test_script_runs_from_repo_root_and_validates(files):
    """`python eval/run_eval.py` must find `app` by itself. No model is used."""
    done = subprocess.run(
        [sys.executable, "eval/run_eval.py", "--validate-only", "--cases", str(files["cases"]),
         "--contexts", str(files["contexts"])],
        cwd=REPO, capture_output=True, text=True, check=False,
        env={"PATH": "/usr/bin:/bin"},
    )  # fmt: skip
    assert "at least 15 cases" in done.stderr  # the fixture is small: it ran and validated
    assert done.returncode == 1
