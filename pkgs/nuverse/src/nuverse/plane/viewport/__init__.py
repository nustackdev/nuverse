"""Viewport: the plane's body on screen.

- :class:`Scroll` (:mod:`.scroll`): the prog reads and drives the scroll.
- :class:`Screen` (:mod:`.screen`): the prog reads the body's size.
- :class:`Virtualize` (:mod:`.virtualize`): the browser mounts only the cells near the view.
- :class:`Follow` (:mod:`.follow`): the body keeps its end in view as it grows.
"""

from __future__ import annotations

from .base import Viewport
from .follow import Follow
from .screen import Screen
from .scroll import Scroll
from .virtualize import Virtualize


__all__ = ["Follow", "Screen", "Scroll", "Viewport", "Virtualize"]
