"""``Arrangement``: the category every arrangement mixin (List, Layout) is one of, at most one per plane."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

import nu
from nuspace.kernel.here import here_id
from nuspace.ops.node import has_child
from nuspace.shapes import Space
from nuspace.shapes.node import PLANE

from .._mixin import Category


if TYPE_CHECKING:
    from nuspace.web.refs.plane import PlaneRef


__all__ = ["Arrangement", "a_cell"]


def a_cell(node: nu.StrArg) -> nu.Bool:
    """Whether ``node`` is a live cell of the running plane. Two point reads and a kind."""
    return nu.Bool(nu.If(has_child(here_id(), node), Space.nodes[node].kind != PLANE, False))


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
