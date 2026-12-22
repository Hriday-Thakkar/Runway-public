"""A sliding-window limit on sign-in and sign-up attempts.

Kept in memory, so each API process counts on its own and a restart forgets. That is enough for
the demo's single process.
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from app.errors import ApiError

# Keys kept before finished ones are swept out.
SWEEP_AT = 10_000


@dataclass(frozen=True)
class Limit:
    name: str
    attempts: int
    seconds: int


# One address trying one account: guessing a password.
LOGIN_PER_ACCOUNT = Limit("login_account", 10, 15 * 60)
# One address trying many accounts. Higher, because a classroom can share an address.
LOGIN_PER_ADDRESS = Limit("login_address", 50, 15 * 60)
REGISTER_PER_ADDRESS = Limit("register_address", 20, 60 * 60)
# Accepting an invite: the token is the credential, so guessing is counted per address.
INVITE_PER_ADDRESS = Limit("invite_address", 20, 15 * 60)
# What a person can send: invites by a student, notes by a supporter (per signed-in user).
INVITES_PER_USER = Limit("invite_user", 20, 60 * 60)
NOTES_PER_USER = Limit("note_user", 30, 60 * 60)
# Study Buddy messages: each one is a model call (per signed-in student).
BUDDY_PER_USER = Limit("buddy_user", 60, 60 * 60)


class RateLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        # key -> (window length, times of the attempts still inside it)
        self._hits: dict[tuple[str, str], tuple[int, deque[float]]] = {}

    def hit(self, limit: Limit, key: str) -> None:
        """Count one attempt. Raises 429 with `Retry-After` once the limit is used up."""
        with self._lock:
            now = self._clock()
            if len(self._hits) >= SWEEP_AT:
                self._sweep(now)
            _, times = self._hits.setdefault((limit.name, key), (limit.seconds, deque()))
            while times and times[0] <= now - limit.seconds:
                times.popleft()
            if len(times) >= limit.attempts:
                wait = max(1, math.ceil(times[0] + limit.seconds - now))
                raise ApiError(
                    429,
                    "rate_limited",
                    "Too many attempts. Try again later.",
                    headers={"Retry-After": str(wait)},
                )
            times.append(now)

    def reset(self, limit: Limit, key: str) -> None:
        with self._lock:
            self._hits.pop((limit.name, key), None)

    def _sweep(self, now: float) -> None:
        for key, (seconds, times) in list(self._hits.items()):
            if not times or times[-1] <= now - seconds:
                del self._hits[key]
