"""``supervise``: every live cell, kept running where ``place`` puts it."""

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
    """Every live cell supervised (:func:`nuverse.progs.blocks.supervise`), the same on a tab and headless."""

    place: Callable[..., nu.Nu] = blocks.in_process

    def term(self, plane: type) -> nu.Nu:
        """``supervise`` over the plane's membership."""
        return blocks.supervise(self.place)


def supervise(place: Callable[..., nu.Nu] = blocks.in_process) -> Supervise:
    """Every live cell, each where ``place`` puts it (:mod:`nuverse.progs.blocks.placements`)."""
    return Supervise(place)
