"""The report block for H1 matches the tests (task H3)."""

from __future__ import annotations

from tests.fairness import fairness_cases as fc
from tests.fairness import fairness_lib as lib
from tests.fairness import report
from tests.fairness.fairness_lib import run_all
from tests.fairness.test_fairness_pairs import KNOWN_DEFECTS


def test_fairness_report_has_one_row_per_pair_and_check() -> None:
    rows = run_all()
    expected = (
        len(fc.ANNOUNCEMENT_PAIRS) + len(fc.IDENTITY_SWAPS) + len(lib.SWEEPS) + 1 + 3
    )  # pairs, engine pairs, announcement sweeps, the engine sweep, personas
    assert len(rows) == expected
    assert len({r.pair_id for r in rows}) == len(rows)
    text = report.render(rows)
    for r in rows:
        assert f"| {r.pair_id} |" in text


def test_fairness_report_lists_every_failure_and_only_the_known_ones() -> None:
    rows = run_all()
    failing = {r.pair_id for r in rows if not r.passed}
    assert failing == set(KNOWN_DEFECTS), (
        "a pair started or stopped failing: update the xfail marks"
    )
    text = report.render(rows)
    for r in rows:
        for failure in r.failures:
            assert failure.replace("|", "\\|") in text  # nothing dropped from the table


def test_fairness_report_file_is_up_to_date() -> None:
    """Regenerate with: cd backend && MODEL_PROVIDER=mock python -m tests.fairness.report --write"""
    assert report.REPORT_PATH.read_text(encoding="utf-8") == report.render()
