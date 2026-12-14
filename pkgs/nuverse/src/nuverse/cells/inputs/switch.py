"""A switch cell: one on or off, flipped in place and kept live both ways.

The on or off is a :class:`~.._editing.Flag` in the cell's own State,
unless its Config points it at another cell (:mod:`.._editing`). Its label is the cell's name, edited under Config.
"""

from __future__ import annotations

import nu
import nustd.ui
from nuspace.specs import CellSpec
from nuverse import installs

from .. import source
from .._editing import ENTRY, Flag, editor, state


__all__ = ["CELL", "CONTROL", "out"]


#: The control, in the editor's Field.
CONTROL = ENTRY.control.to(nustd.ui.SwitchRef.slot())


def _edit(item: Flag) -> nu.Nu:
    """The on or off in the switch, both ways."""
    value = item.flag
    return CONTROL.set(value.fallback(False)) >> nu.ParallelAsync(
        nu.ReactEvery(CONTROL.on_change(), value.set(nu.ToBool(CONTROL))),
        nu.ReactEvery(value.on_change(), CONTROL.set(value)),
    )


def out() -> nu.Nu:
    """The switch and its Config, for as long as the cell runs."""
    return nu.tree.strip_forms(editor(state(Flag), _edit))


CELL = CellSpec(
    "switch",
    "Switch",
    description="An on or off, the cell's own or any other's.",
    group="Inputs",
    icon="toggle-right",
    install=installs.cell(source(__name__)),
)
