"""The plane progs a space ships, each a class line with its ``SOURCE`` shim.

- :class:`DocPlane`, ``plane.doc``: a document. Rows in a layout, add a
  cell at a spot. What ``parallel.serve.async`` runs.
- :class:`BoardPlane`, ``plane.board``: a DocPlane at a dashboard's width.
- :class:`ListPlane`, ``plane.list``: core order is what you see.
- :class:`ChatPlane`, ``plane.chat``: newest last, older on scroll up (a
  Tail window over List, following its end), no frame around the cells.

A plane stores ``SOURCE``; the kernel builds the class where the run is
hosted, so a new nuverse changes every plane on it.
"""

from __future__ import annotations

from .base import Plane
from .edit import Edit
from .layout import Layout
from .list_ import List
from .scroll import Screen, Scrollbar
from .tail import Tail


__all__ = ["PRESETS", "BoardPlane", "ChatPlane", "DocPlane", "ListPlane"]


class DocPlane(Plane, Layout, Edit, Scrollbar):
    """A document: rows of cells and strips, add a cell where you want it."""

    NAME = "plane.doc"


class BoardPlane(DocPlane):
    """A DocPlane drawn at a dashboard's width."""

    NAME = "plane.board"
    width = "board"


class ListPlane(Plane, List, Edit, Scrollbar):
    """Core order is what you see."""

    NAME = "plane.list"


class ChatPlane(Plane, List, Tail, Edit, Scrollbar, Screen):
    """Newest last, older on scroll up, each cell bare."""

    NAME = "plane.chat"
    frame = "bare"


#: Every preset, by name.
PRESETS: dict[str, type[Plane]] = {p.NAME: p for p in (DocPlane, BoardPlane, ListPlane, ChatPlane)}
