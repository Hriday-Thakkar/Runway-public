"""Every scoped read returns the owner's row and nothing for another student (R19)."""

from __future__ import annotations

import inspect

import pytest

from app.models import repo

# name -> (call it for student `s`'s rows as `user_id`, the row of `s` it should return)
CASES = {
    "list_courses": (None, "course"),
    "get_course_by_key": (lambda u, db, s: repo.get_course_by_key(u, db, "STAT"), "course"),
    "list_assignment_groups": (
        lambda u, db, s: repo.list_assignment_groups(u, db, s.course.id),
        "group",
    ),
    "list_assessments": (
        lambda u, db, s: repo.list_assessments(u, db, s.course.id),
        "assessment",
    ),
    "list_submissions": (
        lambda u, db, s: repo.list_submissions(u, db, [s.assessment.id]),
        "submission",
    ),
    "list_feedback": (
        lambda u, db, s: repo.list_feedback(u, db, [s.submission.id]),
        "feedback",
    ),
    "list_announcements": (
        lambda u, db, s: repo.list_announcements(u, db, course_id=s.course.id, state="new"),
        "announcement",
    ),
    "list_course_documents": (
        lambda u, db, s: repo.list_course_documents(u, db, s.course.id),
        "document",
    ),
    "list_course_staff": (
        lambda u, db, s: repo.list_course_staff(u, db, s.course.id),
        "staff",
    ),
    "list_course_files": (
        lambda u, db, s: repo.list_course_files(u, db, s.course.id),
        "course_file",
    ),
    "list_devices": (None, "device"),
    "latest_sync": (None, "sync"),
    "list_changes": (lambda u, db, s: repo.list_changes(u, db, s.sync.id), "change"),
    "latest_confidence": (
        lambda u, db, s: repo.latest_confidence(u, db, s.course.id),
        "confidence",
    ),
    "list_confidence": (
        lambda u, db, s: repo.list_confidence(u, db, s.course.id),
        "confidence",
    ),
    "current_plan_version": (None, "version"),
    "get_plan_version": (lambda u, db, s: repo.get_plan_version(u, db, 14), "version"),
    "list_plan_versions": (None, "version"),
    "list_plan_blocks": (
        lambda u, db, s: repo.list_plan_blocks(u, db, s.version.id),
        "block",
    ),
    "list_cards": (None, "card"),
    "list_needs_you": (None, "card"),
    "list_agent_steps": (lambda u, db, s: repo.list_agent_steps(u, db, s.run.id), "step"),
    "list_agent_runs": (None, "run"),
}
# These take no id, so another user's call returns that user's own rows instead of nothing.
BY_USER_ONLY = {
    "list_courses",
    "get_course_by_key",
    "list_devices",
    "latest_sync",
    "current_plan_version",
    "get_plan_version",
    "list_plan_versions",
    "list_cards",
    "list_needs_you",
    "list_agent_runs",
}
OWNED = [
    "course",
    "group",
    "assessment",
    "submission",
    "feedback",
    "announcement",
    "course_file",
    "device",
    "sync",
    "change",
    "fact",
    "confidence",
    "version",
    "block",
    "card",
    "run",
    "step",
]


# A share has two people, so these are tested in tests/models/test_sharing_tables.py.
SHARING = {"list_shares", "get_share", "list_supporter_shares", "get_active_share", "list_view_log"}


def public_functions() -> dict:
    return {
        name: fn
        for name, fn in inspect.getmembers(repo, inspect.isfunction)
        if fn.__module__ == repo.__name__ and not name.startswith("_")
    }


def test_every_repo_function_is_covered():
    assert set(public_functions()) == set(CASES) | {"get_owned", "sync_owner"} | SHARING


def test_user_id_is_the_first_argument():
    for name, fn in public_functions().items():
        if name != "sync_owner":
            assert next(iter(inspect.signature(fn).parameters)) == "user_id", name


def as_list(result) -> list:
    if result is None:
        return []
    return result if isinstance(result, list) else [result]


@pytest.mark.parametrize("name", sorted(CASES))
def test_scoped_to_the_owner(db, a, b, name):
    call, key = CASES[name]
    call = call or (lambda u, db, s: getattr(repo, name)(u, db))

    assert as_list(call(a.user.id, db, a)) == [getattr(a, key)]

    other = as_list(call(b.user.id, db, a))
    assert other == ([getattr(b, key)] if name in BY_USER_ONLY else [])

    nobody = b.user.id + 1000
    assert as_list(call(nobody, db, a)) == []


@pytest.mark.parametrize("key", OWNED)
def test_get_owned(db, a, b, key):
    row = getattr(a, key)
    assert repo.get_owned(a.user.id, db, type(row), row.id) is row
    assert repo.get_owned(b.user.id, db, type(row), row.id) is None


def test_sync_owner(db, a, b):
    assert repo.sync_owner(db, a.sync.id) == a.user.id
    assert repo.sync_owner(db, b.sync.id) == b.user.id
    assert repo.sync_owner(db, 999) is None
