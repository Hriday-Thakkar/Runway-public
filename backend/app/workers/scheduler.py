"""The `scheduler` service: a placeholder with no timed jobs yet.

It logs one line and waits until it is stopped. Run it with `python -m app.workers.scheduler`.
"""

from __future__ import annotations

import logging
import signal
import threading

log = logging.getLogger("app.workers.scheduler")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    stop = threading.Event()
    # `docker compose stop` sends SIGTERM, which the first process in a container ignores
    # unless it handles it.
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())
    log.info("scheduler started; no timed jobs yet")
    stop.wait()
    log.info("scheduler stopped")


if __name__ == "__main__":
    main()
