"""``Scroll``: the prog reads and drives the body's scroll.

Turns on ``viewport.scrolled`` reports and the scroll commands; a prog
reads and drives them on its own ref (``ref.viewport.scroll()``,
``on_scrolled()``, ``to_bottom()``). Nothing else in the line needs it.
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
