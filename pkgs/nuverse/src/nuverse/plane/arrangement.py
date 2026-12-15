"""Arrangement: where the plane's cells sit. ``List`` (core order, a window of it) or ``Layout`` (rows in State), at most one.

``List`` keeps nothing in the space. It shows a window of the plane's live
cells in core order and ships it by change (``arrangement.insert``,
``.remove``, ``.clear``), never the whole list. The window only grows: a
cell leaves it only when it leaves the plane (removed, transferred out).
A plane that follows the bottom starts at its newest :attr:`List.window`
cells and holds every cell from there to the end, so an append is one
insert; any other starts at its first :attr:`List.window` cells and an
append past them sends nothing. The window lives in the run
(:class:`Window`, a store bound around the prog for that run alone): one
person scrolled in one slot. A Reconcile re-reads its ids on every change
to the plane's order or membership and on every load, one kv read,
O(window) whatever the plane holds. With ``Scroll`` in the line,
``viewport.scrolled`` within a screen of the open edge loads :attr:`List.page`
more cells there: before the first for a plane that follows the bottom
(``Scroll.follows``), after the last for any other. A reorder is a SpaceRef
``move`` the browser sends to the core; the window sees it through its
watch, as it sees an agent's.

``Layout`` keeps its rows in the plane's State (:class:`LayoutState`). The
browser computes every rearrangement (drag, strip resize, keyboard move)
and sends the whole rows once, ``arrangement.reorder {rows}``. The handler
checks the shape (the protocol's :data:`~nuspace.web.refs.plane.RowsProblem`)
and keeps the rows to the cells State holds. The healer follows each child:
a notice for one child re-reads that child's entry and puts it in the rows
(a live cell they lack, last), marks it removed where it sits (a removed
cell, kept for its restore) or takes it out (one that left the plane),
writing only what moved. The painter paints the rows but the removed cells
on every State change, so one change paints once, wherever it came from,
and a restored cell comes back at its old spot.

The rows' rules are plain python (:func:`reconcile`, :func:`swapped`,
:func:`placed`, :func:`held`, :func:`shown`, :func:`marked`), with a host
each, pure. The browser's twin is ``plane/layout/model.ts``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, ClassVar

import nu
import nuspace
import nustd.kv
from nuspace import ops
from nuspace.kernel.here import here_id
from nuspace.ops.brackets import atomic
from nuspace.ops.node import has_child, on_children_change
from nuspace.shapes import Space
from nuspace.shapes.node import PLANE
from nuspace.utils import policies
from nuspace.utils.strips import listed as items
from nuspace.utils.strips import rescaled
from nuspace.web.refs.lists import ListOps, ship_ops
from nuspace.web.refs.plane import KIND_CELL, KIND_STRIP, RowsProblem, rows_problem
from nuspace.web.refs.plane import arrangement as wire
from nuspace.web.refs.plane.viewport import FOLLOW_BOTTOM
from nuverse.progs.blocks.children import listed

from ._mixin import Category
from .viewport import Scroll


if TYPE_CHECKING:
    from nuspace.web.refs.plane import PlaneRef


__all__ = [
    "Arrangement",
    "Layout",
    "LayoutHeld",
    "LayoutMarked",
    "LayoutPlaced",
    "LayoutReconcile",
    "LayoutShown",
    "LayoutState",
    "LayoutSwapped",
    "List",
    "Window",
    "held",
    "marked",
    "placed",
    "reconcile",
    "shown",
    "swapped",
    "window_ids",
]


class LayoutState(nu.Shape):
    """Layout's rows on the plane's State, the protocol's rows shape. Unset reads as none.

    ``removed`` lists the removed cells the rows still hold at their spots:
    painted as if they were not there, and back where they were on restore.
    """

    layout = nustd.kv.PrimitiveListRef.slot()
    removed = nustd.kv.PrimitiveListRef.slot()


# --- The rows' rules ---------------------------------------------------------------------


def _kept(row: Mapping, on_plane: Callable[[str], bool], seen: set[str]) -> dict | None:
    """A new ``row`` holding only its cells ``on_plane`` keeps and not ``seen``, ``seen`` taking them. None for none.

    Then the strip rules: an empty column goes, the shares left rescale to
    sum 1, a strip left with one cell becomes a cell row, an empty one goes.
    """
    if row["kind"] == KIND_CELL:
        cell = row["cell"]
        if not on_plane(cell) or cell in seen:
            return None
        seen.add(cell)
        return {"kind": KIND_CELL, "cell": cell}
    columns = []
    for column in row["columns"]:
        kept = []
        for cell in column["cells"]:
            if on_plane(cell) and cell not in seen:
                seen.add(cell)
                kept.append(cell)
        if kept:
            columns.append({"cells": kept, "share": column["share"]})
    columns = rescaled(columns, len(row["columns"]))
    left = [cell for column in columns for cell in column["cells"]]
    if not left:
        return None
    if len(left) == 1:
        return {"kind": KIND_CELL, "cell": left[0]}
    return {"kind": KIND_STRIP, "columns": columns}


def reconcile(rows: object, cells: object) -> list[dict]:
    """``rows`` kept to ``cells``, the plane's cell ids. Plain python, what :data:`LayoutReconcile` runs.

    - a cell not in ``cells`` (removed, transferred out) is dropped, then the
      strip rules (:func:`_kept`);
    - a cell in two places: the first holder keeps it;
    - a cell in ``cells`` no row holds goes last, as its own cell row, in
      ``cells`` order. An empty layout is every cell its own row;
    - a row off the shape is dropped (its cells then go last).

    Pure: a new list of new rows, ``rows`` and ``cells`` left as they were.
    Cost: O(rows + cells).
    """
    on_plane = [c for c in dict.fromkeys(items(cells)) if isinstance(c, str)]
    on_set = set(on_plane)
    seen: set[str] = set()
    out: list[dict] = []
    for row in items(rows):
        if rows_problem([row]):
            continue
        kept = _kept(row, on_set.__contains__, seen)  # type: ignore[arg-type]
        if kept is not None:
            out.append(kept)
    out.extend({"kind": KIND_CELL, "cell": c} for c in on_plane if c not in seen)
    return out


#: ``LayoutReconcile(rows, cells)``: :func:`reconcile`.
LayoutReconcile = nu.host(reconcile, name="LayoutReconcile")


def swapped(rows: object, old: object, new: object) -> object:
    """``rows`` with cell ``old`` read as ``new`` wherever it sits. Anything off the shape is left as it is."""
    if not isinstance(rows, list):
        return rows

    def cell(c: object) -> object:
        return new if c == old else c

    out: list[object] = []
    for row in rows:
        if isinstance(row, Mapping) and row.get("kind") == KIND_CELL:
            out.append({**row, "cell": cell(row.get("cell"))})
        elif isinstance(row, Mapping) and isinstance(row.get("columns"), list):
            columns = [
                {**c, "cells": [cell(x) for x in c["cells"]]}
                if isinstance(c, Mapping) and isinstance(c.get("cells"), list)
                else c
                for c in row["columns"]
            ]
            out.append({**row, "columns": columns})
        else:
            out.append(row)
    return out


#: ``LayoutSwapped(rows, old, new)``: :func:`swapped`, a create's token for the id it made.
LayoutSwapped = nu.host(swapped, name="LayoutSwapped")


def held(rows: object) -> list[str]:
    """The cell ids ``rows`` hold, in reading order, each once. What :data:`LayoutHeld` runs. O(rows)."""
    out: dict[str, None] = {}
    for row in items(rows):
        if rows_problem([row]):
            continue
        if row["kind"] == KIND_CELL:  # type: ignore[index]
            out.setdefault(row["cell"], None)  # type: ignore[index]
            continue
        for column in row["columns"]:  # type: ignore[index]
            for cell in column["cells"]:
                out.setdefault(cell, None)
    return list(out)


#: ``LayoutHeld(rows)``: :func:`held`.
LayoutHeld = nu.host(held, name="LayoutHeld")


def placed(rows: object, cell: str, live: bool) -> list[dict]:
    """``rows`` with one ``cell`` in step: a ``live`` one they lack goes last, one not live leaves.

    What the healer writes for one child's notice (:data:`LayoutPlaced`).
    A cell leaving goes by the strip rules (:func:`_kept`); every other cell
    stays where it is. Rows off the shape are dropped. Pure. O(rows).
    """
    seen: set[str] = set()
    out: list[dict] = []
    for row in items(rows):
        if rows_problem([row]):
            continue
        kept = _kept(row, lambda c: live or c != cell, seen)  # type: ignore[arg-type]
        if kept is not None:
            out.append(kept)
    if live and cell not in seen:
        out.append({"kind": KIND_CELL, "cell": cell})
    return out


#: ``LayoutPlaced(rows, cell, live)``: :func:`placed`.
LayoutPlaced = nu.host(placed, name="LayoutPlaced")


def shown(rows: object, removed: object) -> list[dict]:
    """``rows`` as the browser sees them: the ``removed`` cells taken out by the strip rules (:func:`_kept`).

    What the painter paints (:data:`LayoutShown`). Rows off the shape are
    dropped. Pure. O(rows + removed).
    """
    out_ = set(items(removed))
    seen: set[str] = set()
    out: list[dict] = []
    for row in items(rows):
        if rows_problem([row]):
            continue
        kept = _kept(row, lambda c: c not in out_, seen)  # type: ignore[arg-type]
        if kept is not None:
            out.append(kept)
    return out


#: ``LayoutShown(rows, removed)``: :func:`shown`.
LayoutShown = nu.host(shown, name="LayoutShown")


def marked(removed: object, cell: str, out: bool) -> list[str]:
    """``removed`` with ``cell`` in it when ``out``, else without it, the rest in order. Pure. O(removed)."""
    kept = [c for c in items(removed) if c != cell]
    return [*kept, cell] if out else kept


#: ``LayoutMarked(removed, cell, out)``: :func:`marked`.
LayoutMarked = nu.host(marked, name="LayoutMarked")


# --- List's window -------------------------------------------------------------------------


class Window(nu.Shape):
    """A List run's window. Its store lives as long as the run.

    ``after`` anchors a window that follows the bottom: the live cells
    right after that id to the end (``""``: from the first). Unset, it
    holds the newest cells, and the window pass sets it once it reads them.
    ``size`` is how many cells any other window holds from the first.
    ``ids`` is the window as last read; ``sent`` what the painter shipped of
    it; ``slid`` the first id of the window a load moved away from, kept
    until the window's ids move, so a report sent before that load never
    loads twice.
    """

    after = nustd.kv.StrRef.slot()
    size = nustd.kv.IntRef.slot()
    ids = nustd.kv.PrimitiveListRef.slot()
    sent = nustd.kv.PrimitiveListRef.slot()
    slid = nustd.kv.StrRef.slot()


def _cells(**at: nu.Nu | str | int) -> nu.List:
    """The running plane's live cells, a kv window of them (:func:`nuspace.ops.node.children`)."""
    return ops.node.children(here_id(), exclude_planes=True, **at)  # type: ignore[arg-type]


