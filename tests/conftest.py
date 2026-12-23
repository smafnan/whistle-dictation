"""Shared by every test module."""
from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def sand_unless_asked():
    """Every test starts in the sand design, the look that parts built without a controller have.

    The design in use is one value for the whole process; a test that chooses another
    must not change what the next test sees."""
    from whistle import designs, theme

    designs.use("sand")
    yield
    designs.use("sand")
    if theme.active() not in (theme.DARK, theme.LIGHT):  # another design's colours were on
        theme.use(theme.DARK)
