"""``Scroll``: the prog reads and drives the body's scroll.

With ``Scroll`` in the line a List's window grows on ``viewport.scrolled``
(:mod:`nuverse.plane.arrangement.list`). A prog that needs more reads and drives it on
its own ref (``ref.viewport.scroll()``, ``on_scrolled()``, ``to_bottom()``).
"""

from __future__ import annotations

from typing import ClassVar

from .base import Viewport


__all__ = ["Scroll"]


class Scroll(Viewport):
    """The prog reads and drives the body's scroll.

    Attributes:
        scroll_enabled: Whether scroll reports and commands start on.
    """

    scroll_enabled: ClassVar[bool] = True

    @classmethod
    def scrolls(cls) -> bool:
        """``scroll_enabled``."""
        return cls.scroll_enabled
