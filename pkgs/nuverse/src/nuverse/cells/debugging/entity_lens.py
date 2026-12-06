"""An entity lens: one cell's entities, browsed as kind, then key, then the item.

Its Config names the cell by path, as an editor's does (:mod:`.._editing`):
``.`` (this cell, the default), ``..`` (its plane), ``/`` (the space's
own), ``../notes``, ``@<id>``, or a cell's link pasted. The cell's items
show as cascading columns. The first column is every installed kind
holding items there. The second is the picked kind's keys, one page. From
the third on, the picked item raw, its stored fields browsed as any lens
browses storage. Below the columns, the same item drawn with its kind's
``render``. A path that finds no cell says so, and is followed as names
change.

Read only. It repaints on any write to the cell's items, so what is shown
is what is stored.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
import nuspace
import nustd.kv
import nustd.ui
import nustd.ui.lens
from nu.lang import Cardinality
from nuspace.entity import entries
from nuspace.specs import CellSpec, entity_specs, kind_name
from nustd.ui.lens.columns import LensFailed
from nuverse import installs

from .. import source
from .._editing import PATH, ROW, ROWS, TARGET, Viewer, drawing, pointed, where


if TYPE_CHECKING:
    from collections.abc import Sequence

    from nuspace.entity import Entity
    from nuspace.specs import EntitySpec


__all__ = ["CELL", "EntityColumns", "Item", "View", "browse", "entity_columns", "out"]


#: How long a burst of writes is waited out before the lens repaints once.
REPAINT_DELAY = 0.25

#: How many rows one column ships.
MAX_ROWS = nustd.ui.lens.DEFAULT_MAX_ROWS


class Item(nustd.ui.Column):
    """The item at the cursor, drawn with its kind's ``render``."""

    heading = nustd.ui.HeadingRef.slot(level=4)
    drawn = nustd.ui.Column.slot()
    note = nustd.ui.TextRef.slot()


class Which(nustd.ui.Column):
    """Config: whose entities it browses, the path of the cell."""

    path = nustd.ui.FieldRef.slot(label="Path", **ROW)


class Body(nustd.ui.Column):
    """The cell's items as columns, the item at the cursor drawn, or why there are none."""

    lens = nustd.ui.lens.LensRef.slot(max_rows=MAX_ROWS)
    item = Item.slot(gap=2)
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
    *(BODY.insert(part) for part in ("lens", "item", "note")),
)

#: The path input, in the Config's one section, under the gear.
PATHS = FRAME.config["which"].to(Which.slot(gap=ROWS)).path.control.to(PATH)


def _specs() -> dict[str, EntitySpec]:
    """The installed kinds' specs, by registered name, sorted."""
    return dict(sorted(entity_specs().items()))


def _column(kind: str, rows: nu.Nu, max_rows: int) -> nu.Nu:
    """One column of ``rows``, capped at ``max_rows``, its total beside them."""
    return nu.let(
        lambda held: nu.Dict.of(
            kind=nu.Str(kind),
            entries=nu.GetItem(held, nu.Slice(None, max_rows, None)),
            total=nu.Len(held),
        ),
        held=rows,
    )


def _door(key: nu.Nu, kind: str, preview: str = "") -> nu.Nu:
    """A row that is a way in: a kind, or an item."""
    return nu.Dict.of(key=key, kind=kind, preview=preview, navigable=True, vtype="")


def _keys(kind: type[Entity], node: str, limit: int) -> nu.List:
    """One page of the keys of ``kind``'s items at ``node``, ``[]`` for a node with none."""
    held = entries(kind, node)
    return nu.List(nu.If(held.exists(), nu.List(held.keys(limit=limit)), []))


def _kinds_column(specs: dict[str, EntitySpec], node: str, max_rows: int) -> nu.Nu:
    """The kinds holding items at ``node``, one row each, its spec's label as preview."""

    def held(name: str, spec: EntitySpec) -> nu.Nu:
        count = nu.Len(_keys(spec.kind, node, 1))
        return nu.List.of(count, _door(nu.Str(name), "mapping", spec.label))

    pairs = nu.List.of(*(held(name, spec) for name, spec in specs.items()))
    rows = (
        pairs.iter()
        .filter(lambda pair: nu.Int(nu.GetItem(pair, nu.Int(0))) > 0)
        .map(lambda pair: nu.GetItem(pair, nu.Int(1)))
        .to_list()
    )
    return _column("mapping", rows, max_rows)


def _keys_column(kind: type[Entity], node: str, max_rows: int) -> nu.Nu:
    """The keys of ``kind``'s items at ``node``, one page, one row each."""
    keys = _keys(kind, node, max_rows)
    return _column(
        "mapping", keys.iter().map(lambda at: _door(nu.ToStr(at), "shape")).to_list(), max_rows
    )


def _raw(kind: type[Entity], node: str, key: str) -> nu.Nu:
    """The item's own ref, under which the kind's fields are stored: what a lens browses from."""
    return nuspace.State.entities_by_kind[kind_name(kind)].nodes[node].entries[key]


