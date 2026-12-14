"""A table cell: one editable grid over the cell's rows, every tab kept live.

The rows, their order, the columns and the sort are the cell's own State,
one :class:`Sheet` (the layout ``nustd.ui.table.sync`` documents), so any
program reads and writes them through the cell
(``nuspace.Cell.from_id(c).state(Sheet).rows[key]``). A row no order names
(eg one a program added) shows last. ``nustd.ui.table.sync`` stores what
the browser asks for and repaints every tab from the store. The cell seeds
a few blank rows the first time it runs.
"""

from __future__ import annotations

import nu
import nuspace
import nustd.kv
import nustd.ui
import nustd.ui.table
from nuspace.kernel.here import here_id
from nuspace.specs import CellSpec
from nuverse import installs

from .. import source


__all__ = ["CELL", "COLUMNS", "SEED", "Sheet", "View", "out"]


#: The columns a new table starts with. Stored on first run, edited from then on.
COLUMNS = [
    {"key": "name", "label": "Name"},
    {"key": "notes", "label": "Notes"},
    {"key": "done", "label": "Done", "kind": "bool"},
]

#: The blank rows a new table starts with, by key.
SEED = {f"r{i}": {"name": "", "notes": "", "done": False} for i in (1, 2, 3)}


class Sheet(nu.Shape):
    """A table cell's State: its rows by key, their order, the columns, the sort, and whether it was seeded."""

    rows = nustd.kv.DictRef.slot(nustd.ui.table.Row)
    order = nustd.kv.ListRef.slot(str)
    columns = nustd.kv.ListRef.slot(object)
    sort = nustd.kv.ObjectRef.slot()
    seeded = nustd.kv.BoolRef.slot()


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
    # The cell's State by the running node's id, a read of Here, not a resolved
    # path (``Cell.state``): sync brackets State alone, no Space read.
    sheet = nuspace.State.nodes[here_id()].to(nustd.kv.ShapeRef.slot(Sheet))
    seed = nu.IfDo(
        sheet.seeded.is_null(),
        nu.Sequential(*(sheet.rows[k].cells.set(cells) for k, cells in SEED.items()))
        >> sheet.order.set(list(SEED))
        >> sheet.seeded.set(True),
    )
    # sync places its own brackets, on the store its rows root at: State.
    grid = nustd.ui.table.sync(View.table, sheet.rows, sheet.order, sheet.columns, sort=sheet.sort)
    return nu.tree.strip_forms(nuspace.atomic(seed) >> grid)


CELL = CellSpec(
    "table",
    "Table",
    description="An editable data table, its rows kept in the cell's State.",
    group="Text",
    icon="table",
    install=installs.cell(source(__name__)),
)
