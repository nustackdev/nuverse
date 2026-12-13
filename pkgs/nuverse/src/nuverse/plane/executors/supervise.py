"""``supervise``: every live cell, kept running where ``place`` puts it, followed one cell at a time."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from nuverse.progs import blocks

from .base import Executor


if TYPE_CHECKING:
    from collections.abc import Callable

    import nu


__all__ = ["Supervise", "supervise"]


@dataclass(frozen=True)
class Supervise(Executor):
    """Every live cell supervised, the same on a tab and headless: :func:`nuverse.progs.blocks.supervise`.

    One run per cell, started when the cell is added, linked, transferred in
    or restored and ended when it leaves: O(1) per change whatever the
    plane holds, and a rename or a move wakes nothing.
    """

    place: Callable[..., nu.Nu] = blocks.in_process

    def term(self, plane: type) -> nu.Nu:
        """One kept arm per live cell of the running plane. Never returns."""
        return blocks.supervise(self.place)


def supervise(place: Callable[..., nu.Nu] = blocks.in_process) -> Supervise:
    """Every live cell, each where ``place`` puts it (:mod:`nuverse.progs.blocks.placements`)."""
    return Supervise(place)
