"""The sharing tables: allowed values, one-use invite tokens, and what deleting a person removes."""

from __future__ import annotations

import pytest
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app.models import Share, SupporterNote, User, ViewLogEntry


def person(db, email: str, role: str) -> User:
    user = User(email=email, name=email, role=role)
    db.add(user)
    db.flush()
    return user


def rejected(db, row):
    db.add(row)
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


@pytest.fixture
def pair(db):
    student, supporter = (
        person(db, "s@example.com", "student"),
        person(db, "k@example.com", "supporter"),
    )
    other = person(db, "o@example.com", "student")
    share = Share(student_id=student.id, supporter_id=supporter.id, relationship="Parent",
                  scopes=["status"], status="active", invite_token_hash="a" * 64)  # fmt: skip
    db.add(share)
    db.flush()
    db.add_all([ViewLogEntry(share_id=share.id, event="viewed"),
                SupporterNote(share_id=share.id, text="Good luck")])  # fmt: skip
    db.commit()
    return student, supporter, other, share


def test_unknown_values_are_rejected(db, pair):
    student, _, _, share = pair
    rejected(db, Share(student_id=student.id, relationship="Cousin", status="pending"))
    rejected(db, Share(student_id=student.id, relationship="Tutor", status="done"))
    rejected(db, ViewLogEntry(share_id=share.id, event="read"))


def test_an_invite_token_hash_is_used_once(db, pair):
    student, *_ = pair
    rejected(db, Share(student_id=student.id, relationship="Tutor", invite_token_hash="a" * 64))


def test_deleting_the_student_removes_the_share_its_log_and_notes(db, pair):
    student, supporter, *_ = pair
    db.execute(delete(User).where(User.id == student.id))
    db.commit()
    for model in (Share, ViewLogEntry, SupporterNote):
        assert db.scalars(select(model)).all() == []
    assert db.get(User, supporter.id) is not None


def test_deleting_the_supporter_removes_the_share(db, pair):
    student, supporter, *_ = pair
    db.execute(delete(User).where(User.id == supporter.id))
    db.commit()
    assert db.scalars(select(Share)).all() == []
    assert db.get(User, student.id) is not None
