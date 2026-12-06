"""A date picker cell: one day, a Date item, picked in place and kept live both ways.

The day is a :class:`~nuverse.entities.date.Date` item: the cell's
own ``value`` unless its Config points it elsewhere (:mod:`._editing`). Its
label is the cell's name, edited under Config. Cleared, the date is gone.
"""

from __future__ import annotations

import nu
import nustd.ui
from nuspace.specs import CellSpec
from nuverse import installs

from ...entities.date import Date, iso
from .. import source
from .._editing import ENTRY, Edited, editor


__all__ = ["CELL", "CONTROL", "out"]


#: The control, in the editor's Field.
CONTROL = ENTRY.control.to(nustd.ui.DatePickerRef.slot())


def _edit(edited: Edited[Date]) -> nu.Nu:
    """The item's day in the picker, both ways: cleared (NULL), the date is gone."""
    item = edited.item
    day = nu.Str(CONTROL)
    keep = nu.IfDo(day.is_null(), item.value.erase(), edited.write(item.value.set(day)))
    return CONTROL.set(iso(item)) >> nu.ParallelAsync(
        nu.ReactEvery(CONTROL.on_change(), keep),
        nu.ReactEvery(item.value.on_change(), CONTROL.set(iso(item))),
    )


def out() -> nu.Nu:
    """The date picker and its Config, for as long as the cell runs."""
    return editor(Date, _edit)


CELL = CellSpec(
    "date_picker",
    "Date picker",
    description="A date kept as a date entity, picked from a calendar.",
    group="Inputs",
    icon="calendar",
    install=installs.cell(source(__name__)),
)
