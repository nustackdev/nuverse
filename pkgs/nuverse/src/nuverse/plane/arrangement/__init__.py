"""Arrangement: where the plane's cells sit, at most one per plane.

- :class:`List` (:mod:`.list`): core order, every cell or a lazy :class:`Window` of it.
- :class:`Layout` (:mod:`.layout`): rows of cells and strips kept in
  :class:`LayoutState`, with the rows' rules (:func:`reconcile`,
  :func:`swapped`, :func:`held`, :func:`placed`, :func:`shown`,
  :func:`marked`, :func:`named`, :func:`reflowed`) and their hosts, and
  :func:`reflow`, the rows laid out by the width on screen.
"""

from __future__ import annotations

from .base import Arrangement
from .layout import (
    Layout,
    LayoutHeld,
    LayoutMarked,
    LayoutNamed,
    LayoutPlaced,
    LayoutReconcile,
    LayoutReflowed,
    LayoutShown,
    LayoutState,
    LayoutSwapped,
    held,
    marked,
    named,
    placed,
    reconcile,
    reflow,
    reflowed,
    shown,
    swapped,
)
from .list import List, Window, window_ids


__all__ = [
    "Arrangement",
    "Layout",
    "LayoutHeld",
    "LayoutMarked",
    "LayoutNamed",
    "LayoutPlaced",
    "LayoutReconcile",
    "LayoutReflowed",
    "LayoutShown",
    "LayoutState",
    "LayoutSwapped",
    "List",
    "Window",
    "held",
    "marked",
    "named",
    "placed",
    "reconcile",
    "reflow",
    "reflowed",
    "shown",
    "swapped",
    "window_ids",
]
