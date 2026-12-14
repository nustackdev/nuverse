"""A date picker cell: one day, picked in place and kept live both ways.

The day is a :class:`~.._editing.Date` in the cell's own State, unless its
Config points it at another cell (:mod:`.._editing`). Its label is the cell's name, edited under Config. Cleared, the date is gone.
"""

from __future__ import annotations

import nu
import nustd.ui
from nuspace.specs import CellSpec
from nuverse import installs

from .. import source
from .._editing import ENTRY, Date, editor, state


__all__ = ["CELL", "CONTROL", "iso", "out"]


#: The control, in the editor's Field.
CONTROL = ENTRY.control.to(nustd.ui.DatePickerRef.slot())


def iso(item: Date) -> nu.Str:
    """The date as ISO ``YYYY-MM-DD``, ``""`` before one is set."""
    return nu.Str(nu.If(item.date.exists(), nu.ToStr(item.date), ""))


def _edit(item: Date) -> nu.Nu:
    """The day in the picker, both ways: cleared (NULL), the date is gone."""
    day = nu.Str(CONTROL)
    keep = nu.IfDo(day.is_null(), item.date.erase(), item.date.set(day))
    return CONTROL.set(iso(item)) >> nu.ParallelAsync(
        nu.ReactEvery(CONTROL.on_change(), keep),
        nu.ReactEvery(item.date.on_change(), CONTROL.set(iso(item))),
    )


def out() -> nu.Nu:
    """The date picker and its Config, for as long as the cell runs."""
    return nu.tree.strip_forms(editor(state(Date), _edit))


CELL = CellSpec(
    "date_picker",
    "Date picker",
    description="A date, picked from a calendar.",
    group="Inputs",
    icon="calendar",
    install=installs.cell(source(__name__)),
)
