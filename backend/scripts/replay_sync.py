"""Post a recorded synthetic Canvas sync to the Runway API (C3b, the demo fallback).

It sends a fixture from `data/synthetic/` to `POST /api/ingest/sync`, the same route the
extension uses, so the whole story runs without Canvas or the extension.

    # one fixture (a path, a file name, or just its number)
    read -rs RUNWAY_PASSWORD && export RUNWAY_PASSWORD
    python backend/scripts/replay_sync.py 02 --user maya@example.com

    # the demo story: 01 (baseline), 02 (Midterm 2 moves), 05 (hostile post), Enter between steps
    python backend/scripts/replay_sync.py --story --user maya@example.com

    # check a fixture without a server
    python backend/scripts/replay_sync.py 05 --dry-run

Signing in: the password comes only from the `RUNWAY_PASSWORD` environment variable (never an
argument, so it stays out of shell history and the process list). The script signs in, asks for a
pairing code and pairs itself as the device "replay-script", like the extension does. A paired
device's token in `RUNWAY_DEVICE_TOKEN` is used instead when set, and then no password or `--user`
is needed. Neither the password nor any token is printed.

`--base-url` defaults to the local compose API (http://127.0.0.1:8000); pass the deployed URL at
the expo. Plain http is refused for any host other than this machine.

Exit codes: 0 success, 1 the API refused (the message says why), 2 a bad argument or fixture,
3 the API could not be reached or timed out.

Standard library only, so it runs anywhere Python 3.11 does. `--dry-run` also checks the fixture
against the payload schema when the backend's packages are installed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

BACKEND = Path(__file__).resolve().parents[1]
FIXTURES = BACKEND.parent / "data" / "synthetic"
STORY = ("01", "02", "05")
DEVICE_NAME = "replay-script"
DEFAULT_BASE_URL = "http://127.0.0.1:8000"
# This machine, or the API container from inside the compose network.
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "api"}
SESSION_COOKIE = "runway_session"
DEVICE_PATHS = ("/api/ingest/sync", "/api/extension/status")

OK, REFUSED, BAD_INPUT, UNREACHABLE = 0, 1, 2, 3


class ReplayError(Exception):
    """A failure with a message for the presenter and an exit code."""

    def __init__(self, message: str, code: int) -> None:
        super().__init__(message)
        self.code = code


# ----- HTTP ----------------------------------------------------------------------------------
@dataclass
class Reply:
    status: int
    headers: dict[str, str]
    body: bytes

    def json(self) -> dict:
        try:
            value = json.loads(self.body)
        except ValueError:
            return {}
        return value if isinstance(value, dict) else {}

    def error_message(self) -> str:
        error = self.json().get("error")
        if isinstance(error, dict) and isinstance(error.get("message"), str):
            fields = error.get("fields") or []
            where = f" (fields: {', '.join(map(str, fields[:10]))})" if fields else ""
            return error["message"] + where
        return f"HTTP {self.status}"


# (method, url, body, headers) -> Reply. Tests swap in one backed by FastAPI's test client.
Transport = Callable[[str, str, bytes | None, dict[str, str]], Reply]


def urllib_transport(timeout: float) -> Transport:
    def send(method: str, url: str, body: bytes | None, headers: dict[str, str]) -> Reply:
        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return Reply(response.status, dict(response.headers), response.read())
        except urllib.error.HTTPError as error:
            return Reply(error.code, dict(error.headers), error.read())
        except (TimeoutError, OSError, urllib.error.URLError) as error:
            reason = getattr(error, "reason", error)
            if isinstance(reason, TimeoutError) or "timed out" in str(reason):
                raise ReplayError(
                    f"The API at {url_origin(url)} did not answer within {timeout:g} s.",
                    UNREACHABLE,
                ) from None
            raise ReplayError(
                f"Could not reach the API at {url_origin(url)} ({reason}). Is it running?",
                UNREACHABLE,
            ) from None

    return send


def url_origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def check_base_url(base_url: str) -> str:
    parts = urlsplit(base_url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ReplayError(
            f"--base-url must look like http://127.0.0.1:8000, not {base_url!r}.", BAD_INPUT
        )
    if parts.scheme == "http" and parts.hostname not in LOCAL_HOSTS:
        raise ReplayError(
            "Refusing plain http to another machine: the password and token would travel "
            "unencrypted. Use https://.",
            BAD_INPUT,
        )
    return base_url.rstrip("/")


@dataclass
class Api:
    base_url: str
    transport: Transport
    cookie: str | None = None
    csrf: str | None = None
    token: str | None = field(default=None, repr=False)

    def call(self, method: str, path: str, payload: object = None, *, raw: bytes | None = None):
        headers = {"Accept": "application/json"}
        body = raw
        if payload is not None:
            body = json.dumps(payload).encode()
        if body is not None:
            headers["Content-Type"] = "application/json"
        if path in DEVICE_PATHS:  # the device token alone, like the extension
            if self.token:
                headers["Authorization"] = f"Bearer {self.token}"
        else:
            if self.cookie:
                headers["Cookie"] = f"{SESSION_COOKIE}={self.cookie}"
            if self.csrf:
                headers["X-CSRF-Token"] = self.csrf
        reply = self.transport(method, self.base_url + path, body, headers)
        cookie = session_cookie(reply.headers)
        if cookie:
            self.cookie = cookie
        return reply


def session_cookie(headers: dict[str, str]) -> str | None:
    for name, value in headers.items():
        if name.lower() == "set-cookie":
            match = re.search(rf"(?:^|[,\s]){SESSION_COOKIE}=([^;,\s]+)", value)
            if match:
                return match.group(1)
    return None


# ----- signing in ----------------------------------------------------------------------------
def get_device_token(
    api: Api, email: str | None, env: dict[str, str], *, keep_session: bool = False
) -> None:
    """Sets `api.token`: from RUNWAY_DEVICE_TOKEN, or by signing in and pairing. With
    `keep_session` the sign-in stays open (`--wait` reads progress as the student)."""
    if env.get("RUNWAY_DEVICE_TOKEN"):
        api.token = env["RUNWAY_DEVICE_TOKEN"].strip()
        status = api.call("GET", "/api/extension/status")
        if status.status == 401:
            raise ReplayError(
                "RUNWAY_DEVICE_TOKEN was not accepted (revoked or mistyped). Unset it to pair "
                "again with --user and RUNWAY_PASSWORD.",
                REFUSED,
            )
        if status.status != 200:
            raise ReplayError(f"Checking the device token failed: {status.error_message()}", 1)
        return
    if not email:
        raise ReplayError("Pass --user <email> (or set RUNWAY_DEVICE_TOKEN).", BAD_INPUT)
    password = env.get("RUNWAY_PASSWORD")
    if not password:
        raise ReplayError(
            "Set RUNWAY_PASSWORD in the environment first (read -rs RUNWAY_PASSWORD && "
            "export RUNWAY_PASSWORD). It is never taken as an argument.",
            BAD_INPUT,
        )

    login = api.call("POST", "/api/auth/login", {"email": email, "password": password})
    if login.status != 200:
        raise ReplayError(f"Signing in as {email} failed: {login.error_message()}", REFUSED)
    if login.json().get("user", {}).get("role") != "student":
        raise ReplayError(f"{email} is not a student account; only students sync.", REFUSED)
    me = api.call("GET", "/api/auth/me")
    api.csrf = me.json().get("csrfToken")
    if me.status != 200 or not api.csrf:
        raise ReplayError(f"Reading the session failed: {me.error_message()}", REFUSED)

    code = api.call("POST", "/api/extension/pair-code")
    if code.status != 201:
        raise ReplayError(f"Getting a pairing code failed: {code.error_message()}", REFUSED)
    paired = api.call(
        "POST",
        "/api/extension/pair",
        {"code": code.json().get("code", ""), "deviceName": DEVICE_NAME},
    )
    if paired.status != 200 or not paired.json().get("deviceToken"):
        raise ReplayError(f"Pairing failed: {paired.error_message()}", REFUSED)
    api.token = paired.json()["deviceToken"]
    if not keep_session:
        sign_out(api)
    print(f"Signed in as {email} and paired as device {DEVICE_NAME!r}.")


def sign_out(api: Api) -> None:
    if api.cookie:
        api.call("POST", "/api/auth/logout")
    api.cookie = api.csrf = None


# ----- fixtures ------------------------------------------------------------------------------
def find_fixture(name: str, folder: Path = FIXTURES) -> Path:
    """A fixture inside `folder`, from a path, a file name, `sync_02` or `02`."""
    folder = folder.resolve()
    if re.fullmatch(r"\d{1,2}", name):
        matches = sorted(folder.glob(f"sync_{int(name):02d}_*.json"))
    elif re.fullmatch(r"sync_\d{2}", name):
        matches = sorted(folder.glob(f"{name}_*.json"))
    else:
        candidate = Path(name)
        if not candidate.is_absolute() and not candidate.exists():
            candidate = folder / candidate
        matches = [candidate]
    if len(matches) != 1:
        raise ReplayError(f"No fixture {name!r} in {folder}.", BAD_INPUT)
    path = matches[0].resolve()
    if path.parent != folder or not re.fullmatch(r"sync_\d{2}_[a-z0-9_]+\.json", path.name):
        raise ReplayError(
            f"{name!r} is not a recorded sync. Only data/synthetic/sync_NN_*.json are replayed.",
            BAD_INPUT,
        )
    if not path.is_file():
        raise ReplayError(f"No fixture {name!r} in {folder}.", BAD_INPUT)
    return path


def read_fixture(path: Path) -> bytes:
    body = path.read_bytes()
    try:
        payload = json.loads(body)
    except ValueError as error:
        raise ReplayError(f"{path.name} is not valid JSON ({error}).", BAD_INPUT) from None
    if not isinstance(payload, dict) or not isinstance(payload.get("courses"), list):
        raise ReplayError(f"{path.name} is not a sync payload (no courses list).", BAD_INPUT)
    return body


def describe(path: Path, body: bytes) -> str:
    payload = json.loads(body)
    counts = ", ".join(
        f"{len(payload.get(key) or [])} {label}"
        for key, label in (
            ("courses", "courses"),
            ("assignments", "assignments"),
            ("submissions", "submissions"),
            ("announcements", "announcements"),
            ("files", "files"),
        )
    )
    return f"{path.name}: {counts}, {len(body):,} bytes"


def validate_with_schema(body: bytes) -> str:
    """The backend's own check, when its packages are importable; never needed to replay."""
    sys.path.insert(0, str(BACKEND))
    try:
        from pydantic import ValidationError

        from app.ingest.schemas import SyncPayload
    except ImportError:
        return "schema not checked (backend packages not installed)"
    finally:
        sys.path.remove(str(BACKEND))
    try:
        SyncPayload.model_validate_json(body)
    except (ValidationError, ValueError) as error:
        raise ReplayError(f"The fixture breaks the payload schema: {error}", BAD_INPUT) from None
    return "matches the payload schema"


