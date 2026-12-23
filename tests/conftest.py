"""Shared by every test module."""
from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def no_real_downloads(monkeypatch):
    """No test starts the real model downloader or asks the model hub for files.

    The app can start a download by itself, so a test that reaches one by accident must fail
    instead of going online. A test about downloads puts its own stand-in in place."""
    import huggingface_hub

    from whistle import ui

    class NoProcess:
        def __init__(self, *args, **options):
            raise AssertionError("A test reached the real model downloader (whistle.ui.QProcess).")

    def no_hub(*args, **options):
        raise AssertionError("A test reached the model hub (huggingface_hub.snapshot_download).")

    monkeypatch.setattr(ui, "QProcess", NoProcess)
    monkeypatch.setattr(huggingface_hub, "snapshot_download", no_hub)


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
