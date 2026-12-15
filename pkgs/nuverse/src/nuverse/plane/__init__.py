"""``nuverse.plane``: plane progs that draw themselves, built from a class line.

A plane is a base, mixins by category and an executor
(:mod:`nuspace.web.refs.plane` is the protocol it speaks)::

    from nuverse.plane import Plane, arrangement, membership, viewport

    class DocPlane(Plane, arrangement.Layout, membership.Add, membership.Remove, viewport.Scroll): ...
    out = DocPlane.build()

- :class:`Plane` (:mod:`.base`): the View settings (``width``, ``frame``,
  ``gutter``), the ``executor``, the ``reactions`` hook for a preset's
  own behaviour, and :meth:`Plane.build`, which checks the line and folds
  it.
- :mod:`.arrangement`: ``List`` or ``Layout``, at most one. List shows every
  cell or, lazy, a ``Window`` of them, Layout keeps its rows in ``LayoutState``.
- :mod:`.membership`: ``Add``, ``Remove``.
- :mod:`.viewport`: ``Scroll``, ``Screen``, ``Virtualize``, ``Follow``.
- :mod:`.executors`: :func:`~.executors.supervise`,
  :func:`~.executors.web.lazy_list`.
- :mod:`.presets`: :class:`DocPlane`, :class:`BoardPlane`,
  :class:`ListPlane`, :class:`ChatPlane`, each with the ``SOURCE`` a plane
  stores.

Each category is a package, one module per mixin and a ``base`` with the
category's class (:mod:`._mixin` has what they share). State under a plane
is flat (``nuspace.Cell.from_id(id).state(Shape)``): a mixin that keeps
anything declares its own Shape, its slots named after itself.
"""

from __future__ import annotations

from . import arrangement, executors, membership, viewport
from .base import Plane
from .presets import PRESETS, BoardPlane, ChatPlane, DocPlane, ListPlane


__all__ = [
    "PRESETS",
    "BoardPlane",
    "ChatPlane",
    "DocPlane",
    "ListPlane",
    "Plane",
    "arrangement",
    "executors",
    "membership",
    "viewport",
]
