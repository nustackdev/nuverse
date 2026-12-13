"""Executors that page what a tab shows: :func:`lazy_list`.

``lazy_list`` runs a List plane newest last, older on scroll up. On a tab
it supervises a window of the newest live cells only, never all of them:
:func:`window` reads the tail of the entries, O(page). It paints the window
as ``arrangement.cells`` and follows the bottom. When ``viewport.scrolled``
says the top is within a screen, the window grows a page; the browser
keeps the view where it was as ids land above. The window is the slot's
run's own (one person scrolled up in one slot), so it lives in the run:
:class:`Window`, in a store bound around the executor for that run alone.
Headless there is no window: every live cell runs.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar

import nu
import nustd.kv
from nuspace.kernel.here import here_id
from nuspace.ops.brackets import atomic
from nuspace.shapes import Space
from nuspace.shapes.node import PLANE
from nuspace.utils import policies
from nuspace.web.refs.plane import here, viewport
from nuverse.progs import blocks
from nuverse.progs.blocks.children import membership

from .._mixin import on_tab
from ..arrangement import List
from ..viewport import Scroll
from .base import Executor


if TYPE_CHECKING:
    from collections.abc import Callable


__all__ = ["PAGE", "SLACK", "LazyList", "Window", "lazy_list", "more", "window"]


#: Cells in a window at first, and what each growth adds.
PAGE = 20

#: Entries read past the window, so a few removed ones never leave it short.
SLACK = 8


class Window(nu.Shape):
    """A lazy list run's window. Its store lives as long as the run.

    ``size`` is how many of the newest cells it shows; ``grown_at`` the
    scroll height (``max``) the browser reported when it last grew. A
    report with the same ``max`` was sent before the grown window landed,
    so it never grows the window twice.
    """

    size = nustd.kv.IntRef.slot()
    grown_at = nustd.kv.FloatRef.slot()


def _tail(size: nu.IntArg) -> nu.List:
    """The newest ``size`` + :data:`SLACK` entries' ids, newest first."""
    log = Space.entries[here_id()].children
    return nu.List(nu.list(log.reversed_keys(limit=nu.Int(size) + SLACK)))


def _live(size: nu.IntArg) -> nu.List:
    """The live cells among :func:`_tail`, newest first."""
    log = Space.entries[here_id()].children

    def live(c: nu.Nu) -> nu.Bool:
        child = nu.Str(c)
        return log[child].removed_at.exists().not_().and_(Space.nodes[child].kind != PLANE)

    return nu.List(_tail(size).iter().filter(live).to_list())


def window(size: nu.IntArg) -> nu.List:
    """The running plane's newest ``size`` live cells, oldest first. A read: O(size), never O(plane)."""
    return nu.List(nu.List(_live(size)[: nu.Int(size)])[::-1])


def more(size: nu.IntArg) -> nu.Bool:
    """Whether older live cells may sit before the window.

    True when the read past the window found one, or read as far as it
    may: then a growth costs at most one read that grows to nothing, never
    a cell hidden for good.
    """
    full = _tail(size).len() == nu.Int(size) + SLACK
    return nu.Bool((_live(size).len() > nu.Int(size)).or_(full))


@dataclass(frozen=True)
class LazyList(Executor):
    """Newest last, older on scroll up: a window of the newest cells, a page more near the top."""

    requires: ClassVar[tuple[type, ...]] = (List, Scroll)
    paints_cells: ClassVar[bool] = True

    page: int = PAGE
    place: Callable[..., nu.Nu] = blocks.in_process

    def _size(self) -> nu.Int:
        return nu.Int(Window.size.fallback(self.page))

    def _items(self) -> nu.List:
        return window(self._size())

    def _wake(self) -> nu.Nu:
        return nu.OnAny(membership(), Window.size.on_change())

    def _grown(self, event: nu.Nu) -> nu.Nu:
        """One ``viewport.scrolled``: a page more when the top is within a screen and the last growth landed."""
        said = nu.Dict(event)
        top = nu.Float(said.get_item("top", 0))
        height = nu.Float(said.get_item("height", 0))
        tall = nu.Float(said.get_item("max", 0))
        size = self._size()
        near = top < height
        landed = nu.Float(Window.grown_at.fallback(-1.0)) != tall
        grow = Window.size.set(size + self.page) >> Window.grown_at.set(tall)
        return atomic(nu.IfDo(near.and_(landed).and_(more(size)), grow))

    def term(self, plane: type) -> nu.Nu:
        """On a tab: the window supervised and painted, grown on scroll, following the bottom. Headless: everything."""
        ref = here()
        name = "plane lazy_list"
        grower = nu.ReactLatest(
            ref.viewport.on_scrolled(), lambda e: policies.isolated(self._grown(e), name)
        )
        painter = nu.Reconcile(
            atomic(self._wake()),
            nu.let(lambda cells: ref.arrangement.show_cells(cells), cells=atomic(self._items())),
        )
        shown = nu.ParallelAsync(
            blocks.supervise(self.place, items=self._items, wake=self._wake),
            policies.isolated(ref.viewport.follow(viewport.FOLLOW_BOTTOM), name, here_id()),
            policies.kept(grower, name, here_id()),
            policies.kept(painter, name, here_id()),
        )
        start = atomic(Window.size.set(self.page))
        paged = nu.With(nustd.kv.memory_navigator(tags=(Window,)), body=start >> shown)
        return nu.IfDo(on_tab(), paged, blocks.supervise(self.place))


def lazy_list(page: int = PAGE, place: Callable[..., nu.Nu] = blocks.in_process) -> LazyList:
    """A List plane's executor: newest ``page`` cells first, a page more each time the top comes near.

    Requires ``List`` and ``Scroll`` in the line.
    """
    return LazyList(page, place)
