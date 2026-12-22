"""The job queue: `enqueue("process_sync", sync_id)`.

A job is a function in `app/workers/jobs.py`, referred to by name, so that this module (and the
app) does not import the jobs or the code behind them until a job actually runs.

`RUNWAY_QUEUE=inline` runs the job at once in the calling process (tests, local work without
Redis). Otherwise the job goes to Redis and the `worker` service runs it:
`rq worker runway --url $REDIS_URL`.
"""

from __future__ import annotations

import importlib
from functools import lru_cache

from redis import Redis
from rq import Queue

from app.config import Settings

QUEUE_NAME = "runway"
JOBS_MODULE = "app.workers.jobs"
# Seconds to wait on Redis before giving up, so a request or health check cannot hang.
REDIS_TIMEOUT_S = 5
# Longest one job may run. RQ's default (180 s) is short for several model calls in one sync.
JOB_TIMEOUT_S = 900


@lru_cache
def _redis(url: str) -> Redis:
    return Redis.from_url(
        url, socket_connect_timeout=REDIS_TIMEOUT_S, socket_timeout=REDIS_TIMEOUT_S
    )


def enqueue(job_name: str, *args) -> None:
    """Run the job `job_name` with `args`, now (inline) or on the worker (Redis).

    Commit any database rows the job reads before calling this. Arguments should be simple
    values such as ids. Inline, an error in the job reaches the caller; through Redis the caller
    only sees errors from queueing it.
    """
    if not job_name.isidentifier():
        raise ValueError("job_name must be a plain function name")
    settings = Settings.from_env()
    if settings.queue_mode == "inline":
        job = getattr(importlib.import_module(JOBS_MODULE), job_name)
        job(*args)
        return
    queue = Queue(QUEUE_NAME, connection=_redis(settings.redis_url))
    queue.enqueue_call(func=f"{JOBS_MODULE}.{job_name}", args=args, timeout=JOB_TIMEOUT_S)


def check_queue(settings: Settings) -> str:
    """For `/health`: "inline", or "ok" if Redis answers. Raises if Redis does not."""
    if settings.queue_mode == "inline":
        return "inline"
    _redis(settings.redis_url).ping()
    return "ok"
