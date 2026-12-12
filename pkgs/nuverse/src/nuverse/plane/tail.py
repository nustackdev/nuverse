"""``Tail``, the driver half: newest last, older on scroll up. Needs List.

A Tail plane runs and shows a window, its newest live cells, never all
of them: :func:`window` reads the tail of the entries, O(page). The window
is the slot's run's own (one person scrolled up in one slot), so it lives
in the run: :class:`Window`, in a store bound around the prog for that run
alone and gone with it. A let would hold it as well, but nothing can
watch a let, and ``supervise`` and the painters wake on the window moving.

``near_start`` (the first cell shown came near the top while ``more``)
grows the window by a page. ``supervise`` keeps arms for the window, so
older cells start as they come into it; List paints it as ``cells``, Tail
paints ``more``. Headless there is no window: every live cell runs.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

import nu
import nustd.kv
from nuspace.kernel.here import here_id
from nuspace.ops.brackets import atomic
from nuspace.shapes import Space
from nuspace.shapes.node import PLANE
from nuspace.utils import policies
from nuspace.web.refs.plane import CAP_TAIL
from nuverse.progs.blocks.children import membership


if TYPE_CHECKING:
    from nuspace.web.refs.plane import PlaneRef


__all__ = ["PAGE", "SLACK", "Tail", "Window", "more", "window"]


#: Cells in a window at first, and what each ``near_start`` adds.
PAGE = 20

#: Entries read past the window, so a few removed ones never leave it short.
SLACK = 8


class Window(nu.Shape):
    """A Tail run's window: how many of the newest cells it shows. Its store lives as long as the run."""

    size = nustd.kv.IntRef.slot()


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
    may: then a ``near_start`` costs at most one read that grows to
    nothing, never a cell hidden for good.
    """
    full = _tail(size).len() == nu.Int(size) + SLACK
    return nu.Bool((_live(size).len() > nu.Int(size)).or_(full))


class Tail:
    """Newest last, older on scroll up: ``cells`` a window, ``more`` when older ones sit before it.

    Attributes:
        page: Cells in the window at first, and what each ``near_start`` adds.
    """

    cap: ClassVar[str] = CAP_TAIL
    page: ClassVar[int] = PAGE

    @classmethod
    def _size(cls) -> nu.Int:
        return nu.Int(Window.size.fallback(cls.page))

    @classmethod
    def _items(cls) -> nu.List:
        return window(cls._size())

    @classmethod
    def _wake(cls) -> nu.Nu:
        return nu.OnAny(membership(), Window.size.on_change())

    @classmethod
    def _around(cls, body: nu.Nu) -> nu.Nu:
        start = atomic(Window.size.set(cls.page))
        return nu.With(nustd.kv.memory_navigator(tags=(Window,)), body=start >> body)

    @classmethod
    def _arms(cls, ref: PlaneRef) -> list[nu.Nu]:
        size = cls._size()
        grown = atomic(nu.IfDo(more(size), Window.size.set(size + cls.page)))
        handler = nu.ReactEvery(
            ref.on_near_start(), lambda _: policies.isolated(grown, "plane near_start")
        )
        painter = nu.Reconcile(
            atomic(cls._wake()),
            nu.let(lambda m: ref.set_props(nu.Dict.of(more=m)), m=atomic(more(size))),
        )
        return [handler, painter]
