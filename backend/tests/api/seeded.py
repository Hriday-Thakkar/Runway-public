"""The seeded demo student in a test app, shared by the read API tests."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.models import User
from scripts import seed_demo
from tests.helpers import PASSWORD, add_user, make_app, make_client, sign_in

DATA = json.loads(seed_demo.DEFAULT_DATA.read_text(encoding="utf-8"))
DEMO_TODAY = date(2026, 11, 30)  # the day the demo file describes


@dataclass
class Demo:
    app: FastAPI
    engine: Engine
    maya: TestClient
    other: TestClient  # a student with no data
    supporter: TestClient
    admin: TestClient
    anonymous: TestClient


def make_demo() -> Demo:
    app, engine = make_app(today=DEMO_TODAY)
    env = {
        "SEED_STUDENT_PASSWORD": PASSWORD,
        "SEED_SUPPORTER_PASSWORD": PASSWORD,
        "SEED_ADMIN_PASSWORD": PASSWORD,
    }
    with Session(engine) as db:
        seed_demo.seed(db, DATA, env)
        db.commit()
        other = add_user(db, "other@example.com", name="Sam Other")
        users = {u.role: u for u in db.scalars(select(User)) if u.email != other.email}
        for user in users.values():
            db.expunge(user)
    return Demo(
        app=app,
        engine=engine,
        maya=sign_in(app, users["student"]),
        other=sign_in(app, other),
        supporter=sign_in(app, users["supporter"]),
        admin=sign_in(app, users["admin"]),
        anonymous=make_client(app),
    )