def _a_cell(node: nu.StrArg) -> nu.Bool:
    """Whether ``node`` is a live cell of the running plane. Two point reads and a kind."""
    return nu.Bool(nu.If(has_child(here_id(), node), Space.nodes[node].kind != PLANE, False))


def _newest(size: int) -> nu.List:
    """The running plane's newest ``size`` live cells, oldest first. Two seeks and O(size) reads."""

    def read(last: nu.ObjectRef) -> nu.List:
        at = nu.Str(last)
        before = _cells(before=at, limit=size)
        with_last = nu.If(_a_cell(at), before + nu.List.of(at), before)
        return nu.List(nu.List(with_last)[-size:])

    last = Space.entries[here_id()].children.last(default="")
    return nu.List(nu.let(lambda at: nu.If(nu.Str(at) == "", nu.List.create(), read(at)), at=last))


def window_ids(size: int, *, tail: bool) -> nu.List:
    """The running plane's window, in order. A read: O(window), never O(plane).

    ``tail``: anchored (:attr:`Window.after` set to an id the plane holds,
    or ``""``) every live cell after it to the end; else the newest
    ``size``. An anchor the plane no longer holds (transferred out) reads as
    the newest. Not ``tail``: the first :attr:`Window.size` live cells,
    ``size`` until a load sets it. Read in the run, under :class:`Window`'s
    store.
    """
    if not tail:
        return _cells(limit=Window.size.fallback(size))
    entries = Space.entries[here_id()].children

    def read(at: nu.ObjectRef) -> nu.List:
        a = nu.Str(at)
        anchored = nu.If(a == "", _cells(), _cells(after=a))
        holds = Window.after.exists().and_((a == "").or_(entries.contains(a)))
        return nu.List(nu.If(holds, anchored, _newest(size)))

    return nu.List(nu.let(read, at=Window.after.fallback("")))


