"""A table cell: one editable grid over the cell's rows, every tab kept live.

The rows are the data: each one a :class:`~nuverse.entities.row.Row`
entity of the cell, by row key, so a search by kind finds them and any
program reads and writes them through the kind's handle
(``nuspace.Cell.from_id(c).entity(Row).get(key)``, ``.add``, ``.update``).
The grid itself is the one exception to writing through the verbs:
``nustd.ui.table.sync`` writes the rows' mapping directly (:func:`rows`). The order, the
columns and the sort are how this grid shows them, view preferences, so
they are the cell's own state (:class:`Sheet`): a row no order names (eg
one a program added) shows last. ``nustd.ui.table.sync`` stores what the
browser asks for and repaints every tab from the store. The cell seeds a
few blank rows the first time it runs.
"""

from __future__ import annotations

import nu
import nuspace
import nustd.kv
import nustd.ui
import nustd.ui.table
from nuspace.kernel.here import here_id
from nuspace.specs import CellSpec, kind_name
from nuspace.utils import Typed
from nuverse import installs

from ...entities.row import Row
from .. import source


__all__ = ["CELL", "COLUMNS", "SEED", "Rows", "Sheet", "View", "out", "rows"]


#: The columns a new table starts with. Stored on first run, edited from then on.
COLUMNS = [
    {"key": "name", "label": "Name"},
    {"key": "notes", "label": "Notes"},
    {"key": "done", "label": "Done", "kind": "bool"},
]

#: The blank rows a new table starts with, by key.
SEED = {f"r{i}": {"name": "", "notes": "", "done": False} for i in (1, 2, 3)}


class Sheet(nu.Shape):
    """A table cell's view of its rows: their order, the columns, the sort, and whether it was seeded."""

    order = nustd.kv.ListRef.slot(str)
    columns = nustd.kv.ListRef.slot(object)
    sort = nustd.kv.ObjectRef.slot()
    seeded = nustd.kv.BoolRef.slot()


class Rows(nu.Shape):
    """A cell's row entities as one typed mapping: what ``nustd.ui.table.sync`` reads and writes.

    ``entries`` is where a cell keeps its entities of a kind, typed by
    :class:`~nuverse.entities.row.Row`, so it is a ref ``sync`` can bracket
    and index (``rows[key].cells``).
    """

    entries = nustd.kv.DictRef.slot(Row)


def rows(cell: nu.StrArg) -> nustd.kv.DictRef:
    """``cell``'s rows: ``State.entities_by_kind["nuverse.Row"].nodes[cell].entries``, typed by :class:`Row`.

    The same entities ``nuspace.Cell.from_id(cell).entity(Row)`` holds, written
    here outside the verbs: the table's named exception.
    """
    return Rows.entries.with_parent(nuspace.State.entities_by_kind[kind_name(Row)].nodes[cell])


class View(nu.Shape):
    """The cell's surface: one table with every request turned on."""

    table = nustd.ui.DataTableRef.slot(
        columns=COLUMNS,
        label="Table",
        selection="multi",
        editable=True,
        addable=True,
        deletable=True,
        draggable=True,
        columns_editable=True,
    )


def out() -> nu.Nu:
    """Seed once, then the grid as the store holds it, for as long as the cell runs."""
    # Both by the running node's id, a read of Here: sync brackets State alone, no Space read.
    held, sheet = rows(here_id()), Typed(nuspace.State.nodes[here_id()], Sheet)
    seed = nu.IfDo(
        sheet.seeded.is_null(),
        nu.Sequential(*(held[k].cells.set(cells) for k, cells in SEED.items()))
        >> sheet.order.set(list(SEED))
        >> sheet.seeded.set(True),
    )
    # sync places its own brackets, on the store its rows root at: State.
    grid = nustd.ui.table.sync(View.table, held, sheet.order, sheet.columns, sort=sheet.sort)
    return nuspace.atomic(seed) >> grid


CELL = CellSpec(
    "table",
    "Table",
    description="An editable data table, each row kept as a row entity of the cell.",
    group="Text",
    icon="table",
    install=installs.cell(source(__name__)),
)
