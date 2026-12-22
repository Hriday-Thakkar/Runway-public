"""Marking a block done and restoring an earlier plan version (S4c)."""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import PlanBlock, PlanVersion
from tests.api.seeded import Demo, make_demo
from tests.helpers import assert_not_visible
from tests.ts_contract import check

TODAY_BLOCK = "blk_24_1"  # Mon Nov 30, 10:00: the demo's "today"
LATER_BLOCK = "blk_59_2"  # Wed Dec 2


@pytest.fixture
def demo() -> Demo:
    return make_demo()


def block_of(plan: dict, block_id: str) -> dict:
    return next(b for b in plan["blocks"] if b["id"] == block_id)


# --- Done ----------------------------------------------------------------------------------


def test_done_marks_the_block_and_keeps_the_version(demo: Demo):
    response = demo.maya.post(f"/api/plan/blocks/{TODAY_BLOCK}/done", json={"done": True})
    assert response.status_code == 200
    body = response.json()
    check(body, "PlanWriteResponse")
    assert body["planVersion"] == "v15" and body["plan"]["version"] == "v15"
    assert block_of(body["plan"], TODAY_BLOCK)["done"] is True
    # It stays done on the next read, and the stored plan agrees (a replan reads it).
    assert block_of(demo.maya.get("/api/plan").json(), TODAY_BLOCK)["done"] is True
    with Session(demo.engine) as db:
        stored = db.scalar(select(PlanVersion).where(PlanVersion.is_current)).snapshot["blocks"]
    assert next(b for b in stored if b["id"] == TODAY_BLOCK)["done"] is True
    assert sum(b["done"] for b in stored) == 1


def test_done_defaults_to_true_and_can_be_undone(demo: Demo):
    assert demo.maya.post(f"/api/plan/blocks/{TODAY_BLOCK}/done").status_code == 200
    assert block_of(demo.maya.get("/api/plan").json(), TODAY_BLOCK)["done"] is True
    again = demo.maya.post(f"/api/plan/blocks/{TODAY_BLOCK}/done", json={"done": True})
    assert again.status_code == 200 and again.json()["planVersion"] == "v15"
    off = demo.maya.post(f"/api/plan/blocks/{TODAY_BLOCK}/done", json={"done": False})
    assert block_of(off.json()["plan"], TODAY_BLOCK)["done"] is False
    assert demo.maya.get("/api/home").json()["nextBlock"]["id"] == TODAY_BLOCK


def test_a_done_block_is_not_the_next_block(demo: Demo):
    demo.maya.post(f"/api/plan/blocks/{TODAY_BLOCK}/done")
    assert demo.maya.get("/api/home").json()["nextBlock"]["id"] != TODAY_BLOCK


def test_a_block_that_has_not_started_cannot_be_done(demo: Demo):
    response = demo.maya.post(f"/api/plan/blocks/{LATER_BLOCK}/done", json={"done": True})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "not_started"
    assert block_of(demo.maya.get("/api/plan").json(), LATER_BLOCK)["done"] is False
    # Taking the mark off is always allowed.
    assert (
        demo.maya.post(f"/api/plan/blocks/{LATER_BLOCK}/done", json={"done": False}).status_code
        == 200
    )


@pytest.mark.parametrize("block_id", ["nope", "blk_", "x" * 5000, "..%2fetc", "blk_24_1%00"])
def test_done_for_an_unknown_block_is_404(demo: Demo, block_id: str):
    response = demo.maya.post(f"/api/plan/blocks/{block_id}/done", json={"done": True})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_another_student_cannot_mark_my_block(demo: Demo):
    assert_not_visible(demo.other, f"/api/plan/blocks/{TODAY_BLOCK}/done", method="POST", json={})
    assert block_of(demo.maya.get("/api/plan").json(), TODAY_BLOCK)["done"] is False


