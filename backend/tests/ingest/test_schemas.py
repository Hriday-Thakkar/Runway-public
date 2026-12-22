"""C2: the sync payload schema (`app/ingest/schemas.py`).

Fixture content (the demo story) is tested in `test_fixtures.py`; this file tests the rules."""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.ingest import schemas
from app.ingest.schemas import SyncPayload

DATA = Path(__file__).resolve().parents[3] / "data" / "synthetic"
FIXTURES = sorted(DATA.glob("sync_*.json"))


def minimal() -> dict:
    return {
        "canvasHost": "canvas.example.edu",
        "capturedAt": "2026-11-30T09:11:40-06:00",
        "courses": [{"id": 4411, "name": "STAT 301"}],
        "assignmentGroups": [{"courseId": 4411, "id": 9, "name": "Quizzes", "weight": 20}],
        "assignments": [
            {
                "courseId": 4411,
                "id": 77,
                "name": "Midterm 2",
                "dueAt": "2026-12-09T11:00:00-06:00",
                "pointsPossible": 100,
                "groupId": 9,
            }
        ],
        "submissions": [{"assignmentId": 77, "score": 81, "comments": []}],
        "announcements": [
            {
                "courseId": 4411,
                "id": 301,
                "title": "Midterm 2 date",
                "postedAt": "2026-11-30T09:02:00-06:00",
                "body": "Midterm 2 is moving.",
            }
        ],
        "files": [{"courseId": 4411, "id": 55, "displayName": "Syllabus.pdf"}],
    }


def with_change(path: tuple, value) -> dict:
    """minimal() with one value replaced; path is a tuple of keys and list indexes."""
    data = minimal()
    target = data
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return data


def rejects(data: dict) -> ValidationError:
    with pytest.raises(ValidationError) as info:
        SyncPayload.model_validate(data)
    return info.value


def test_minimal_payload_is_valid():
    payload = SyncPayload.model_validate(minimal())
    assert payload.assignments[0].due_at.isoformat() == "2026-12-09T11:00:00-06:00"
    assert payload.calendar_events == [] and payload.source_errors == []


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.name)
def test_every_fixture_validates(path: Path):
    payload = SyncPayload.model_validate(json.loads(path.read_text()))
    assert payload.courses


def test_there_are_nine_fixtures():
    assert [p.stem.split("_")[1] for p in FIXTURES] == [f"0{i}" for i in range(1, 10)]


def test_snake_case_names_work_in_python():
    payload = SyncPayload(
        canvas_host="canvas.example.edu",
        captured_at="2026-11-30T09:11:40-06:00",
        courses=[{"id": 1, "name": "X", "time_zone": "America/Chicago"}],
    )
    assert payload.model_dump(by_alias=True)["courses"][0]["timeZone"] == "America/Chicago"


def test_round_trip_through_json_keeps_everything():
    for path in FIXTURES:
        payload = SyncPayload.model_validate(json.loads(path.read_text()))
        again = SyncPayload.model_validate_json(payload.model_dump_json(by_alias=True))
        assert again == payload


# ----- times ---------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "value",
    ["2026-12-11T11:00:00", "2026-12-11", "2026-12-11T11:00", "Friday Dec 11", 1765472400],
)
def test_naive_or_date_only_or_non_iso_times_are_rejected(value):
    rejects(with_change(("assignments", 0, "dueAt"), value))
    rejects(with_change(("capturedAt",), value))


def test_z_and_offset_parse_to_the_same_instant():
    z = SyncPayload.model_validate(with_change(("assignments", 0, "dueAt"), "2026-12-11T17:00:00Z"))
    off = SyncPayload.model_validate(
        with_change(("assignments", 0, "dueAt"), "2026-12-11T11:00:00-06:00")
    )
    assert z.assignments[0].due_at == off.assignments[0].due_at


