"""Application settings, read from environment variables.

Model settings other than the provider name are read by `app.ai.llm.LLMConfig`.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

DEFAULT_DATABASE_URL = "sqlite:///./runway.db"
DEFAULT_REDIS_URL = "redis://localhost:6379/0"


@dataclass(frozen=True)
class Settings:
    model_provider: Literal["mock", "vertex"] = "mock"
    # The URLs can carry passwords, so they are kept out of repr() and therefore out of logs.
    database_url: str = field(default=DEFAULT_DATABASE_URL, repr=False)
    redis_url: str = field(default=DEFAULT_REDIS_URL, repr=False)
    queue_mode: Literal["inline", "redis"] = "redis"
    # Whether the session cookie is HTTPS-only. Off only for local development over HTTP.
    cookie_secure: bool = True
    # Pins "today" for the read APIs (the seeded demo is as of 2026-11-30). None: the real date.
    today: date | None = None
    # The site's own address, for links in invites ('https://example.com'). Empty: the request's.
    public_url: str = ""
    # Secret mixed into the hashed student ids the admin console shows (B3). Blank: a fixed
    # built-in value, which still hides names but can be brute-forced; set it on a server.
    id_hash_key: str = field(default="", repr=False)
    # Folder holding results.json and cases.jsonl for the admin console. Blank: `eval/` at the
    # repository root (which is `/eval` inside the image, where compose mounts it).
    eval_dir: str = ""

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        """Read settings from `env` (default: the process environment).

        An unset or blank variable takes its default. An unknown value for `MODEL_PROVIDER`,
        `RUNWAY_QUEUE`, `RUNWAY_COOKIE_SECURE` or `RUNWAY_TODAY` raises `ValueError`, so a typo
        stops the app
        at startup.
        """
        e = os.environ if env is None else env

        def read(name: str, default: str) -> str:
            return e.get(name, "").strip() or default

        provider = read("MODEL_PROVIDER", "mock").lower()
        if provider not in ("mock", "vertex"):
            raise ValueError("MODEL_PROVIDER must be 'mock' or 'vertex'")
        queue_mode = read("RUNWAY_QUEUE", "redis").lower()
        if queue_mode not in ("inline", "redis"):
            raise ValueError("RUNWAY_QUEUE must be 'inline' or 'redis'")
        cookie_secure = read("RUNWAY_COOKIE_SECURE", "true").lower()
        if cookie_secure not in ("true", "false"):
            raise ValueError("RUNWAY_COOKIE_SECURE must be 'true' or 'false'")

        today_text = read("RUNWAY_TODAY", "")
        try:
            today = date.fromisoformat(today_text) if today_text else None
        except ValueError:
            raise ValueError("RUNWAY_TODAY must be a date like 2026-11-30") from None

        public_url = read("RUNWAY_PUBLIC_URL", "").rstrip("/")
        if public_url and not public_url.startswith(("http://", "https://")):
            raise ValueError("RUNWAY_PUBLIC_URL must start with http:// or https://")

        return cls(
            model_provider=provider,
            database_url=read("DATABASE_URL", DEFAULT_DATABASE_URL),
            redis_url=read("REDIS_URL", DEFAULT_REDIS_URL),
            queue_mode=queue_mode,
            cookie_secure=cookie_secure == "true",
            today=today,
            public_url=public_url,
            id_hash_key=read("RUNWAY_ID_HASH_KEY", ""),
            eval_dir=read("RUNWAY_EVAL_DIR", ""),
        )
