"""The ``planes`` Plane: the space's planes by spec, and the planes at its top, live.

Two cells, each drawn again when what it shows changed. Neither lists the
whole space: a space may hold any number of planes, so each reads an index
or one level of the tree, a page at a time.

- ``by_spec``: one row per spec planes were made from, off
  ``Space.indexes.by_spec``: how many, and the newest. Cell specs share
  that index, so a spec shows only once a plane was made from it.
- ``planes``: the planes right under root, the first :data:`PAGE`, with
  their spec, whether they are system planes, and how many cells and planes
  each holds. Drawn whole when root's list of children changes (a name
  included); a shown plane's row alone when its own list of children or
  its icon changes, so its wakes follow what it shows, not the whole space.

A count reads every entry of its plane, live or removed: a plane's direct
children are its own to list, never the space. The
cells are shims (:func:`~nuverse.planes.shim`): :func:`by_spec` and
:func:`listing` here are their code.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
import nuspace
import nuspace.web as web
import nustd.ui
from nuspace import shapes
from nuspace.shapes import ROOT
from nuspace.specs import PlaneSpec
from nuspace.utils.tree import stamped
from nuverse import installs
from nuverse.plane import DocPlane
from nuverse.planes import shim
from nuverse.planes.runs import count_column, id_column, ids


if TYPE_CHECKING:
    from collections.abc import Callable


__all__ = [
    "BY_SPEC",
    "PAGE",
    "PLANE",
    "SPEC_TABLE",
    "TABLE",
    "TABLE_REF",
    "BySpec",
    "Listing",
    "by_spec",
    "draw_by_spec",
    "draw_listing",
    "listing",
    "row",
]


#: The most ids one read takes: rows in a table, ids behind a count.
PAGE = 100

SPECS = nuspace.Space.indexes.by_spec

LINK = nustd.ui.PageLinkRef.slot(variant="inline")


# --- by spec -----------------------------------------------------------------------------


class BySpec(nu.Shape):
    """The ``by_spec`` cell's root: a titled Card holding the table."""

    specs = nustd.ui.CardRef.slot(title="By spec", subtitle="How many planes each spec made")


SPEC_TABLE = BySpec.specs[0].to(
    nustd.ui.DataTableRef.slot(
        columns=[
            {"key": "spec", "label": "Spec", "sortable": False},
            count_column("planes", "Planes"),
            {"key": "newest", "label": "Newest", "cell": LINK, "sortable": False},
        ],
        row_key="spec",
        label="Planes by spec",
    )
)


def _is(kind: str) -> Callable[[nu.Nu], nu.Bool]:
    return lambda n: nu.Bool(nuspace.Space.nodes[nu.Str(n)].kind.fallback("") == kind)


def _spec_row(at: nu.ObjectRef) -> nu.List:
    """``[made planes, row]``: whether the spec made any plane, and its row."""
    spec = nu.Str(at)
    # Newest first, one page: the planes still in the space, removed ones and cells skipped.
    newest = nu.List(SPECS[spec].ids.reversed_keys(limit=PAGE + 1))
    planes = newest.iter().filter(_is(shapes.PLANE)).to_list()
    there = planes.iter().filter(lambda p: nuspace.cell.exists(nuspace.Cell.from_id(p))).to_list()
    # A capped count is a label, not a number.
    count = nu.If(newest.len() > PAGE, nu.str(PAGE) + "+", nu.str(there.len()))
    last = nu.If(there.len() > 0, web.plane_link(nu.Str(there[0])), "")
    return nu.List.of(planes.len() > 0, nu.Dict.of(spec=spec, planes=count, newest=last))


def draw_by_spec() -> nu.Nu:
    """Read the specs once and draw the table."""
    rows = (
        ids(SPECS)
        .iter()
        .map(_spec_row)
        .filter(lambda r: nu.Bool(nu.List(r)[0]))
        .map(lambda r: nu.List(r)[1])
        .to_list()
    )
    return nu.let(lambda held: SPEC_TABLE.set_rows(held), held=nuspace.atomic(rows))


def by_spec(plane: nu.StrArg) -> nu.Nu:
    """The ``by_spec`` cell: drawn again when a plane is made from a spec, or one is removed."""
    changes = [
        SPECS.on_descendants_change("*", "ids", "*"),
        nuspace.Space.removed.on_children_change(),
    ]
    return nu.Reconcile(nuspace.atomic(nu.OnAny(*changes)), draw_by_spec())


