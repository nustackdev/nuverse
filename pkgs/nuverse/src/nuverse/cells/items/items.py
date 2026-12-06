"""An items cell: every item of one kind in one cell, listed, opened, added and removed.

Its Config says which: the kind, by name, from the installed kinds, and
the path of the cell holding them (:mod:`._editing`). Left as it is, it
lists its own cell's text items, in an Items card. Each item is a line
drawn with its kind's ``render_hit``, with Open and Remove, keyed by its
key. Add adds an empty one (``add``) under a fresh, time ordered key
(``nuspace.utils.MintId``) and opens it; Remove removes it (``remove``).
The item open is drawn in full with ``render``, in a card of its own.
Editing is an editor cell's, pointed at the item by its path and key.
Which item is open is the cell's own state; the items are everyone's.

What it draws is built for the kind when it runs (:class:`._editing.ForKind`),
on the kind's handle at the cell; it watches the items as the node holds
them (:func:`~nuspace.entity.entries`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
import nuspace
import nustd.kv
import nustd.ui
from nuspace.entity import EntityHandle, entries
from nuspace.specs import CellSpec
from nuspace.utils import MintId
from nuverse import installs

from .. import source
from .._editing import (
    DEFAULT_KIND,
    KIND,
    PATH,
    ROW,
    ROWS,
    TARGET,
    ForKind,
    Viewer,
    kind_of,
    kind_options,
    landed,
    pointed,
    where,
)


if TYPE_CHECKING:
    from nuspace.entity import Entity


__all__ = ["CELL", "OPENED", "Open", "out"]


class Open(nu.Shape):
    """Which item the cell has open, by key. ``""`` or missing: none."""

    opened = nustd.kv.StrRef.slot()


#: The running cell's open item (:class:`Open`).
OPENED = nuspace.Cell.from_entry(nuspace.Here.cell).state(Open).opened


class Which(nustd.ui.Column):
    """Config: whose items it lists, the kind, then the path of the cell holding them."""

    kind = nustd.ui.FieldRef.slot(label="Kind", **ROW)
    path = nustd.ui.FieldRef.slot(label="Path", **ROW)


class Body(nustd.ui.Column):
    # The Items card: the listing built for the kind lands in it.
    listing = nustd.ui.CardRef.slot(title="Items")
    note = nustd.ui.TextRef.slot()


class Frame(Viewer):
    """Its :class:`Body`, growing, beside the gear its Config opens from."""

    body = Body.slot(gap=3)


class View(nu.Shape):
    """The cell's root: its :class:`Frame`."""

    frame = Frame.slot(gap=2, align="start", grow={"body": 1})


#: The body beside its gear.
FRAME = View.frame

#: The running cell's surface.
BODY = FRAME.body


#: The body's parts in the order they draw, whichever is written first.
ORDER = nu.Sequential(
    *(FRAME.insert(part) for part in ("body", "config")),
    *(BODY.insert(part) for part in ("listing", "note")),
)

#: The Config's one section, under the gear.
WHICH = FRAME.config["which"].to(Which.slot(gap=ROWS))

#: The kind select, in the Config.
KINDS = WHICH.kind.control.to(KIND)


class Line(nustd.ui.Row):
    """One item: its hit, then what can be done with it."""

    # Where the item's hit lands.
    hit = nustd.ui.ColumnRef.slot()
    open = nustd.ui.ButtonRef.slot(label="Open", variant="ghost", size="sm")
    delete = nustd.ui.ButtonRef.slot(label="Remove", icon="trash-2", variant="ghost", size="sm")


class Listing(nu.Shape):
    """What the listing draws in the Items card: Add on its header, then the lines and the item open."""

    actions = nustd.ui.ButtonRef.slot(label="Add", icon="plus", variant="secondary", size="sm")
    empty = nustd.ui.EmptyStateRef.slot()
    # One line per item, keyed by its key at the node.
    lines = nustd.ui.ColumnRef.slot(Line.slot(gap=2, align="center", grow={"hit": 1}), gap=1)
    opened = nustd.ui.CardRef.slot(variant="outline")


