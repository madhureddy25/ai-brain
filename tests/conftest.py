import pytest

from aibrain.testing import Box


@pytest.fixture
def box():
    with Box() as b:
        yield b


@pytest.fixture(scope="module")
def shared():
    """One running brain for tests that do not stop or damage it."""
    with Box() as b:
        b.b = b.brain()
        yield b