@pytest.mark.parametrize(
    "raw",
    ['{"done": "yes"}', '{"done": 1}', '{"done": null}', '{"done": true, "x": 1}', "[]", "nope"],
)
def test_done_rejects_a_bad_body(demo: Demo, raw: str):
    response = demo.maya.post(
        f"/api/plan/blocks/{TODAY_BLOCK}/done",
        content=raw,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_failed"


# --- Restore -------------------------------------------------------------------------------


def restore(client, version: str, based_on: str = "v15"):
    return client.post(f"/api/plan/versions/{version}/restore", json={"basedOnVersion": based_on})


def test_restore_saves_the_old_plan_as_the_newest_version(demo: Demo):
    before = demo.maya.get("/api/plan").json()
    response = restore(demo.maya, "v14")
    assert response.status_code == 200
    body = response.json()
    check(body, "PlanWriteResponse")
    assert body["planVersion"] == "v16" and body["plan"]["version"] == "v16"
    assert body["plan"] == demo.maya.get("/api/plan").json()
    # The grid is v14's: the Stats review sat on Saturday then.
    assert [b["startsAt"] for b in body["plan"]["blocks"]] != [
        b["startsAt"] for b in before["blocks"]
    ]
    assert (
        block_of(body["plan"], "blk_12_1")["startsAt"] == block_of(before, "blk_12_1")["startsAt"]
    )
    versions = demo.maya.get("/api/plan/versions").json()["versions"]
    check({"versions": versions}, "PlanVersionsResponse")
    assert [(v["version"], v["current"]) for v in versions][:2] == [("v16", True), ("v15", False)]
    assert versions[0]["reason"] == "Restored v14."
    assert len(versions) == 5


def test_restore_copies_every_block(demo: Demo):
    restore(demo.maya, "v14")
    with Session(demo.engine) as db:
        counts = {}
        for v in db.scalars(select(PlanVersion)):
            counts[v.version_no] = len(
                list(db.scalars(select(PlanBlock).where(PlanBlock.plan_version_id == v.id)))
            )
    assert counts[16] == counts[14] == counts[15] == 18


def test_restore_can_be_undone_by_restoring_again(demo: Demo):
    restore(demo.maya, "v14")
    back = restore(demo.maya, "v15", based_on="v16")
    assert back.json()["planVersion"] == "v17"
    assert back.json()["plan"]["blocks"] == demo.maya.get("/api/plan").json()["blocks"]


def test_a_stale_restore_is_a_conflict_and_changes_nothing(demo: Demo):
    restore(demo.maya, "v14")
    stale = restore(demo.maya, "v14", based_on="v15")
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "plan_conflict"
    assert demo.maya.get("/api/plan").json()["version"] == "v16"
    assert len(demo.maya.get("/api/plan/versions").json()["versions"]) == 5


def test_restoring_the_current_version_changes_nothing(demo: Demo):
    response = restore(demo.maya, "v15")
    assert response.status_code == 200 and response.json()["planVersion"] == "v15"
    assert len(demo.maya.get("/api/plan/versions").json()["versions"]) == 4


def test_a_version_without_a_saved_plan_cannot_be_restored(demo: Demo):
    response = restore(demo.maya, "v12")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "not_restorable"
    assert demo.maya.get("/api/plan").json()["version"] == "v15"


@pytest.mark.parametrize("version", ["v99", "x", "v", "14", "v-1", "v" + "9" * 40, "v14%00"])
def test_restoring_an_unknown_version_is_404(demo: Demo, version: str):
    assert restore(demo.maya, version).status_code == 404


def test_another_student_cannot_restore_my_version(demo: Demo):
    assert_not_visible(
        demo.other, "/api/plan/versions/v14/restore", method="POST", json={"basedOnVersion": "v15"}
    )
    assert demo.maya.get("/api/plan").json()["version"] == "v15"


@pytest.mark.parametrize(
    "raw",
    ['{}', '{"basedOnVersion": 15}', '{"basedOnVersion": "15"}', '{"basedOnVersion": null}',
     '{"basedOnVersion": "v15", "x": 1}', "[]", "nope"],
)  # fmt: skip
def test_restore_rejects_a_bad_body(demo: Demo, raw: str):
    response = demo.maya.post(
        "/api/plan/versions/v14/restore", content=raw, headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_failed"


# --- Access --------------------------------------------------------------------------------


def test_writes_need_the_csrf_header(demo: Demo):
    del demo.maya.headers["X-CSRF-Token"]
    assert demo.maya.post(f"/api/plan/blocks/{TODAY_BLOCK}/done").status_code == 403
    assert restore(demo.maya, "v14").status_code == 403
    assert demo.maya.get("/api/plan").json()["version"] == "v15"


def test_signed_out_and_other_roles(demo: Demo):
    urls = [f"/api/plan/blocks/{TODAY_BLOCK}/done", "/api/plan/versions/v14/restore"]
    for url in urls:
        assert demo.anonymous.post(url, json={"basedOnVersion": "v15"}).status_code in (401, 403)
        for client in (demo.supporter, demo.admin):
            response = client.post(url, json={"basedOnVersion": "v15"})
            assert response.status_code == 403
            assert response.json()["error"]["code"] == "wrong_role"
    assert demo.maya.get("/api/plan").json()["version"] == "v15"
