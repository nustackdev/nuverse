"""``Tail``: newest last, older on scroll up. A paging policy over List, not a UI capability.

The browser half is List's window (``more_before``, ``more_after``,
``near_start``, ``near_end``, the view kept as ids land above); Tail only
decides what the window holds, so it names no cap and needs List in the
line. A Tail plane runs and shows its newest live cells, never all of
them: :func:`window` reads the tail of the entries, O(page). The window is
the slot's run's own (one person scrolled up in one slot), so it lives in
the run: :class:`Window`, in a store bound around the prog for that run
alone and gone with it. A let would hold it as well, but nothing can
watch a let, and ``supervise`` and the painters wake on the window moving.

``near_start`` grows the window by a page. ``supervise`` keeps arms for the
window, so older cells start as they come into it; List paints it as
``cells``, Tail paints ``more_before`` (``more_after`` is always false: the
window ends at the newest). With Scrollbar in the line the body follows its
end. Headless there is no window: every live cell runs.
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
from nuspace.web.refs.plane import FOLLOW_BOTTOM
from nuverse.progs.blocks.children import membership

from .list_ import List
from .scroll import Scrollbar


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
    """Newest last, older on scroll up: List's window over the newest cells, a page more on ``near_start``.

    Attributes:
        page: Cells in the window at first, and what each ``near_start`` adds.
    """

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
        """Grow on ``near_start``, paint ``more_before``, and follow the end when Scrollbar is in the line.

        Raises:
            TypeError: The line has no List: a window is List's.
        """
        if not issubclass(cls, List):
            msg = f"{cls.__name__}: Tail pages a List window, put List in the line"
            raise TypeError(msg)
        size = cls._size()
        grown = atomic(nu.IfDo(more(size), Window.size.set(size + cls.page)))
        handler = nu.ReactEvery(
            ref.on_near_start(), lambda _: policies.isolated(grown, "plane near_start")
        )
        painter = nu.Reconcile(
            atomic(cls._wake()),
            nu.let(lambda m: ref.set_more(m, False), m=atomic(more(size))),
        )
        followed = [ref.follow(FOLLOW_BOTTOM)] if issubclass(cls, Scrollbar) else []
        return [*followed, handler, painter]
