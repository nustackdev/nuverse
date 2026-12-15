"""``List``: core order is what you see, all of it or a window that grows. Keeps nothing in the space.

It ships its cells by change (``arrangement.insert``, ``.remove``,
``.clear``), never the whole list; the painter keeps what it sent in its
own frame. Two modes, by :attr:`List.lazy`:

- **Off** (the default): every live cell in core order, re-read on every
  change to the plane's order or membership. No window, nothing else runs.
- **On** (``arrangement.lazy.enabled``): a window of the cells. It lives
  in the run (:class:`Window`, a store bound around the prog for that run
  alone): one person scrolled in one slot. It starts at :attr:`List.window`
  cells, the newest with ``viewport.Follow`` in the line (an append then
  lands in it), else the oldest, and grows by :attr:`List.page` on each
  ``arrangement.near_edge``: ``start`` loads older cells before the first
  it holds, ``end`` newer ones after the last. An edge with nothing beyond
  sends nothing. A cell leaves the window only when it leaves the plane.
  With :attr:`List.newest_first` (a feed) core order is newest first: new
  cells land at the start, the window holds every cell from the first to
  its anchor, so a cell landing at the start lands in it, and ``end``
  loads a page of older ones past the anchor.
  A Reconcile re-reads its ids on every change to the plane's order or
  membership and on every load, one kv read, O(window) whatever the plane
  holds.

A reorder is a SpaceRef ``move`` the browser sends to the core; the List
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

from ..viewport.follow import Follow
from .base import Arrangement, a_cell


if TYPE_CHECKING:
    from nuspace.web.refs.plane import PlaneRef


__all__ = ["List", "Window", "window_ids"]


# --- Reads ---------------------------------------------------------------------------------


class Window(nu.Shape):
    """A lazy List run's window. Its store lives as long as the run.

    ``after`` anchors the window: it holds the live cells right after that
    id (``""``: from the first). Unset, a window that follows holds the
    newest cells and the window pass sets it once it reads them; any other
    holds from the first. ``size`` is how many cells a window that does
    not follow holds from its anchor (unset: :attr:`List.window`); one that
    follows holds every cell from its anchor to the end. ``until`` anchors
    a newest first window at its other end: it holds every live cell from
    the first to that id, and the window pass sets it once it reads its
    first cells. ``ids`` is the window as last read.
    """

    after = nustd.kv.StrRef.slot()
    until = nustd.kv.StrRef.slot()
    size = nustd.kv.IntRef.slot()
    ids = nustd.kv.PrimitiveListRef.slot()


def _cells(**at: nu.Nu | str | int) -> nu.List:
    """The running plane's live cells, a kv window of them (:func:`nuspace.ops.node.children`)."""
    return ops.node.children(here_id(), exclude_planes=True, **at)  # type: ignore[arg-type]


def _wake() -> nu.Nu:
    """A change to the running plane's order or membership. A rename or a cell's own write is none."""
    return nu.OnAny(
        Space.entries[here_id()].children.on_order_change(), on_children_change(here_id())
    )


def _newest(size: int) -> nu.List:
    """The running plane's newest ``size`` live cells, oldest first. Two seeks and O(size) reads."""

    def read(last: nu.ObjectRef) -> nu.List:
        at = nu.Str(last)
        before = _cells(before=at, limit=size)
        with_last = nu.If(a_cell(at), before + nu.List.of(at), before)
        return nu.List(nu.List(with_last)[-size:])

    last = Space.entries[here_id()].children.last(default="")
    return nu.List(nu.let(lambda at: nu.If(nu.Str(at) == "", nu.List.create(), read(at)), at=last))


def _head(size: int) -> nu.List:
    """A newest first window: every live cell from the first to :attr:`Window.until`, it included when live.

    Unanchored, or at an anchor the plane no longer holds: the first ``size``.
    """
    entries = Space.entries[here_id()].children

    def read(at: nu.ObjectRef) -> nu.List:
        u = nu.Str(at)
        holds = Window.until.exists().and_(entries.contains(u))
        upto = nu.let(
            lambda before: nu.If(a_cell(u), nu.List(before) + nu.List.of(u), before),
            before=_cells(before=u),
        )
        return nu.List(nu.If(holds, upto, _cells(limit=size)))

    return nu.List(nu.let(read, at=Window.until.fallback("")))


