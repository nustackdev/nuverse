"""``List``: core order is what you see, a window of it that only grows. Keeps nothing in the space.

It shows a window of the plane's live cells in core order and ships it by
change (``arrangement.insert``, ``.remove``, ``.clear``), never the whole
list. A cell leaves the window only when it leaves the plane (removed,
transferred out). A plane that follows the bottom starts at its newest
:attr:`List.window` cells and holds every cell from there to the end, so
an append is one insert; any other starts at its first :attr:`List.window`
cells and an append past them sends nothing. The window lives in the run
(:class:`Window`, a store bound around the prog for that run alone): one
person scrolled in one slot. A Reconcile re-reads its ids on every change
to the plane's order or membership and on every load, one kv read,
O(window) whatever the plane holds. With ``Scroll`` in the line,
``viewport.scrolled`` within a screen of the open edge loads
:attr:`List.page` more cells there: before the first for a plane that
follows the bottom (``Scroll.follows``), after the last for any other. A
reorder is a SpaceRef ``move`` the browser sends to the core; the window
sees it through its watch, as it sees an agent's.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

import nu
import nustd.kv
from nuspace import ops
from nuspace.kernel.here import here_id
from nuspace.ops.brackets import atomic
from nuspace.ops.node import on_children_change
from nuspace.shapes import Space
from nuspace.utils import policies
from nuspace.web.refs.lists import ListOps, ship_ops
from nuspace.web.refs.plane import arrangement as wire
from nuspace.web.refs.plane.viewport import FOLLOW_BOTTOM

from ..viewport.scroll import Scroll
from .base import Arrangement, a_cell


if TYPE_CHECKING:
    from nuspace.web.refs.plane import PlaneRef


__all__ = ["List", "Window", "window_ids"]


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


def _newest(size: int) -> nu.List:
    """The running plane's newest ``size`` live cells, oldest first. Two seeks and O(size) reads."""

    def read(last: nu.ObjectRef) -> nu.List:
        at = nu.Str(last)
        before = _cells(before=at, limit=size)
        with_last = nu.If(a_cell(at), before + nu.List.of(at), before)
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


# --- The mixin ---------------------------------------------------------------------------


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
