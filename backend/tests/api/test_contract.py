"""The read APIs answer in the shapes of `frontend/src/data/contract.ts`.

`tests/ts_contract.py` reads the TypeScript types themselves, so a field removed or renamed on
either side fails here."""

from __future__ import annotations

import copy

import pytest

from tests.api.seeded import Demo, make_demo
from tests.ts_contract import check


@pytest.fixture(scope="module")
def demo() -> Demo:
    return make_demo()


def test_home_fits_home(demo: Demo):
    check(demo.maya.get("/api/home").json(), "Home")


def test_an_empty_home_fits_home(demo: Demo):
    check(demo.other.get("/api/home").json(), "Home")


def test_classes_fit(demo: Demo):
    check(demo.maya.get("/api/classes").json(), "ClassesResponse")
    check(demo.other.get("/api/classes").json(), "ClassesResponse")


def test_class_page_fits_class_detail(demo: Demo):
    for key in ("STAT", "ENGL", "MATH", "CS", "ECON"):
        check(demo.maya.get(f"/api/classes/{key}").json(), "ClassDetail")


def test_notifications_fit(demo: Demo):
    for tab in ("needs-you", "updates"):
        check(demo.maya.get(f"/api/notifications?tab={tab}").json(), "NotificationsResponse")
        check(demo.other.get(f"/api/notifications?tab={tab}").json(), "NotificationsResponse")


def test_confidence_result_fits(demo: Demo):
    body = demo.maya.put("/api/classes/STAT/confidence", json={"student": 0.85}).json()
    check(body, "ConfidenceResult")


# --- The check itself: it must fail when the response and the contract disagree --------------


def test_a_removed_field_fails(demo: Demo):
    home = demo.maya.get("/api/home").json()
    for path in (
        ["term"],
        ["greeting", "firstName"],
        ["classes", 0, "label"],
        ["needsYou", 0, "actions"],
    ):
        broken = copy.deepcopy(home)
        parent = broken
        for step in path[:-1]:
            parent = parent[step]
        del parent[path[-1]]
        with pytest.raises(AssertionError, match=str(path[-1])):
            check(broken, "Home")


def test_an_extra_field_fails(demo: Demo):
    home = demo.maya.get("/api/home").json()
    home["classes"][0]["surprise"] = 1
    with pytest.raises(AssertionError, match="surprise"):
        check(home, "Home")


def test_a_wrong_type_fails(demo: Demo):
    home = demo.maya.get("/api/home").json()
    home["plannedThisWeek"]["hours"] = "31.5"
    with pytest.raises(AssertionError, match="hours"):
        check(home, "Home")
    home = demo.maya.get("/api/home").json()
    home["needsYou"][0]["kind"] = "surprise"
    with pytest.raises(AssertionError, match="kind"):
        check(home, "Home")