def window_ids(size: int, *, tail: bool, head: bool = False) -> nu.List:
    """The running plane's window, in order. A read: O(window), never O(plane).

    Anchored (:attr:`Window.after` set to an id the plane holds, or
    ``""``), the live cells after it: every one to the end for ``tail``,
    else :attr:`Window.size` of them (``size`` until a load sets it).
    Unanchored, or at an anchor the plane no longer holds (transferred
    out): the newest ``size`` for ``tail``, else the first ``size``. For
    ``head`` (a newest first List) every live cell from the first to
    :attr:`Window.until`, the first ``size`` while unanchored. Read in the
    run, under :class:`Window`'s store.
    """
    if head:
        return _head(size)
    entries = Space.entries[here_id()].children
    held = Window.size.fallback(size)

    def read(at: nu.ObjectRef) -> nu.List:
        a = nu.Str(at)
        holds = Window.after.exists().and_((a == "").or_(entries.contains(a)))
        if tail:
            anchored = nu.If(a == "", _cells(), _cells(after=a))
            return nu.List(nu.If(holds, anchored, _newest(size)))
        from_anchor = nu.If(holds.and_(a != ""), _cells(after=a, limit=held), _cells(limit=held))
        return nu.List(from_anchor)

    return nu.List(nu.let(read, at=Window.after.fallback("")))


# --- Passes --------------------------------------------------------------------------------


def _read(cls: type[List]) -> nu.Nu:
    """The window pass: :func:`window_ids` read on every change to the plane's order, membership or window.

    Writes :attr:`Window.ids` only when they moved, so the painter and a
    windowed executor wake once per real change. A window that follows
    anchors itself before the first cell it read, so an append never
    pushes one out.
    """
    wake = nu.OnAny(
        _wake(), Window.after.on_change(), Window.size.on_change(), Window.until.on_change()
    )
    tail = cls.starts_newest()

    def pinned(first: nu.Nu) -> nu.Nu:
        def pin(prev: nu.ObjectRef) -> nu.Nu:
            before = nu.List(prev)
            return Window.after.set(nu.Str(nu.If(before.len() > 0, before[0], "")))

        return nu.let(pin, prev=_cells(before=nu.Str(first), limit=1))

    def wrote(ids: nu.ObjectRef) -> nu.Nu:
        now = nu.List(ids)
        changed = nu.IfDo(now != nu.List(Window.ids.fallback([])), Window.ids.set(now))
        if cls.newest_first:
            # Anchored at the last cell read, so a cell landing at the start never pushes one out.
            loose = Window.until.exists().not_().and_(now.len() > 0)
            return changed >> nu.IfDo(loose, Window.until.set(nu.Str(now[-1])))
        if not tail:
            return changed
        loose = Window.after.exists().not_().and_(now.len() > 0)
        return changed >> nu.IfDo(loose, pinned(now[0]))

    return nu.Reconcile(atomic(wake), atomic(nu.let(wrote, ids=cls.window_ids())))


def _painted(ref: PlaneRef, ids: nu.Nu, wake: nu.Nu) -> nu.Nu:
    """``ids`` on the browser by change: cleared at start, then what moved since the last paint, on every ``wake``.

    What was sent lives in the painter's own frame: the browser holds
    exactly that, so a pass ships only the difference.
    """

    def painter(sent: nu.ObjectRef) -> nu.Nu:
        def paint(now: nu.ObjectRef) -> nu.Nu:
            shipped = ship_ops(ListOps(sent, now), ref.arrangement.insert, ref.arrangement.remove)
            return shipped >> sent.set(nu.List(now))

        return ref.arrangement.clear() >> nu.Reconcile(atomic(wake), nu.let(paint, now=atomic(ids)))

    return nu.let(painter, sent=nu.List.create())


