"""The plane progs a space ships, each a class line with its ``SOURCE`` shim.

- :class:`DocPlane`, ``plane.doc``: a document. Rows in a layout, add a
  cell at a spot. What ``parallel.serve.async`` runs.
- :class:`BoardPlane`, ``plane.board``: a DocPlane at a dashboard's width.
- :class:`ListPlane`, ``plane.list``: core order is what you see, a
  window of it at a time; every cell runs.
- :class:`ChatPlane`, ``plane.chat``: newest last, older on scroll up,
  only the window's cells run (:func:`~.executors.web.lazy_list`), no
  frame around the cells.

A plane stores ``SOURCE``; the kernel builds the class where the run is
hosted, so a new nuverse changes every plane on it.
"""

from __future__ import annotations

from nuspace.web.refs.plane.viewport import FOLLOW_BOTTOM

from . import arrangement, membership, viewport
from .base import Plane
from .executors import web


__all__ = ["PRESETS", "BoardPlane", "ChatPlane", "DocPlane", "ListPlane"]


class DocPlane(Plane, arrangement.Layout, membership.Add, membership.Remove, viewport.Scroll):
    """A document: rows of cells and strips, add a cell where you want it."""

    NAME = "plane.doc"


class BoardPlane(DocPlane):
    """A DocPlane drawn at a dashboard's width."""

    NAME = "plane.board"
    width = "board"


class ListPlane(Plane, arrangement.List, membership.Add, membership.Remove, viewport.Scroll):
    """Core order is what you see, a window of it at a time. Every cell runs."""

    NAME = "plane.list"


class ChatPlane(Plane, arrangement.List, membership.Add, viewport.Scroll):
    """Newest last, older on scroll up, each cell bare."""

    NAME = "plane.chat"
    frame = "bare"
    follows = FOLLOW_BOTTOM
    executor = web.lazy_list()


#: Every preset, by name.
PRESETS: dict[str, type[Plane]] = {p.NAME: p for p in (DocPlane, BoardPlane, ListPlane, ChatPlane)}