# ----- replaying -----------------------------------------------------------------------------
def post_sync(api: Api, path: Path, body: bytes) -> str:
    reply = api.call("POST", "/api/ingest/sync", raw=body)
    if reply.status == 401:
        raise ReplayError(
            "The API refused the device token (revoked?). Pair again: unset "
            "RUNWAY_DEVICE_TOKEN and run with --user.",
            REFUSED,
        )
    if reply.status != 202:
        raise ReplayError(f"{path.name} was refused: {reply.error_message()}", REFUSED)
    result = reply.json()
    sync_id, status = result.get("syncId", "?"), result.get("status", "?")
    print(f"202 {path.name} -> {sync_id} ({status})")
    if status == "failed":
        raise ReplayError(
            f"{sync_id} was stored but could not be queued; check the worker and Redis.", REFUSED
        )
    return sync_id


def wait_for(api: Api, sync_id: str, timeout: float, sleep: Callable[[float], None]) -> None:
    """Polls `GET /api/sync/{id}` (B4) until done, printing each new log line."""
    shown = 0
    deadline = time.monotonic() + timeout
    while True:
        reply = api.call("GET", f"/api/sync/{sync_id}")
        if reply.status == 401:
            print("  (progress needs a signed-in student: use --user, not RUNWAY_DEVICE_TOKEN)")
            return
        if reply.status == 404:
            print("  (progress is not available from this API; skipping --wait)")
            return
        if reply.status != 200:
            raise ReplayError(f"Reading {sync_id} failed: {reply.error_message()}", REFUSED)
        progress = reply.json()
        lines = progress.get("lines") or []
        for line in lines[shown:]:
            print(f"  {'[x]' if line.get('done') else '[ ]'} {line.get('text', '')}")
        shown = len(lines)
        if progress.get("failed"):
            raise ReplayError(f"{sync_id} failed: {progress.get('headline', '')}", REFUSED)
        if progress.get("done"):
            return
        if time.monotonic() > deadline:
            raise ReplayError(f"{sync_id} was not done after {timeout:g} s.", UNREACHABLE)
        sleep(1.0)


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="replay_sync.py",
        description="Post a recorded synthetic Canvas sync to POST /api/ingest/sync.",
        epilog=(
            "The password is read from RUNWAY_PASSWORD, or a device token from "
            "RUNWAY_DEVICE_TOKEN; never from an argument. Fixtures: "
            + ", ".join(p.name for p in sorted(FIXTURES.glob("sync_*.json")))
        ),
    )
    parser.add_argument(
        "fixture",
        nargs="*",
        help="fixture(s) to post in order: a path, a file name, sync_02, or 02",
    )
    parser.add_argument("--user", metavar="EMAIL", help="the student to sync as")
    parser.add_argument(
        "--story",
        action="store_true",
        help=f"replay {', '.join(STORY)} in order, waiting for Enter before each step",
    )
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="default: %(default)s")
    parser.add_argument("--wait", action="store_true", help="poll each sync until it is done")
    parser.add_argument("--timeout", type=float, default=30.0, help="seconds (default 30)")
    parser.add_argument(
        "--yes", action="store_true", help="in --story, do not wait for Enter between steps"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="check the fixture(s) and print what would be sent; no server needed",
    )
    args = parser.parse_args(argv)
    if args.story and args.fixture:
        parser.error("give fixtures or --story, not both")
    if not args.story and not args.fixture:
        parser.error("give a fixture (for example 02) or --story")
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    return args