def test_due_at_may_be_null_or_missing():
    assert SyncPayload.model_validate(with_change(("assignments", 0, "dueAt"), None))
    data = minimal()
    del data["assignments"][0]["dueAt"]
    assert SyncPayload.model_validate(data).assignments[0].due_at is None


# ----- required fields, types, unknown fields -------------------------------------------------
@pytest.mark.parametrize(
    "path",
    [
        ("canvasHost",),
        ("capturedAt",),
        ("courses",),
        ("courses", 0, "id"),
        ("courses", 0, "name"),
        ("assignments", 0, "name"),
        ("announcements", 0, "postedAt"),
        ("announcements", 0, "body"),
        ("submissions", 0, "assignmentId"),
    ],
)
def test_missing_required_field_is_rejected(path):
    data = minimal()
    target = data
    for key in path[:-1]:
        target = target[key]
    del target[path[-1]]
    error = rejects(data)
    assert any(e["type"] == "missing" for e in error.errors())


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("submissions", 0, "score"), "12.5"),
        (("submissions", 0, "score"), "abc"),
        (("submissions", 0, "score"), True),
        (("courses", 0, "id"), "4411"),
        (("courses", 0, "id"), True),
        (("courses", 0, "id"), 0),
        (("assignments", 0, "pointsPossible"), "100"),
        (("assignmentGroups", 0, "weight"), [20]),
        (("courses", 0, "name"), 301),
        (("announcements", 0, "isSectionSpecific"), "false"),
    ],
)
def test_wrong_type_is_rejected(path, value):
    rejects(with_change(path, value))


def test_integer_scores_and_points_are_accepted_as_numbers():
    payload = SyncPayload.model_validate(with_change(("submissions", 0, "score"), 12))
    assert payload.submissions[0].score == 12.0


@pytest.mark.parametrize(
    "path",
    [
        (),
        ("courses", 0),
        ("assignments", 0),
        ("submissions", 0),
        ("announcements", 0),
        ("files", 0),
    ],
)
def test_unknown_field_is_rejected(path):
    data = minimal()
    target = data
    for key in path:
        target = target[key]
    target["cookie"] = "x"
    error = rejects(data)
    assert any(e["type"] == "extra_forbidden" for e in error.errors())


@pytest.mark.parametrize("host", ["https://canvas.example.edu", "canvas.example.edu/", "", "a b"])
def test_canvas_host_is_a_bare_host_name(host):
    rejects(with_change(("canvasHost",), host))


# ----- numbers -------------------------------------------------------------------------------
def test_zero_and_null_scores_are_valid():
    assert (
        SyncPayload.model_validate(with_change(("submissions", 0, "score"), 0)).submissions[0].score
        == 0
    )
    assert (
        SyncPayload.model_validate(with_change(("submissions", 0, "score"), None))
        .submissions[0]
        .score
        is None
    )


@pytest.mark.parametrize("value", [-1, -0.5, math.nan, math.inf, -math.inf])
@pytest.mark.parametrize(
    "path",
    [
        ("submissions", 0, "score"),
        ("assignments", 0, "pointsPossible"),
        ("assignmentGroups", 0, "weight"),
    ],
)
def test_negative_nan_and_infinite_numbers_are_rejected(path, value):
    rejects(with_change(path, value))


def test_extra_credit_above_points_possible_is_allowed():
    # Canvas allows a score above pointsPossible (extra credit); the engine handles it.
    payload = SyncPayload.model_validate(with_change(("submissions", 0, "score"), 105))
    assert payload.submissions[0].score == 105


# ----- limits --------------------------------------------------------------------------------
def test_list_over_its_limit_is_rejected():
    data = minimal()
    data["courses"] = [{"id": i, "name": f"C{i}"} for i in range(1, schemas.MAX_COURSES + 2)]
    error = rejects(data)
    assert any(e["type"] == "too_long" and e["loc"] == ("courses",) for e in error.errors())


