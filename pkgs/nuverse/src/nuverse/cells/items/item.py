"""An item cell: any one item, of any kind, drawn in full by its kind's ``render``.

Its Config says which: the kind, by name, from the installed kinds, the
scope (by id or key) and the item's content key (:mod:`._editing`). Left
as it is, it shows its own cell's ``value`` text item. It only shows: an
editor of the same item edits it, and every change of the item draws it
again.

What it draws is built for the kind when it runs (:class:`._editing.ForKind`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import nu
import nuspace
import nustd.ui
from nuspace.shapes.content import entries
from nuspace.specs import CellSpec
from nuverse import installs

from .. import source
from .._editing import (
    DEFAULT_KIND,
    KIND,
    ROW,
    ROWS,
    TARGET,
    ForKind,
    Viewer,
    kind_of,
    kind_options,
    pointed,
    scoped,
    where,
)


if TYPE_CHECKING:
    from nuspace.shapes.content import Content


__all__ = ["CELL", "out"]


class Which(nustd.ui.Column):
    """Config: which item it shows, the kind, then where the item is, the scope by id or key, a row each."""

    kind = nustd.ui.FieldRef.slot(label="Kind", **ROW)
    level = nustd.ui.FieldRef.slot(label="Scope", **ROW)
    scope = nustd.ui.FieldRef.slot(label="Identity", **ROW)
    key = nustd.ui.FieldRef.slot(label="Key", **ROW)


class Body(nustd.ui.Column):
    # Where the item drawn for its kind lands.
    item = nustd.ui.ColumnRef.slot()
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
    *(BODY.insert(part) for part in ("item", "note")),
)

#: The Config's one section, under the gear.
WHICH = FRAME.config["which"].to(Which.slot(gap=ROWS))

#: The kind select, in the Config.
KINDS = WHICH.kind.control.to(KIND)


def _drawn(kind: type[Content[Any]], node: str, key: str) -> nu.Nu:
    """One item drawn by its kind's ``render``, and again whenever it changes, for as long as it is shown."""
    item = entries(kind, node)[key]
    drawn = kind.render(item)
    # The item's own subtree: a write to any of its fields draws it again.
    return drawn >> nu.ReactEvery(item.on_change(), drawn)


def _shown(held: nu.Nu) -> nu.Nu:
    """The item a target names, drawn, or why it cannot be."""
    kind = kind_of(held)

    def draw(level: str, node: nu.Str, key: nu.Str) -> nu.Nu:
        del level
        built = nu.MEval(ForKind(kind, BODY.item, node, key, build=_drawn))

        def failed(err: nu.Nu) -> nu.Nu:
            return BODY.note.set(nu.Str("Cannot draw this item: ") + nu.str(err))

        return BODY.item.erase() >> BODY.note.erase() >> nu.TryCatch(built, catch=failed)

    def missing(why: nu.Str) -> nu.Nu:
        return BODY.item.erase() >> BODY.note.set(why)

    return pointed(held, draw, missing=missing)


def out() -> nu.Nu:
    """The item and its Config, for as long as the cell runs."""
    asks = {"kind": KINDS, **scoped(WHICH)}
    show, reactions = where(asks, shown={"kind": DEFAULT_KIND})
    kinds = KINDS.set_options(kind_options())
    held = nuspace.atomic(TARGET.fallback({}))
    shown = nu.ReactLatest(TARGET.on_change(), nu.let(_shown, held=held), initial=True)
    return nuspace.bracketed(ORDER >> kinds >> show >> nu.ParallelAsync(shown, *reactions))


CELL = CellSpec(
    "item",
    "Item",
    description="Any one item of any kind, drawn in full, picked under Config.",
    group="Items",
    icon="file-text",
    install=installs.cell(source(__name__)),
)