def _listing(kind: type[Entity], node: str) -> nu.Nu:
    """One cell's items of ``kind``: the lines, Add, and the item open, for as long as it is shown."""
    held = EntityHandle(kind, node)
    # Watched as the node holds them: one subtree.
    items = entries(kind, node)
    keys = nuspace.atomic(held.keys())
    lines, opened = Listing.lines, Listing.opened

    def hit(found: nu.Nu) -> nu.Nu:
        key = nu.Str(found)
        line = lines[key]
        drawn = landed(kind.render_hit(held.get(key)), line.hit)
        return drawn >> line.open.init() >> line.delete.init()

    def hits(got: nu.Nu) -> nu.Nu:
        return nu.ForEachDo(nu.List(got), hit)

    def drawn(got: nu.Nu) -> nu.Nu:
        none = Listing.empty.set(label="No items yet", description="Add one.")
        # Lines of items gone dropped, new ones drawn, all in the order the keys sort.
        return (
            Listing.actions.init()
            >> lines.keep(got)
            >> hits(got)
            >> lines.set_order(got)
            >> nu.IfDo(nu.List(got).len() == 0, none, Listing.empty.erase())
        )

    def acts(found: nu.Nu) -> nu.Nu:
        key = nu.Str(found)
        line = lines[key]
        shut = nu.IfDo(OPENED.fallback("") == key, OPENED.set(""))
        # Removed already (a second click, another tab): only shut.
        gone = nu.IfDo(held.get(key).exists(), held.remove(key)) >> shut
        return nu.ParallelAsync(
            nu.ReactEvery(line.open.on_click(), OPENED.set(key)),
            nu.ReactEvery(line.delete.on_click(), nuspace.atomic(gone)),
        )

    def listed(got: nu.Nu) -> nu.Nu:
        return drawn(got) >> nu.ForEachParAsync(nu.List(got), acts)

    def detail(at: nu.Nu) -> nu.Nu:
        key = nu.Str(at)
        item = held.get(key)
        view = landed(kind.render(item), opened)
        there = nuspace.atomic(items.contains(key))
        shown = opened.set_title(key) >> view >> nu.ReactEvery(item.on_change(), view)
        return opened.erase() >> nu.IfDo((key != "").and_(there), shown)

    def add(minted: nu.Nu) -> nu.Nu:
        # Added empty, the item is there at once: listed before any of it is set.
        key = nu.Str(minted)
        return nuspace.atomic(held.add({}, key=key) >> OPENED.set(key))

    return nu.ParallelAsync(
        # Items made or removed: the lines kept in step, each with its buttons.
        nu.ReactLatest(items.on_children_change(), nu.let(listed, got=keys), initial=True),
        # An item edited: the hits again, the lines kept.
        nu.ReactEvery(items.on_change(), nu.let(hits, got=keys)),
        # A time ordered key: a cell's keys sort the way its items were added.
        nu.ReactEvery(Listing.actions.on_click(), nu.let(add, minted=MintId("i"))),
        nu.ReactLatest(
            OPENED.on_change(), nu.let(detail, at=nuspace.atomic(OPENED.fallback(""))), initial=True
        ),
    )


def _shown(held: nu.Nu) -> nu.Nu:
    """The listing for the kind and cell a target names, or why there is none."""
    kind = kind_of(held)

    def listed(node: nu.Str, _: nu.Str) -> nu.Nu:
        built = nu.MEval(ForKind(kind, BODY.listing, node, build=_listing))

        def failed(err: nu.Nu) -> nu.Nu:
            return BODY.note.set(nu.Str("Cannot list these items: ") + nu.str(err))

        return BODY.listing.erase() >> BODY.note.erase() >> nu.TryCatch(built, catch=failed)

    def missing(why: nu.Str) -> nu.Nu:
        return BODY.listing.erase() >> BODY.note.set(why)

    return pointed(held, listed, missing=missing)


def out() -> nu.Nu:
    """The items and their Config, for as long as the cell runs."""
    show, reactions = where(
        {"kind": KINDS, "path": WHICH.path.control.to(PATH)}, shown={"kind": DEFAULT_KIND}
    )
    kinds = KINDS.set_options(kind_options())
    held = nuspace.atomic(TARGET.fallback({}))
    shown = nu.ReactLatest(TARGET.on_change(), nu.let(_shown, held=held), initial=True)
    return nuspace.bracketed(ORDER >> kinds >> show >> nu.ParallelAsync(shown, *reactions))


CELL = CellSpec(
    "items",
    "Items",
    description="Every entity of one kind in one cell: open, add and remove them.",
    group="Items",
    icon="list-checks",
    install=installs.cell(source(__name__)),
)