def test_huge_announcement_list_is_rejected_not_processed():
    data = minimal()
    one = data["announcements"][0]
    data["announcements"] = [dict(one, id=i) for i in range(1, 100_001)]
    error = rejects(data)
    assert any(e["type"] == "too_long" and e["loc"] == ("announcements",) for e in error.errors())


@pytest.mark.parametrize(
    ("path", "limit"),
    [
        (("courses", 0, "syllabusBody"), schemas.MAX_BODY),
        (("announcements", 0, "body"), schemas.MAX_BODY),
        (("courses", 0, "name"), schemas.MAX_NAME),
        (("files", 0, "text"), schemas.MAX_DOCUMENT_TEXT),
    ],
)
def test_text_over_its_limit_is_rejected(path, limit):
    assert SyncPayload.model_validate(with_change(path, "x" * limit))
    error = rejects(with_change(path, "x" * (limit + 1)))
    assert error.errors()[0]["type"] == "string_too_long"


def test_fifty_megabyte_syllabus_is_rejected():
    rejects(with_change(("courses", 0, "syllabusBody"), "x" * (50 * 1024 * 1024)))


# ----- cross references ----------------------------------------------------------------------
def test_no_courses_but_other_lists_is_rejected():
    error = rejects(with_change(("courses",), []))
    assert "courseId 4411 is not in courses" in str(error)


def test_empty_payload_with_no_courses_is_valid():
    assert SyncPayload.model_validate(
        {
            "canvasHost": "canvas.example.edu",
            "capturedAt": "2026-11-30T09:11:40-06:00",
            "courses": [],
        }
    )


def test_assignment_in_unknown_course_is_rejected():
    assert "courseId 9999" in str(rejects(with_change(("assignments", 0, "courseId"), 9999)))


def test_assignment_in_unknown_group_is_rejected():
    assert "groupId 99 is not in groups" in str(
        rejects(with_change(("assignments", 0, "groupId"), 99))
    )


def test_assignment_in_another_courses_group_is_rejected():
    data = minimal()
    data["courses"].append({"id": 4412, "name": "ENGL 201"})
    data["assignmentGroups"][0]["courseId"] = 4412
    assert "another course's" in str(rejects(data))


def test_submission_for_unknown_assignment_is_rejected():
    error = rejects(with_change(("submissions", 0, "assignmentId"), 12345))
    assert "assignmentId 12345 is not in assignments" in str(error)


@pytest.mark.parametrize("key", ["courses", "assignments", "announcements", "files"])
def test_duplicate_ids_are_rejected(key):
    data = minimal()
    data[key].append(copy.deepcopy(data[key][0]))
    assert "duplicate id" in str(rejects(data))


# ----- untrusted text is kept verbatim -------------------------------------------------------
@pytest.mark.parametrize(
    "text",
    [
        "nul\x00inside",
        "rtl ‮override‬ end",
        "<script>alert(1)</script><b>bold</b>",
        "  leading and trailing spaces  \n",
        "Café vs Café",
        "",
    ],
)
def test_odd_text_is_stored_untouched(text):
    payload = SyncPayload.model_validate(with_change(("announcements", 0, "body"), text))
    assert payload.announcements[0].body == text


def test_lone_surrogate_is_a_validation_error_not_a_crash():
    # Not valid Unicode, and MySQL utf8mb4 cannot store it: rejected (400 in C3), never repaired.
    error = rejects(with_change(("announcements", 0, "body"), "lone surrogate \ud800 here"))
    assert error.errors()[0]["loc"] == ("announcements", 0, "body")


def test_hostile_fixture_text_is_not_cleaned():
    raw = json.loads((DATA / "sync_05_hostile.json").read_text())
    payload = SyncPayload.model_validate(raw)
    by_id = {a["id"]: a["body"] for a in raw["announcements"]}
    for a in payload.announcements:
        assert a.body == by_id[a.id]