def _read(cls: type[List]) -> nu.Nu:
    """The window pass: :func:`window_ids` read on every change to the plane's order, membership or window.

    Writes :attr:`Window.ids` only when they moved, so the painter and a
    windowed executor wake once per real change, and then lets go of
    :attr:`Window.slid`. A window that follows the bottom anchors itself
    before the first cell it read, so an append never pushes one out. A
    rename or a cell's own write wakes nothing.
    """
    entries = Space.entries[here_id()].children
    wake = nu.OnAny(
        entries.on_order_change(),
        on_children_change(here_id()),
        Window.after.on_change(),
        Window.size.on_change(),
    )

    def pinned(first: nu.Nu) -> nu.Nu:
        def pin(prev: nu.ObjectRef) -> nu.Nu:
            before = nu.List(prev)
            return Window.after.set(nu.Str(nu.If(before.len() > 0, before[0], "")))

        return nu.let(pin, prev=_cells(before=nu.Str(first), limit=1))

    def wrote(ids: nu.ObjectRef) -> nu.Nu:
        now = nu.List(ids)
        moved = Window.ids.set(now) >> Window.slid.erase()
        changed = nu.IfDo(now != nu.List(Window.ids.fallback([])), moved)
        if not cls.tail():
            return changed
        loose = Window.after.exists().not_().and_(now.len() > 0)
        return changed >> nu.IfDo(loose, pinned(now[0]))

    return nu.Reconcile(
        atomic(wake), atomic(nu.let(wrote, ids=window_ids(cls.window, tail=cls.tail())))
    )


