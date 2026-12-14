"""``nuverse.plane``: plane progs that draw themselves, built from a class line.

A plane is a base, mixins by category and an executor
(:mod:`nuspace.web.refs.plane` is the protocol it speaks)::

    class DocPlane(Plane, Layout, Add, Remove, Scroll): ...
    out = DocPlane.build()

- :class:`Plane` (:mod:`.base`): the View settings (``width``, ``frame``,
  ``gutter``), the ``executor``, and :meth:`Plane.build`, which checks the
  line and folds it.
- Arrangement (:mod:`.arrangement`): :class:`List` or :class:`Layout`, at
  most one. List shows a :class:`Window` of the plane, Layout keeps its
  rows in :class:`LayoutState`.
- Membership (:mod:`.membership`): :class:`Add`, :class:`Remove`.
- Viewport (:mod:`.viewport`): :class:`Scroll`, :class:`Screen`.
- Executors (:mod:`.executors`): :func:`~.executors.supervise`,
  :func:`~.executors.web.lazy_list`.
- :mod:`.presets`: :class:`DocPlane`, :class:`BoardPlane`,
  :class:`ListPlane`, :class:`ChatPlane`, each with the ``SOURCE`` a plane
  stores.

State under a plane is flat (``nuspace.Cell.from_id(id).state(Shape)``): a mixin that keeps
anything declares its own Shape, its slots named after itself.
"""

from __future__ import annotations

from . import executors
from ._mixin import Category, Mixin, on_tab
from .arrangement import (
    Arrangement,
    Layout,
    LayoutHeld,
    LayoutMarked,
    LayoutPlaced,
    LayoutReconcile,
    LayoutShown,
    LayoutState,
    LayoutSwapped,
    List,
    Window,
    held,
    marked,
    placed,
    reconcile,
    shown,
    swapped,
)
from .base import Plane
from .membership import Add, Membership, Remove
from .presets import PRESETS, BoardPlane, ChatPlane, DocPlane, ListPlane
from .viewport import Screen, Scroll, Viewport


__all__ = [
    "PRESETS",
    "Add",
    "Arrangement",
    "BoardPlane",
    "Category",
    "ChatPlane",
    "DocPlane",
    "Layout",
    "LayoutHeld",
    "LayoutMarked",
    "LayoutPlaced",
    "LayoutReconcile",
    "LayoutShown",
    "LayoutState",
    "LayoutSwapped",
    "List",
    "ListPlane",
    "Membership",
    "Mixin",
    "Plane",
    "Remove",
    "Screen",
    "Scroll",
    "Viewport",
    "Window",
    "executors",
    "held",
    "marked",
    "on_tab",
    "placed",
    "reconcile",
    "shown",
    "swapped",
]
