"""A checkbox cell: one on or off, ticked in place and kept live both ways.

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
CONTROL = ENTRY.control.to(nustd.ui.CheckboxRef.slot())


def _edit(item: Flag) -> nu.Nu:
    """The on or off in the checkbox, both ways."""
    value = item.flag
    return CONTROL.set(value.fallback(False)) >> nu.ParallelAsync(
        nu.ReactEvery(CONTROL.on_change(), value.set(nu.ToBool(CONTROL))),
        nu.ReactEvery(value.on_change(), CONTROL.set(value)),
    )


def out() -> nu.Nu:
    """The checkbox and its Config, for as long as the cell runs."""
    return nu.tree.strip_forms(editor(state(Flag), _edit))


CELL = CellSpec(
    "checkbox",
    "Checkbox",
    description="An on or off, the cell's own or any other's.",
    group="Inputs",
    icon="square-check-big",
    install=installs.cell(source(__name__)),
)
