"""``Screen``: the prog reads the body's size on screen (``ref.viewport.size()``, ``on_resized()``)."""

from __future__ import annotations

from typing import ClassVar

from .base import Viewport


__all__ = ["Screen"]


class Screen(Viewport):
    """The prog reads the body's size on screen.

    Attributes:
        screen_enabled: Whether size reports start on.
    """

    screen_enabled: ClassVar[bool] = True

    @classmethod
    def screens(cls) -> bool:
        """``screen_enabled``."""
        return cls.screen_enabled