def _painted(ref: PlaneRef) -> nu.Nu:
    """The window on the browser by change: cleared at start, then what moved since the last paint."""

    def paint(sent: nu.ObjectRef, ids: nu.ObjectRef) -> nu.Nu:
        changes = ListOps(sent, ids)
        shipped = ship_ops(changes, ref.arrangement.insert, ref.arrangement.remove)
        return shipped >> atomic(Window.sent.set(nu.List(ids)))

    now = nu.let(paint, sent=atomic(Window.sent.fallback([])), ids=atomic(Window.ids.fallback([])))
    start = ref.arrangement.clear() >> atomic(Window.sent.set([]))
    return start >> nu.Reconcile(atomic(Window.ids.on_change()), now)


def _slid(cls: type[List], event: nu.Nu) -> nu.Nu:
    """One ``viewport.scrolled``: a page more cells loaded at the window's open edge.

    A window that follows the bottom grows up: within a screen of the top
    with cells before it, anchored a page earlier, or at the first cell.
    Any other grows down: within a screen of the bottom with cells after
    it, a page longer. The cells already loaded stay. One kv window read.

    A report says which window it saw by ``first``, the first id the
    browser held: one that is not the window's first now, or is the first
    of a window a load moved away from (:attr:`Window.slid`), was sent
    before the paint landed and loads nothing. A report without ``first``
    is read as seeing the window as it is now.
    """
    said = nu.Dict(event)
    top = nu.Float(said.get_item("top", 0))
    height = nu.Float(said.get_item("height", 0))
    tall = nu.Float(said.get_item("max", 0))
    entries = Space.entries[here_id()].children
    page = cls.page

    def slide(shown: nu.ObjectRef, slid: nu.ObjectRef) -> nu.Nu:
        ids = nu.List(shown)
        first, last = nu.Str(ids[0]), nu.Str(ids[-1])
        saw = nu.Str(nu.If(said.contains("first"), said.get_item("first", ""), first))
        fresh = (saw == first).and_(saw != nu.Str(slid))
        mark = Window.slid.set(first)

        def up(prev: nu.ObjectRef) -> nu.Nu:
            before = nu.List(prev)
            to = nu.If(before.len() > page, before[0], "")
            return nu.IfDo(before.len() > 0, Window.after.set(nu.Str(to)) >> mark)

        def down(nxt: nu.ObjectRef) -> nu.Nu:
            more = Window.size.set(ids.len() + page) >> mark
            return nu.IfDo(nu.List(nxt).len() > 0, more)

        if cls.tail():
            near_top = (top < height).and_(entries.contains(first))
            moves = nu.IfDo(near_top, nu.let(up, prev=_cells(before=first, limit=page + 1)))
        else:
            near_bottom = ((tall - top) < height).and_(entries.contains(last))
            moves = nu.IfDo(near_bottom, nu.let(down, nxt=_cells(after=last, limit=1)))
        return nu.IfDo(fresh, moves)

    def checked(shown: nu.ObjectRef, slid: nu.ObjectRef) -> nu.Nu:
        return nu.IfDo(nu.List(shown).len() > 0, slide(shown, slid))

    return atomic(nu.let(checked, shown=Window.ids.fallback([]), slid=Window.slid.fallback("")))