def run(
    argv: list[str] | None = None,
    *,
    transport: Transport | None = None,
    env: dict[str, str] | None = None,
    pause: Callable[[str], object] = input,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    args = parse_args(argv)
    env = dict(os.environ) if env is None else env
    names = list(STORY) if args.story else args.fixture
    try:
        fixtures = [(path, read_fixture(path)) for path in map(find_fixture, names)]
        if args.dry_run:
            for path, body in fixtures:
                print(f"{describe(path, body)}; {validate_with_schema(body)}")
            print(f"Would POST {len(fixtures)} sync(s) to {args.base_url}/api/ingest/sync.")
            return OK

        api = Api(check_base_url(args.base_url), transport or urllib_transport(args.timeout))
        get_device_token(api, args.user, env, keep_session=args.wait)
        try:
            for step, (path, body) in enumerate(fixtures, start=1):
                if args.story and not args.yes:
                    pause(f"[{step}/{len(fixtures)}] Press Enter to post {path.name} ")
                sync_id = post_sync(api, path, body)
                if args.wait:
                    wait_for(api, sync_id, args.timeout, sleep)
        finally:
            sign_out(api)
    except ReplayError as error:
        print(f"replay_sync: {error}", file=sys.stderr)
        return error.code
    except (KeyboardInterrupt, EOFError):
        print("\nreplay_sync: stopped.", file=sys.stderr)
        return REFUSED
    return OK


if __name__ == "__main__":
    sys.exit(run())
