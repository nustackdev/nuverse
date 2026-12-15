"""``Layout``: rows of cells and strips in the plane's State (:class:`LayoutState`), and the rows' rules.

The browser computes every rearrangement (drag, strip resize, keyboard
move) and sends the whole rows once, ``arrangement.reorder {rows}``. The
handler checks the shape (the protocol's
:data:`~nuspace.web.refs.plane.RowsProblem`) and keeps the rows to the
cells State holds. The healer follows each child: a notice for one child
re-reads that child's entry and puts it in the rows (a live cell they
lack, last), marks it removed where it sits (a removed cell, kept for its
restore) or takes it out (one that left the plane), writing only what
moved. The painter paints the rows but the removed cells on every State
change, so one change paints once, wherever it came from, and a restored
cell comes back at its old spot.

The rows' rules are plain python (:func:`reconcile`, :func:`swapped`,
:func:`placed`, :func:`held`, :func:`shown`, :func:`marked`,
:func:`named`, :func:`reflowed`), with a host each, pure. The browser's
twin is ``plane/layout/model.ts``.

:func:`reflow` is for a prog that lays its rows out by the size on
screen (a board: three to a strip wide, one narrow), with
``viewport.Screen`` in the line.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, ClassVar

import nu
import nuspace
import nustd.kv
from nuspace.kernel.here import here_id
from nuspace.ops.brackets import atomic
from nuspace.ops.node import has_child, on_children_change
from nuspace.shapes import Space
from nuspace.utils import policies
from nuspace.utils.strips import listed as items
from nuspace.utils.strips import rescaled
from nuspace.web.refs.plane import KIND_CELL, KIND_STRIP, RowsProblem, rows_problem
from nuspace.web.refs.plane import arrangement as wire
from nuverse.progs.blocks.children import listed

from .base import Arrangement, a_cell


if TYPE_CHECKING:
    from nuspace.web.refs.plane import PlaneRef


__all__ = [
    "Layout",
    "LayoutHeld",
    "LayoutMarked",
    "LayoutNamed",
    "LayoutPlaced",
    "LayoutReconcile",
    "LayoutReflowed",
    "LayoutShown",
    "LayoutState",
    "LayoutSwapped",
    "held",
    "marked",
    "named",
    "placed",
    "reconcile",
    "reflow",
    "reflowed",
    "shown",
    "swapped",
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


def _read(rows: object, cell: Callable[[object], object]) -> object:
    """``rows`` with each cell read through ``cell``. Anything off the shape is left as it is."""
    if not isinstance(rows, list):
        return rows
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


def swapped(rows: object, old: object, new: object) -> object:
    """``rows`` with cell ``old`` read as ``new`` wherever it sits. Anything off the shape is left as it is."""
    return _read(rows, lambda c: new if c == old else c)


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


def named(rows: object, ids: object) -> object:
    """``rows`` with each cell read through ``ids`` (a cell's name to its id); a cell ``ids`` lacks stays as it is.

    What an install writes when it spells its first rows with the names it
    gives its cells (:data:`LayoutNamed`). Anything off the shape is left as it is. Pure. O(rows).
    """
    if not isinstance(ids, Mapping):
        return rows
    return _read(rows, lambda c: ids.get(c, c) if isinstance(c, str) else c)


#: ``LayoutNamed(rows, ids)``: :func:`named`.
LayoutNamed = nu.host(named, name="LayoutNamed")


def _count(width: object, columns: object) -> int:
    """How many columns ``columns`` gives at ``width``: the count of the widest step ``width`` reaches, at least 1."""
    w = width if isinstance(width, (int, float)) and not isinstance(width, bool) else 0
    reached = [
        int(step[1])
        for step in sorted(items(columns), key=lambda s: s[0])
        if len(items(step)) == 2 and w >= step[0]
    ]
    return max(1, reached[-1]) if reached else 1


def reflowed(rows: object, width: object, columns: object) -> list[dict]:
    """``rows``' cells in reading order, laid ``n`` to a strip at even shares, ``n`` what ``columns`` gives at ``width``.

    ``columns`` is ``[[min width, count], ...]``: the widest step
    ``width`` reaches wins, none reached reads 1. The last strip takes
    what is left (one cell is a cell row). The removed cells the rows keep
    keep their place in the reading order (:func:`held`). What
    :func:`reflow` writes (:data:`LayoutReflowed`). Pure. O(rows).
    """
    cells = held(rows)
    n = _count(width, columns)
    out: list[dict] = []
    for i in range(0, len(cells), n):
        chunk = cells[i : i + n]
        if len(chunk) == 1:
            out.append({"kind": KIND_CELL, "cell": chunk[0]})
            continue
        share = 1 / len(chunk)
        out.append({"kind": KIND_STRIP, "columns": [{"cells": [c], "share": share} for c in chunk]})
    return out


#: ``LayoutReflowed(rows, width, columns)``: :func:`reflowed`.
LayoutReflowed = nu.host(reflowed, name="LayoutReflowed")


def reflow(ref: PlaneRef, columns: tuple[tuple[int, int], ...]) -> nu.Nu:
    """The running Layout plane's rows laid out by the width on screen: :func:`reflowed` on each size and each rows change.

    For a preset's own ``reactions`` (:class:`~nuverse.plane.Plane`), with
    ``viewport.Screen`` in the line: ``((0, 1), (720, 3))`` lays the cells
    one to a row below 720 px and three to a strip from there. The width
    is the run's own, from ``viewport.resized``; nothing is written before
    the first, nor when the rows are laid out already. A rows change
    (a cell added, a drag) is laid out again at the same width, so a drag
    reorders the cells but keeps the grid.
    """
    slot = nuspace.Cell.from_id(here_id()).state(LayoutState).layout
    steps = [list(step) for step in columns]

    def kept(width: nu.ObjectRef) -> nu.Nu:
        def write(now: nu.ObjectRef) -> nu.Nu:
            new = nu.List(LayoutReflowed(now, width, steps))
            return nu.IfDo((nu.Int(width) > 0).and_(new != nu.List(now)), slot.set(new))

        laid = policies.isolated(atomic(nu.let(write, now=slot.fallback([]))), "plane reflow")

        def sized(event: nu.ObjectRef) -> nu.Nu:
            return width.set(nu.Int(nu.Dict(event).get_item("w", 0))) >> laid

        on_size = nu.ReactEvery(ref.viewport.on_resized(), sized)
        on_rows = nu.ReactEvery(atomic(slot.on_change()), lambda _: laid)
        return nu.ParallelAsync(on_size, on_rows)

    return nu.let(kept, width=0)


# --- The mixin ---------------------------------------------------------------------------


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
                live = a_cell(child)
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