# --- The mixins --------------------------------------------------------------------------


class Arrangement(Category):
    """Where the cells sit, one kind per plane.

    Attributes:
        kind: ``list`` or ``layout``, as ``arrangement.kind`` says it.
        arrangement_enabled: Whether drag, keyboard move and resize start on.
    """

    category: ClassVar[str] = "arrangement"
    kind: ClassVar[str] = ""
    arrangement_enabled: ClassVar[bool] = True

    @classmethod
    def enable(cls, ref: PlaneRef) -> nu.Nu:
        """``arrangement.kind`` and ``arrangement.enabled``."""
        return ref.arrangement.enable(cls.kind, cls.arrangement_enabled)


class List(Arrangement):
    """Core order is what you see, a window of it that grows as you scroll. Keeps no State.

    Attributes:
        window: How many cells the window starts with.
        page: How many cells one load adds, with ``Scroll`` in the line.
    """

    kind: ClassVar[str] = wire.LIST
    window: ClassVar[int] = 60
    page: ClassVar[int] = 20

    @classmethod
    def tail(cls) -> bool:
        """Whether the window holds the newest cells when unanchored: the line follows the bottom."""
        return issubclass(cls, Scroll) and cls.follows == FOLLOW_BOTTOM

    @classmethod
    def around(cls, prog: nu.Nu, *, tab: bool) -> nu.Nu:
        """``prog`` with the run's :class:`Window` store bound and the window pass beside it.

        On a tab always; headless only for an executor that runs the window
        (``windowed``), else there is nothing to read it.
        """
        if not tab and not cls.executor.windowed:  # type: ignore[attr-defined]
            return prog
        passes = policies.kept(_read(cls), "plane window", here_id())
        both = nu.ParallelAsync(passes, prog)
        return nu.With(nustd.kv.memory_navigator(tags=(Window,)), body=both)

    @classmethod
    def reactions(cls, ref: PlaneRef) -> list[nu.Nu]:
        """The painter, and with ``Scroll`` in the line the load on ``viewport.scrolled``."""
        if not issubclass(cls, Scroll):
            return [_painted(ref)]
        slides = nu.ReactLatest(
            ref.viewport.on_scrolled(), lambda e: policies.isolated(_slid(cls, e), "plane slide")
        )
        return [_painted(ref), slides]


