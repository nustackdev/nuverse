"""A text editor cell: one editable markdown surface over a Text item, kept live both ways.

Registered as ``nuverse.text``, a ``prose`` Cell and that class's default:
typing on a plane's input line starts one, and its cells are written like a
document. The class holds it to one markdown document and a markdown value,
so it draws the surface alone, no Config:
it edits the cell's own ``value``, a
:class:`~nuverse.entities.text.Text` item, unless a program points
it at another cell's path or key through its :class:`~._editing.Target`.
"""

from __future__ import annotations

import nu
import nuspace
import nustd.ui
from nuspace.specs import CellSpec
from nuverse import installs

from ...entities.text import Text
from .. import source
from .._editing import Edited, editing


__all__ = ["CELL", "out"]


def _edit(edited: Edited[Text]) -> nu.Nu:
    """The item's markdown on the surface, both ways."""
    text, body = edited.item.value, nustd.ui.MarkdownRef("text")
    return (
        body.set(text.fallback(""))
        >> body.set_readonly(False)
        >> nu.ParallelAsync(
            # This tab typed: keep it. Every other tab, and every program
            # reading the text, hears it through the store.
            nu.ReactEvery(body.on_change(), edited.write(text.set(nu.Str(body)))),
            # The send key (shift+Enter): keep the text it sent, as typed.
            nu.ReactEvery(
                body.on_submit(), lambda sub: edited.write(text.set(nu.Str(sub["value"])))
            ),
            # Somebody else typed, or a program set it: show it. The echo
            # back to the author is a no-op, the text is already what it says.
            nu.ReactEvery(text.on_change(), body.set(nu.str(text))),
        )
    )


def out() -> nu.Nu:
    """The editor over the cell's item, for as long as the cell runs."""
    # Brackets placed per step: each read and each keystroke's write is its own.
    return nuspace.bracketed(editing(Text, _edit))


CELL = CellSpec(
    "text",
    "Prose",
    description="Text a person reads and edits, markdown kept as a text entity.",
    group="Text",
    icon="type",
    tags=("default-for-prose",),
    install=installs.cell(source(__name__), classes=("prose", "web")),
)
