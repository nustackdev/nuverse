"""Executors that run what a tab shows: :func:`lazy_list`.

``lazy_list`` runs exactly the cells of ``List``'s window
(:class:`~..arrangement.Window`), never the rest of the plane: a cell
sliding in starts, one sliding out is cancelled and its attempt ended
``interrupted``. The window is read and slid by
``List`` (:mod:`..arrangement`), on a tab and headless; headless nothing
slides it, so it runs the plane's open end, the newest cells for a plane
that follows the bottom.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar

import nu
from nuspace import ops
from nuspace.kernel.here import Here
from nuspace.ops.brackets import atomic
from nuspace.shapes import EXIT_INTERRUPTED, Space
from nuverse.progs import blocks

from ..arrangement import List, Window
from ..viewport import Scroll
from .base import Executor


if TYPE_CHECKING:
    from collections.abc import Callable


__all__ = ["LazyList", "lazy_list"]


def _ids() -> nu.List:
    return nu.List(Window.ids.fallback([]))


def _windowed(place: Callable[..., nu.Nu]) -> Callable[..., nu.Nu]:
    """``place``, and once a cell's arm is cancelled because it left the window, its attempt ended.

    The kernel ends an attempt its plane no longer wants (removed, edited,
    stopped); a cell that only slid out is still wanted by the plane, so
    the window ends it here. A cell still in the window (its run ending,
    say) is left as the kernel leaves it. One commit, a few point reads.
    """

    def placed(body: Callable[..., nu.Nu], **args: nu.Nu) -> nu.Nu:
        at, child = nu.Str(args["key"]), nu.Str(nu.List(args["cell"])[-1])
        attempt = Space.execs[Here.run].cells[at].attempt.fallback("")
        left = _ids().contains(child).not_()
        ended = nu.IfDo(left, ops.execs.end(Here.run, at, attempt, EXIT_INTERRUPTED))
        return nu.TryCatch(place(body, **args), finally_=atomic(ended))

    return placed


@dataclass(frozen=True)
class LazyList(Executor):
    """The window's cells, each supervised; one window read per change, O(window)."""

    requires: ClassVar[tuple[type, ...]] = (List, Scroll)
    windowed: ClassVar[bool] = True

    place: Callable[..., nu.Nu] = blocks.in_process

    def term(self, plane: type) -> nu.Nu:
        """``supervise`` over :attr:`Window.ids`, woken when they move."""
        return blocks.supervise(_windowed(self.place), items=_ids, wake=Window.ids.on_change)


def lazy_list(place: Callable[..., nu.Nu] = blocks.in_process) -> LazyList:
    """A List plane's executor: only the window's cells run. Requires ``List`` and ``Scroll`` in the line."""
    return LazyList(place)