class Layout(Arrangement):
    """Rows of cells and strips in the plane's State (:class:`LayoutState`). Every cell loads."""

    kind: ClassVar[str] = wire.LAYOUT

    @classmethod
    def reactions(cls, ref: PlaneRef) -> list[nu.Nu]:
        """The reorder handler, the healer and the painter.

        The healer's start reads every live cell once (the rows hold the
        whole plane): O(plane) at start, then O(rows) per membership notice,
        one child at a time. Each healer run is kept on its own: a raise is
        reported and that run starts again.
        """
        plane = here_id()
        state = nuspace.Cell.from_id(plane).state(LayoutState)
        slot, removed = state.layout, state.removed
        entries = Space.entries[plane].children

        def heard(event: nu.ObjectRef) -> nu.Nu:
            rows = nu.Dict(event).get_item("rows", None)

            def write(said: nu.ObjectRef, now: nu.ObjectRef) -> nu.Nu:
                fits = nu.Str(said) == ""
                return nu.IfDo(fits, slot.set(nu.List(LayoutReconcile(rows, LayoutHeld(now)))))

            kept = atomic(nu.let(write, said=RowsProblem(rows), now=slot.fallback([])))
            return policies.isolated(kept, "plane reorder")

        def stamped(cell: nu.StrArg) -> nu.Bool:
            """Whether ``cell`` is a removed child of the plane: its entry kept, not live."""
            return nu.Bool(nu.If(entries.contains(cell), has_child(plane, cell).not_(), False))

        def wrote(now: nu.ObjectRef, gone: nu.ObjectRef, rows: nu.Nu, out: nu.Nu) -> nu.Nu:
            new, marks = nu.List(rows), nu.List(out)
            return nu.IfDo(new != nu.List(now), slot.set(new)) >> nu.IfDo(
                marks != nu.List(gone), removed.set(marks)
            )

        def healed(key: nu.ObjectRef) -> nu.Nu:
            # "" is the start: every row read against the plane once. Else one child.
            child = nu.Str(key)

            def start(now: nu.ObjectRef, gone: nu.ObjectRef) -> nu.Nu:
                out = nu.List(nu.Collect(nu.Filter(nu.List(LayoutHeld(now)), stamped)))
                return wrote(now, gone, LayoutReconcile(now, listed() + out), out)

            def one(now: nu.ObjectRef, gone: nu.ObjectRef) -> nu.Nu:
                live = _a_cell(child)
                out = stamped(child).and_(nu.List(LayoutHeld(now)).contains(child))
                rows = LayoutPlaced(now, child, live.or_(out))
                return wrote(now, gone, rows, LayoutMarked(gone, child, out))

            read = {"now": slot.fallback([]), "gone": removed.fallback([])}
            return atomic(nu.IfDo(child == "", nu.let(start, **read), nu.let(one, **read)))

        handler = nu.ReactEvery(ref.arrangement.on_reorder(), heard)
        healer = nu.ReactLatestEach(
            atomic(on_children_change(plane)),
            lambda k: policies.kept(healed(k), "plane layout", plane),
            initial=nu.List.of(""),
        )

        def paint(both: nu.ObjectRef) -> nu.Nu:
            held = nu.List(both)
            return ref.arrangement.show_rows(LayoutShown(held[0], held[1]))

        now = atomic(nu.List.of(slot.fallback([]), removed.fallback([])))
        painter = nu.Reconcile(
            atomic(nu.OnAny(slot.on_change(), removed.on_change())), nu.let(paint, both=now)
        )
        return [handler, healer, painter]
