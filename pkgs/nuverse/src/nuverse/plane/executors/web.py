"""Executors that run what a tab shows: :func:`lazy_list`.

``lazy_list`` runs exactly the cells of ``List``'s window
(:class:`~..arrangement.Window`), never the rest of the plane: a cell
loading in starts and keeps running, since the window only grows. The
window is read and grown by ``List`` (:mod:`..arrangement`), on a tab and
headless; headless nothing grows it, so it runs the plane's open end, the
newest cells for a plane that follows the bottom.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar

import nu
from nuverse.progs import blocks

from ..arrangement import List, Window
from ..viewport import Scroll
from .base import Executor


if TYPE_CHECKING:
    from collections.abc import Callable


__all__ = ["LazyList", "lazy_list"]


def _ids() -> nu.List:
    return nu.List(Window.ids.fallback([]))


@dataclass(frozen=True)
class LazyList(Executor):
    """The window's cells, each supervised; one window read per change, O(window)."""

    requires: ClassVar[tuple[type, ...]] = (List, Scroll)
    windowed: ClassVar[bool] = True

    place: Callable[..., nu.Nu] = blocks.in_process

    def term(self, plane: type) -> nu.Nu:
        """``supervise`` over :attr:`Window.ids`, woken when they move."""
        return blocks.supervise(self.place, items=_ids, wake=Window.ids.on_change)


def lazy_list(place: Callable[..., nu.Nu] = blocks.in_process) -> LazyList:
    """A List plane's executor: only the window's cells run. Requires ``List`` and ``Scroll`` in the line."""
    return LazyList(place)