def entity_columns(
    node_id: str,
    cursor: Sequence[object] | None,
    max_rows: int = MAX_ROWS,
) -> nu.Nu:
    """Every column for ``cursor``: kinds, then keys, then the item raw, root first.

    Built in python once the cursor is known, so a kind is reached through
    its class (its items at the node, its slots). The item's columns are a
    lens's own (:func:`nustd.ui.lens.column_terms`), its fields read where
    the item lives.

    Args:
        node_id: The cell's id, root's for the space.
        cursor: The browser's cursor: a kind name, a key, then a path in the item.
        max_rows: How many rows one column ships.
    """
    node = str(node_id)
    specs = _specs()
    steps = tuple(str(s) for s in (cursor or ()))
    cols = [_kinds_column(specs, node, max_rows)]
    if steps:
        spec = specs.get(steps[0])
        if spec is None:
            cols.append(LensFailed(f"{steps[0]}: no entity kind of that name"))
        else:
            cols.append(_keys_column(spec.kind, node, max_rows))
    head = nu.List.of(*cols)
    if len(steps) < 2 or steps[0] not in specs:
        return head
    kind = specs[steps[0]].kind
    item = nustd.ui.lens.column_terms(
        kind, steps[2:], prefix=_raw(kind, node, steps[1]), max_rows=max_rows
    )
    return nu.List.of(head, item).iter().flatten().to_list()


#: :func:`entity_columns` as an atom, so the node and the cursor can be run time values.
EntityColumns = nu.host(entity_columns, name="EntityColumns")


def browse(node_id: nu.StrArg) -> nu.Nu:
    """One cell's items as columns, and the item at the cursor drawn, for as long as it is shown.

    Never finishes: it repaints on every move of the cursor and, a burst
    waited out, on every write to the cell's items of any installed kind.

    Args:
        node_id: The cell's id, root's for the space.
    """
    lens, item = BODY.lens, BODY.item

    def columns(steps: nu.Nu) -> nu.Nu:
        built = EntityColumns(node_id, steps)
        return nu.TryCatch(
            nu.MEval(built, promise={"cardinality": Cardinality.SCALAR}),
            catch=lambda error: nu.List.of(LensFailed(nu.ToStr(error))),
        )

    def drawn(steps: nu.Nu) -> nu.Nu:
        kind, key = nu.Str(nu.GetItem(steps, nu.Int(0))), nu.Str(nu.GetItem(steps, nu.Int(1)))
        drawn = drawing(kind, node_id, key, item.drawn)

        def failed(error: nu.Nu) -> nu.Nu:
            return item.note.set(nu.Str("Cannot draw this item: ") + nu.str(error))

        return item.heading.set(nu.Str("Rendered ") + key) >> nu.TryCatch(drawn, catch=failed)

    def paint(cursor: nu.Nu) -> nu.Nu:
        steps = nu.list(cursor)
        shown = lens.set_columns(steps, columns(steps))
        # Built at run time, where atomic cannot see the reads: the snapshot is
        # named, on State, where the items live.
        return nustd.kv.Snapshot(
            shown >> item.erase() >> nu.IfDo(steps.len() >= 2, drawn(steps)), scope=nuspace.State
        )

    # The cell's items of each installed kind, one subscription each.
    changes = [entries(spec.kind, node_id).on_change() for spec in _specs().values()]

    def live(cursor: nu.Nu, pending: nu.Nu) -> nu.Nu:
        moved = nu.ReactEvery(
            lens.on_change(), lambda moved_to: cursor.set(moved_to["value"]) >> paint(cursor)
        )
        written = nu.ReactEvery(
            nuspace.atomic(nu.OnAny(*changes)),
            nu.Debounce(REPAINT_DELAY, paint(cursor), pending=pending),
        )
        return paint(cursor) >> nu.ParallelAsync(moved, written)

    return nu.let(
        lambda cursor: nu.let(lambda pending: live(cursor, pending), pending=None),
        cursor=nu.List.of(),
    )


def _shown(held: nu.Nu) -> nu.Nu:
    """:func:`browse` on the cell a target's path names, or why there is none."""

    def found(node: nu.Str, _: nu.Str) -> nu.Nu:
        return BODY.note.erase() >> browse(node)

    def missing(why: nu.Str) -> nu.Nu:
        return BODY.lens.erase() >> BODY.item.erase() >> BODY.note.set(why)

    return pointed(held, found, missing=missing)


def out() -> nu.Nu:
    """The cell's items as columns and the Config, for as long as the cell runs."""
    show, reactions = where({"path": PATHS})
    held = nuspace.atomic(TARGET.fallback({}))
    shown = nu.ReactLatest(TARGET.on_change(), nu.let(_shown, held=held), initial=True)
    return nuspace.bracketed(ORDER >> show >> nu.ParallelAsync(shown, *reactions))


CELL = CellSpec(
    "entity_lens",
    "Entity lens",
    description="Browses one cell's entities by kind, raw and rendered. This cell, or a path.",
    group="Debugging",
    icon="package",
    install=installs.cell(source(__name__)),
)
