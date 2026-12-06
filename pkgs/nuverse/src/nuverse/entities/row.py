"""Row: one table row any cell keeps, found by the words in its cells.

A table cell keeps each of its rows as an item of its own, by row key.
"""

from __future__ import annotations

import json

import nu
import nuspace
import nustd.ui
import nustd.ui.table
from nu.lang import NULL
from nu.lang.sentinels import UNSET, Unset
from nuspace.entity import TEXT_INPUT, SearchField
from nuspace.specs import EntitySpec

from .text import matches


__all__ = ["ENTITY", "SEPARATOR", "Cells", "Line", "Row", "line"]


#: What stands between two cells of a row drawn on one line.
SEPARATOR = " · "


def _line(cells: dict) -> str:
    shown = (str(v).strip() for v in cells.values() if not isinstance(v, bool))
    return SEPARATOR.join(v for v in shown if v)


#: A row's cells on one line: the texts and numbers, :data:`SEPARATOR` between.
#: A tick box says nothing without its column, so it is left out.
Line = nu.host(_line, name="RowLine")

#: A row's cells as JSON, what its form edits.
Cells = nu.host(lambda cells: json.dumps(cells, ensure_ascii=False), name="RowCells")


class Row(nuspace.Entity, nustd.ui.table.Row, name="nuverse.Row"):
    """The row kind: its cells by column key, matched by the words in any of them, drawn on one line.

    The table preset's row as is, so the items a table keeps are the rows
    its grid syncs (``nustd.ui.table.sync``).
    """

    @classmethod
    def match(cls, item: Row, *, text: nu.StrArg | Unset = UNSET) -> nu.Bool:
        """Whether ``text`` stands in any cell as whole words, ignoring case.

        Asked nothing, every row holding a cell. A row never written is
        nothing to find.
        """
        cells = _cells(item)
        if text is UNSET:
            return nu.Bool(cells.len() > 0)
        return nu.Bool(cells.values().iter().map(lambda v: matches(nu.ToStr(v), text)).any())

    @classmethod
    def search_fields(cls) -> list[SearchField]:
        """The words to find in any cell."""
        return [SearchField("text", TEXT_INPUT, "Text")]

    @classmethod
    def repr(cls, item: Row) -> nu.Str:
        """The row's cells on one line (see :data:`Line`)."""
        return line(item)

    @classmethod
    def render(cls, item: Row) -> nu.Nu:
        """The row's cells on one line."""
        return nustd.ui.TextRef("view").set(line(item))

    @classmethod
    def render_form(cls, item: Row = NULL) -> nu.Nu:
        """The row's cells as JSON in a text area, ``{}`` for a new one: a row's columns are its table's."""
        cells = "{}" if item is NULL else nu.Str(Cells(_cells(item)))
        return nustd.ui.TextAreaRef("form").set(cells)


def _cells(item: Row) -> nu.Dict:
    """The row's cells by column key, ``{}`` for a row never written."""
    return nu.Dict(nu.Dict(item.cells.extract()).fallback({}))


def line(item: Row) -> nu.Str:
    """The row's cells on one line (see :data:`Line`)."""
    return nu.Str(Line(_cells(item)))


#: The spec nuverse registers the kind with, as ``nuverse.Row``.
ENTITY = EntitySpec(Row, description="A table row, found by the words in its cells.")
