"""A text input cell: one line of text, edited in place and kept live both ways.

The text is a :class:`~.._editing.Text` in the cell's own State, unless its
Config points it at another cell (:mod:`.._editing`). Its label is the
cell's name, edited under Config. A change from any tab, any editor of the
same text, or a program shows everywhere.
"""

from __future__ import annotations

import nu
import nustd.ui
from nuspace.specs import CellSpec
from nuverse import installs

from .. import source
from .._editing import ENTRY, Text, editor, state


__all__ = ["CELL", "CONTROL", "out"]


#: The control, in the editor's Field.
CONTROL = ENTRY.control.to(nustd.ui.InputRef.slot())


def _edit(item: Text) -> nu.Nu:
    """The text in the input, both ways."""
    value = item.text
    return CONTROL.set(value.fallback("")) >> nu.ParallelAsync(
        nu.ReactEvery(CONTROL.on_change(), value.set(nu.ToStr(CONTROL))),
        nu.ReactEvery(value.on_change(), CONTROL.set(nu.str(value))),
    )


def out() -> nu.Nu:
    """The text input and its Config, for as long as the cell runs."""
    return nu.tree.strip_forms(editor(state(Text), _edit))


CELL = CellSpec(
    "text_input",
    "Text input",
    description="A line of text, the cell's own or any other's.",
    group="Inputs",
    icon="pen-tool",
    install=installs.cell(source(__name__)),
)
