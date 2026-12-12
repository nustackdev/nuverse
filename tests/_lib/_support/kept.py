"""A plane's kept props as its State holds them: what an install wrote, None where it left one unset."""

from __future__ import annotations

import nu
from nuverse.plane import Kept, state_of


__all__ = ["NOTHING", "kept_props"]

#: A plane whose install wrote no kept prop: a headless one, or one drawn with its preset's defaults.
NOTHING = {"width": None, "editable": None}


def kept_props(plane: nu.StrArg) -> nu.Nu:
    """``{"width", "editable"}`` from ``plane``'s State, each None while unset (its preset's default)."""
    state = state_of(Kept, plane)
    return nu.Dict.of(width=state.width.fallback(None), editable=state.editable.fallback(None))
