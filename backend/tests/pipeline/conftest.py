"""Fixtures for the S1 tests; the world and helpers are in `tests/pipeline/world.py`."""

import pytest

from tests.pipeline.world import Kit, new_engine


@pytest.fixture
def engine():
    eng = new_engine()
    yield eng
    eng.dispose()


@pytest.fixture
def kit() -> Kit:
    return Kit()
