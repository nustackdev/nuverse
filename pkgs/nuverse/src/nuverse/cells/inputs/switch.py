"""A switch cell: one on or off, a Flag item, flipped in place and kept live both ways.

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
CONTROL = ENTRY.control.to(nustd.ui.SwitchRef.slot())


def _edit(edited: Edited[Flag]) -> nu.Nu:
    """The item's on or off in the switch, both ways."""
    value = edited.item.value
    return CONTROL.set(value.fallback(False)) >> nu.ParallelAsync(
        nu.ReactEvery(CONTROL.on_change(), edited.write(value.set(nu.ToBool(CONTROL)))),
        nu.ReactEvery(value.on_change(), CONTROL.set(value)),
    )


def out() -> nu.Nu:
    """The switch and its Config, for as long as the cell runs."""
    return editor(Flag, _edit)


CELL = CellSpec(
    "switch",
    "Switch",
    description="An on or off kept as a flag entity, the cell's own or any other.",
    group="Inputs",
    icon="toggle-right",
    install=installs.cell(source(__name__)),
)
