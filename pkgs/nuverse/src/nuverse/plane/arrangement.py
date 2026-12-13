"""Arrangement: where the plane's cells sit. ``List`` (core order) or ``Layout`` (rows in State), at most one.

``List`` keeps nothing: the prog paints ``arrangement.cells``, the plane's
live cells in core order (or the executor's slice of them), again on every
membership change. A reorder is a SpaceRef ``move`` the browser sends to
the core; the prog sees it through its watch, as it sees an agent's.

``Layout`` keeps its rows in the plane's State (:class:`LayoutState`). The
browser computes every rearrangement (drag, strip resize, keyboard move)
and sends the whole rows once, ``arrangement.reorder {rows}``. The handler
checks the shape (the protocol's :data:`~nuspace.web.refs.plane.RowsProblem`),
keeps the rows to the plane's cells (:func:`reconcile`) and writes State;
the painter paints State, reconciled, on every State or membership change.
So the rows on screen are always the plane's cells, wherever a change came
from: an agent's ``cell.add`` lands last, a removed cell leaves its row.
The owner heals its own State, in one commit with what it read.

The rows' rules are plain python (:func:`reconcile`, :func:`swapped`), with
a host each, pure. The browser's twin is ``plane/layout/model.ts``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, ClassVar

import nu
import nuspace
import nustd.kv
from nuspace.kernel.here import here_id
from nuspace.ops.brackets import atomic
from nuspace.utils import policies
from nuspace.utils.strips import listed as items
from nuspace.utils.strips import rescaled
from nuspace.web.refs.plane import KIND_CELL, KIND_STRIP, RowsProblem, rows_problem
from nuspace.web.refs.plane import arrangement as wire
from nuverse.progs.blocks.children import listed, membership

from ._mixin import Category


if TYPE_CHECKING:
    from nuspace.web.refs.plane import PlaneRef


__all__ = [
    "Arrangement",
    "Layout",
    "LayoutReconcile",
    "LayoutState",
    "LayoutSwapped",
    "List",
    "healed",
    "reconcile",
    "swapped",
]


class LayoutState(nu.Shape):
    """Layout's rows on the plane's State, the protocol's rows shape. Unset reads as none."""

    layout = nustd.kv.PrimitiveListRef.slot()


# --- The rows' rules ---------------------------------------------------------------------


def _kept(row: Mapping, on_plane: set[str], seen: set[str]) -> dict | None:
    """A new ``row`` holding only its cells on the plane and not ``seen``, ``seen`` taking them. None for none.

    Then the strip rules: an empty column goes, the shares left rescale to
    sum 1, a strip left with one cell becomes a cell row, an empty one goes.
    """
    if row["kind"] == KIND_CELL:
        cell = row["cell"]
        if cell not in on_plane or cell in seen:
            return None
        seen.add(cell)
        return {"kind": KIND_CELL, "cell": cell}
    columns = []
    for column in row["columns"]:
        kept = []
        for cell in column["cells"]:
            if cell in on_plane and cell not in seen:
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
        kept = _kept(row, on_set, seen)  # type: ignore[arg-type]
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


def healed(into: nu.Ref) -> nu.Nu:
    """State's rows kept to the plane's cells, written back when they moved. Bare.

    One read of the rows and the cells, at most one write: bracketed, a
    commit that conflicts with another writer reads again. ``into`` is set
    to ``True`` when it wrote.
    """
    slot = nuspace.Cell.from_id(here_id()).state(LayoutState).layout

    def kept(held: nu.ObjectRef) -> nu.Nu:
        def heal(rows: nu.ObjectRef) -> nu.Nu:
            moved = nu.List(rows) != nu.List(held)
            return nu.IfDo(moved, slot.set(nu.List(rows)) >> into.set(True))

        return nu.let(heal, rows=LayoutReconcile(held, listed()))

    return nu.let(kept, held=slot.fallback([]))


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
    """Core order is what you see. Keeps no State."""

    kind: ClassVar[str] = wire.LIST

    @classmethod
    def reactions(cls, ref: PlaneRef) -> list[nu.Nu]:
        """``arrangement.cells`` from live cells on membership, unless the executor paints its own slice."""
        executor = cls.executor  # type: ignore[attr-defined]
        if executor.paints_cells:
            return []
        painter = nu.Reconcile(
            atomic(membership()),
            nu.let(lambda cells: ref.arrangement.show_cells(cells), cells=atomic(listed())),
        )
        return [painter]


class Layout(Arrangement):
    """Rows of cells and strips in the plane's State (:class:`LayoutState`). Every cell loads."""

    kind: ClassVar[str] = wire.LAYOUT

    @classmethod
    def reactions(cls, ref: PlaneRef) -> list[nu.Nu]:
        """The reorder handler and the healing painter."""
        slot = nuspace.Cell.from_id(here_id()).state(LayoutState).layout

        def heard(event: nu.ObjectRef) -> nu.Nu:
            rows = nu.Dict(event).get_item("rows", None)

            def write(said: nu.ObjectRef) -> nu.Nu:
                fits = nu.Str(said) == ""
                kept = slot.set(nu.List(LayoutReconcile(rows, listed())))
                return nu.IfDo(fits, atomic(kept))

            return policies.isolated(nu.let(write, said=RowsProblem(rows)), "plane reorder")

        def painted(wrote: nu.ObjectRef) -> nu.Nu:
            # A heal wakes this again on State's watch, and that pass paints: one paint a change.
            shown = nu.let(
                lambda rows: ref.arrangement.show_rows(rows), rows=atomic(slot.fallback([]))
            )
            return atomic(healed(wrote)) >> nu.IfDo(nu.Bool(wrote).not_(), shown)

        handler = nu.ReactEvery(ref.arrangement.on_reorder(), heard)
        painter = nu.Reconcile(
            atomic(nu.OnAny(slot.on_change(), membership())), nu.let(painted, wrote=False)
        )
        return [handler, painter]
