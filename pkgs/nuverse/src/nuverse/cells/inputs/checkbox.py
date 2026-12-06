"""A checkbox cell: one on or off, a Flag item, ticked in place and kept live both ways.

The on or off is a :class:`~nuverse.entities.flag.Flag` item: the
cell's own ``value`` unless its Config points it elsewhere
(:mod:`._editing`). Its label is the cell's name, edited under Config.
"""

from __future__ import annotations

import nu
import nustd.ui
from nuspace.specs import CellSpec
from nuverse import installs

from ...entities.flag import Flag
from .. import source
from .._editing import ENTRY, Edited, editor


__all__ = ["CELL", "CONTROL", "out"]


#: The control, in the editor's Field.
CONTROL = ENTRY.control.to(nustd.ui.CheckboxRef.slot())


def _edit(edited: Edited[Flag]) -> nu.Nu:
    """The item's on or off in the checkbox, both ways."""
    value = edited.item.value
    return CONTROL.set(value.fallback(False)) >> nu.ParallelAsync(
        nu.ReactEvery(CONTROL.on_change(), edited.write(value.set(nu.ToBool(CONTROL)))),
        nu.ReactEvery(value.on_change(), CONTROL.set(value)),
    )


def out() -> nu.Nu:
    """The checkbox and its Config, for as long as the cell runs."""
    return editor(Flag, _edit)


CELL = CellSpec(
    "checkbox",
    "Checkbox",
    description="An on or off kept as a flag entity, the cell's own or any other.",
    group="Inputs",
    icon="square-check-big",
    install=installs.cell(source(__name__)),
)
