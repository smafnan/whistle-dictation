"""The designs the app can wear: one window and one pill, four looks.

A design gives the colours for everything the style sheet draws. It may also give a
painted home scene, a pill, a navigation line, buttons, a key and a mark; what it leaves
out is drawn the way the sand design draws it. The window, the pill and the controls ask
`active()` what to wear, and the controller chooses with `use()`.

Until `use()` is called the sand design is on: that is the look every part had before
there was a choice, and what code that never asks for a design gets.
"""
from __future__ import annotations

from .base import Design, Facts, NavLook, PillFacts, PillLook, Scene

__all__ = ["DEFAULT", "ORDER", "Design", "Facts", "NavLook", "PillFacts", "PillLook", "Scene", "active", "every",
           "get", "use"]

ORDER = ("chrome", "departures", "terminal", "sand")  # as the menu lists them
DEFAULT = "sand"  # the look of 0.7.0; the other three are chosen by hand

_loaded: dict[str, Design] = {}
_active = "sand"


def get(name: str) -> Design:
    """The design called `name`; an unknown name gives the default one."""
    if name not in ORDER:
        name = DEFAULT
    if name not in _loaded:
        # Plain imports, so that the frozen build finds the modules.
        if name == "chrome":
            from . import chrome as module
        elif name == "departures":
            from . import departures as module
        elif name == "terminal":
            from . import terminal as module
        else:
            from . import sand as module
        _loaded[name] = module.DESIGN
    return _loaded[name]


def every() -> list[Design]:
    return [get(name) for name in ORDER]


def use(name: str) -> Design:
    """Wear the design called `name` from now on."""
    global _active
    design = get(name)
    _active = design.id
    return design


def active() -> Design:
    return get(_active)
