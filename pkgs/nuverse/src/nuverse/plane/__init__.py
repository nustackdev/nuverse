"""``nuverse.plane``: plane progs that draw themselves, built from a class line.

A plane's prog supervises its cells and, on a tab, drives its PlaneRef
(:mod:`nuspace.web.refs.plane`, the protocol). One name on both sides:
``Layout`` here is the driver half of the PlaneRef's ``Layout``::

    class DocPlane(Plane, Layout, Edit, Scrollbar): ...
    out = DocPlane.build()

- :class:`Plane` (:mod:`.base`): ``supervise``, the first paint, the kept
  props; :meth:`Plane.build` folds the line. :func:`kept` (:mod:`.kept`):
  the handler and painter pair of one kept prop.
- The halves: :class:`List`, :class:`Layout`, :class:`Edit`,
  :class:`Scrollbar`, :class:`Screen`. List or Layout, exactly one.
- :class:`Tail` (:mod:`.tail`): a paging policy over List, newest last,
  older on scroll up. No cap of its own; it needs List in the line.
- :mod:`.presets`: :class:`DocPlane`, :class:`BoardPlane`,
  :class:`ListPlane`, :class:`ChatPlane`, each with the ``SOURCE`` a plane
  stores.

What a plane keeps is its prog's, and each half declares its own State
Shape next to the reactions that use it: :class:`Kept` (the base's
``width``, ``frame``, ``editable``), :class:`LayoutState` (``layout``).
There is no central state class, and nuspace's protocol holds none. State
under a plane is flat (:func:`state_of`): every Shape's slots sit side by
side under ``State.nodes[plane]``, so each half names its slots after
itself and what it keeps, never a name another half could take. A mixin of
one's own declares its Shape the same way.
"""

from __future__ import annotations

from ._state import state_of
from .base import Kept, Plane, on_tab, unlocked
from .edit import Edit
from .kept import kept
from .layout import Layout, LayoutReconcile, LayoutState, LayoutSwapped, reconcile, swapped
from .list_ import List
from .presets import PRESETS, BoardPlane, ChatPlane, DocPlane, ListPlane
from .scroll import Screen, Scrollbar
from .tail import Tail, Window, window


__all__ = [
    "PRESETS",
    "BoardPlane",
    "ChatPlane",
    "DocPlane",
    "Edit",
    "Kept",
    "Layout",
    "LayoutReconcile",
    "LayoutState",
    "LayoutSwapped",
    "List",
    "ListPlane",
    "Plane",
    "Screen",
    "Scrollbar",
    "Tail",
    "Window",
    "kept",
    "on_tab",
    "reconcile",
    "state_of",
    "swapped",
    "unlocked",
    "window",
]