# --- the top planes ----------------------------------------------------------------------


class Listing(nu.Shape):
    """The ``planes`` cell's root: a titled Card holding the table."""

    planes = nustd.ui.CardRef.slot(
        title="Top planes", subtitle=f"Right under the root, {PAGE} at most"
    )


TABLE_REF = Listing.planes[0].to(
    nustd.ui.DataTableRef.slot(
        columns=[
            {"key": "name", "label": "Name", "cell": LINK, "wrap": "nowrap", "sortable": False},
            {"key": "spec", "label": "Spec", "sortable": False},
            {
                "key": "system",
                "label": "System",
                "cell": nustd.ui.BadgeRef.slot(variant="secondary", size="sm"),
                "sortable": False,
            },
            count_column("cells", "Cells"),
            count_column("planes", "Planes"),
            id_column("id", "ID"),
        ],
        row_key="id",
        label="Top planes",
    )
)


def _live(container: nu.StrArg, kind: str, limit: int | None) -> tuple[nu.List, nu.List]:
    """``container``'s first ``limit`` entries (every one for None), and the live ones of ``kind`` among them. A read."""
    children = nuspace.Space.entries[container].children
    keys = children.keys() if limit is None else children.keys(limit=limit)
    page = nu.List(nu.list(keys))
    kept = page.iter().filter(lambda n: nu.Bool(stamped(container, nu.Str(n))).not_())
    return page, kept.filter(_is(kind)).to_list()


def _counted(p: nu.Str, kind: str) -> nu.Nu:
    # How many live children of a kind a plane holds: its direct children, every one.
    return nu.str(_live(p, kind, None)[1].len())


def row(p: nu.Str) -> nu.Dict:
    """Plane ``p``'s row in the top planes table. A read."""
    plane = nuspace.Space.nodes[p]
    return nu.Dict.of(
        name=web.plane_link(p),
        spec=plane.spec.fallback(""),
        system=nu.If(plane.system.fallback(False), "system", ""),
        cells=_counted(p, shapes.CELL),
        planes=_counted(p, shapes.PLANE),
        id=p,
    )


def _top() -> nu.Nu:
    # What the table shows: the live planes right under root, among its first PAGE entries.
    return _live(ROOT, shapes.PLANE, PAGE)[1]


def draw_listing() -> nu.Nu:
    """Read the top planes once and draw the table."""
    rows = nu.List(_top()).iter().map(lambda at: row(nu.Str(at))).to_list()
    return nu.let(lambda held: TABLE_REF.set_rows(held), held=nuspace.atomic(rows))


def _follow(at: nu.ObjectRef) -> nu.Nu:
    # One shown plane's row again, in place, when its counts or its icon move. Event: the
    # whole table drew every row at bind, a level arm would ship each one a second time.
    p = nu.Str(at)
    again = nu.let(lambda r: TABLE_REF.set_row(p, r), r=nuspace.atomic(row(p)))
    change = nu.OnAny(nuspace.plane.on_children_change(p), nuspace.Space.nodes[p].icon.on_change())
    return nu.ReactEvery(nuspace.atomic(change), lambda _: again)


def listing(plane: nu.StrArg) -> nu.Nu:
    """The ``planes`` cell: the top planes, whole when root's list moves, a row when its own list or icon does.

    Root's list moves on a child added, removed, restored or transferred, a
    reorder, or a rename (the rows show names).
    """
    entries = nuspace.Space.entries[ROOT].children
    listed = nuspace.atomic(
        nu.OnAny(
            nuspace.plane.on_children_change(ROOT),
            entries.on_order_change(),
            entries.on_descendants_change("*", "name"),
        )
    )
    return nu.ParallelAsync(
        nu.Reconcile(listed, draw_listing()),
        nu.ReconcileLatestEach(nuspace.atomic(_top()), listed, _follow),
    )


BY_SPEC = shim("planes", "by_spec")
TABLE = shim("planes", "listing")


PLANE = PlaneSpec(
    "planes",
    "Planes",
    group="System",
    icon="layers",
    description="The planes by spec, and the planes at the top, kept live.",
    install=installs.plane(DocPlane, cells=(("by_spec", BY_SPEC), ("planes", TABLE))),
)
