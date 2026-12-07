"""What a lens's dropdown lists: a plane's cells, as select options.

Each list is bounded: one page of a plane's cells (:data:`MAX_CELLS`).
Nothing here walks every cell of the space. All are bare reads: their
caller brackets them.
"""

from __future__ import annotations

import nu
import nuspace
from nuspace.shapes import CELL
from nuspace.utils.tree import stamped


__all__ = ["MAX_CELLS", "cell_options", "cell_page", "option"]


#: How many of a plane's cells one dropdown lists, its first ones in order.
MAX_CELLS = 200


def option(id: nu.Nu, name: nu.Nu) -> nu.Dict:
    """A cell or plane as a select option: ``{value: id, label}``, labelled by name, or by id when unnamed."""
    return nu.Dict.of(value=id, label=nu.If(name != "", name, id))


def cell_page(plane: nu.StrArg) -> nu.List:
    """``plane``'s live cells among its first :data:`MAX_CELLS` entries, in order, ``[]`` for no plane.

    One paged read, then a read per entry: its stamp and its kind.
    """
    entries = nuspace.Space.entries[plane].children
    page = nu.List(nu.If(entries.exists(), nu.list(entries.keys(limit=MAX_CELLS)), []))
    live = page.iter().filter(lambda n: nu.Bool(stamped(plane, nu.Str(n))).not_())
    return live.filter(lambda n: nuspace.Space.nodes[nu.Str(n)].kind.fallback("") == CELL).to_list()


def cell_options(plane: nu.StrArg) -> nu.List:
    """``plane``'s first :data:`MAX_CELLS` cells in order, as options. One page, one read per cell listed."""
    listed = cell_page(plane)

    def one(at: nu.Nu) -> nu.Nu:
        cell = nu.Str(at)
        return option(cell, nuspace.Space.entries[plane].children[cell].name.fallback(""))

    return listed.iter().map(one).to_list()
