"""Arrangement: where the plane's cells sit, at most one per plane.

- :class:`List` (:mod:`.list`): core order, every cell or a lazy :class:`Window` of it.
- :class:`Layout` (:mod:`.layout`): rows of cells and strips kept in
  :class:`LayoutState`, with the rows' rules (:func:`reconcile`,
  :func:`swapped`, :func:`held`, :func:`placed`, :func:`shown`,
  :func:`marked`) and their hosts.
"""

from __future__ import annotations

from .base import Arrangement
from .layout import (
    Layout,
    LayoutHeld,
    LayoutMarked,
    LayoutPlaced,
    LayoutReconcile,
    LayoutShown,
    LayoutState,
    LayoutSwapped,
    held,
    marked,
    placed,
    reconcile,
    shown,
    swapped,
)
from .list import List, Window, window_ids


__all__ = [
    "Arrangement",
    "Layout",
    "LayoutHeld",
    "LayoutMarked",
    "LayoutPlaced",
    "LayoutReconcile",
    "LayoutShown",
    "LayoutState",
    "LayoutSwapped",
    "List",
    "Window",
    "held",
    "marked",
    "placed",
    "reconcile",
    "shown",
    "swapped",
    "window_ids",
]