def _loaded(cls: type[List], event: nu.Nu) -> nu.Nu:
    """One ``arrangement.near_edge``: :attr:`List.page` more cells at that edge of the window.

    ``start``: up to a page of older cells, the anchor moved before them
    (and a window that does not follow a page longer, so its end stays).
    ``end``: a window that does not follow a page longer when cells follow
    its last; one that follows holds every cell to the end already. A
    newest first window holds from the first already, and grows at ``end``
    by up to a page of older cells, its anchor moved to the last of them.
    An edge with nothing beyond, an unknown edge or an empty window loads
    nothing.
    The cells already loaded stay. The window is read in the same commit
    (:func:`window_ids`), not taken from :attr:`Window.ids`, so asks that
    land before the window pass ran each load their own page.
    """
    edge = nu.Str(nu.Dict(event).get_item("edge", ""))
    page = cls.page

    def load(shown: nu.ObjectRef) -> nu.Nu:
        ids = nu.List(shown)
        first, last = nu.Str(ids[0]), nu.Str(ids[-1])

        def older(prev: nu.ObjectRef) -> nu.Nu:
            before = nu.List(prev)
            more = before.len() > page
            anchored = Window.after.set(nu.Str(nu.If(more, before[0], "")))
            longer = Window.size.set(ids.len() + nu.Int(nu.If(more, page, before.len())))
            grown = anchored if cls.starts_newest() else longer >> anchored
            return nu.IfDo(before.len() > 0, grown)

        def newer(nxt: nu.ObjectRef) -> nu.Nu:
            return nu.IfDo(nu.List(nxt).len() > 0, Window.size.set(ids.len() + page))

        def past(nxt: nu.ObjectRef) -> nu.Nu:
            more = nu.List(nxt)
            return nu.IfDo(more.len() > 0, Window.until.set(nu.Str(more[-1])))

        if cls.newest_first:
            return nu.IfDo(edge == wire.END, nu.let(past, nxt=_cells(after=last, limit=page)))

        start = nu.IfDo(
            edge == wire.START, nu.let(older, prev=_cells(before=first, limit=page + 1))
        )
        if cls.starts_newest():
            return start
        return start >> nu.IfDo(edge == wire.END, nu.let(newer, nxt=_cells(after=last, limit=1)))

    def checked(shown: nu.ObjectRef) -> nu.Nu:
        return nu.IfDo(nu.List(shown).len() > 0, load(shown))

    return atomic(nu.let(checked, shown=cls.window_ids()))


# --- The mixin -----------------------------------------------------------------------------


class List(Arrangement):
    """Core order is what you see: every cell, or with :attr:`lazy` a window that grows at its edges. Keeps no State.

    Attributes:
        lazy: Hold a window of the cells and grow it on ``arrangement.near_edge``,
            not every cell.
        window: How many cells a lazy List starts with.
        page: How many cells one ``arrangement.near_edge`` adds.
        newest_first: Core order is newest first, as in a feed: whoever
            adds puts new cells at the start. A lazy window then holds from
            the first cell on, takes in every cell landing at the start, and
            loads older ones at the ``end`` edge. The browser's scroll anchor
            keeps the reader where they are as cells land above. Not with
            ``viewport.Follow``, which keeps the other end in view.
    """

    kind: ClassVar[str] = wire.LIST
    lazy: ClassVar[bool] = False
    window: ClassVar[int] = 60
    page: ClassVar[int] = 20
    newest_first: ClassVar[bool] = False

    @classmethod
    def loads_lazily(cls) -> bool:
        """``arrangement.lazy.enabled``: :attr:`lazy`."""
        return cls.lazy

    @classmethod
    def starts_newest(cls) -> bool:
        """Whether a lazy window starts at the newest cells: ``viewport.Follow`` is in the line."""
        return issubclass(cls, Follow)

    @classmethod
    def window_ids(cls) -> nu.List:
        """This line's window, as :func:`window_ids` reads it."""
        return window_ids(cls.window, tail=cls.starts_newest(), head=cls.newest_first)

    @classmethod
    def around(cls, prog: nu.Nu, *, tab: bool) -> nu.Nu:
        """A lazy List: ``prog`` with the run's :class:`Window` store bound and the window pass beside it.

        On a tab always; headless only for an executor that runs the window
        (``windowed``), else there is nothing to read it. A List that is
        not lazy wraps nothing.

        Raises:
            TypeError: A windowed executor on a List that is not lazy: it has
                no window to run. ``newest_first`` with ``viewport.Follow``.
        """
        if cls.newest_first and cls.starts_newest():
            msg = f"{cls.__name__}: newest_first keeps the start in view, Follow the end: pick one"
            raise TypeError(msg)
        windowed = cls.executor.windowed  # type: ignore[attr-defined]
        if not cls.lazy:
            if windowed:
                msg = f"{cls.__name__}: a windowed executor needs lazy = True"
                raise TypeError(msg)
            return prog
        if not tab and not windowed:
            return prog
        passes = policies.kept(_read(cls), "plane window", here_id())
        both = nu.ParallelAsync(passes, prog)
        return nu.With(nustd.kv.memory_navigator(tags=(Window,)), body=both)

    @classmethod
    def reactions(cls, ref: PlaneRef) -> list[nu.Nu]:
        """The painter; a lazy List also the load on ``arrangement.near_edge``, each ask in turn."""
        if not cls.lazy:
            return [_painted(ref, _cells(), _wake())]
        painter = _painted(ref, Window.ids.fallback([]), Window.ids.on_change())
        loads = nu.ReactEvery(
            ref.arrangement.on_near_edge(),
            lambda e: policies.isolated(_loaded(cls, e), "plane load"),
        )
        return [painter, loads]
