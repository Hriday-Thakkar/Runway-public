"""CSRF protection for every unsafe request under `/api`.

Installed on the whole app, so a new route is protected without doing anything. The only routes
let through are the ones that do not act on the cookie: they are public, or use a device token.
"""

from __future__ import annotations

import hmac
import re

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.auth.dependencies import current_session
from app.db import get_db
from app.errors import ApiError

HEADER = "X-CSRF-Token"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

EXEMPT_PATHS = (
    re.compile(r"/api/auth/register"),
    re.compile(r"/api/auth/login"),
    # Does its own check: signing out twice must succeed (routers/auth.py).
    re.compile(r"/api/auth/logout"),
    re.compile(r"/api/extension/pair"),  # public: a one-time code
    re.compile(r"/api/invites/[^/]+/accept"),  # public: an invite token
    re.compile(r"/api/ingest/sync"),  # device token
    re.compile(r"/api/ingest/files"),  # device token (a syllabus file from the extension)
)


def _routed_path(request: Request) -> str:
    """The path the router matches: the raw path, without any `root_path` in front.

    Not `request.url.path`, which drops tabs and newlines and keeps the `root_path`.
    """
    path = request.scope["path"]
    root = request.scope.get("root_path", "")
    if root and path.startswith(root + "/"):
        return path[len(root) :]
    return path


def check_csrf(request: Request, expected: str) -> None:
    sent = request.headers.get(HEADER, "")
    if not hmac.compare_digest(sent.encode(), expected.encode()):
        raise ApiError(403, "csrf_failed", "Reload the page and try again.")


def csrf_guard(request: Request, db: Session = Depends(get_db)) -> None:
    """401 without a session, 403 `csrf_failed` without the session's token."""
    path = _routed_path(request)
    if request.method in SAFE_METHODS or not path.startswith("/api/"):
        return
    if any(pattern.fullmatch(path) for pattern in EXEMPT_PATHS):
        return
    check_csrf(request, current_session(request, db).csrf_token)
