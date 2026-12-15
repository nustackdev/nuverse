"""``Virtualize``: the browser mounts only the cells near the view (``viewport.virtualize.enabled``).

The rest stand in at their kept heights. Opt-in: a cell that leaves the DOM
loses what it held there (an editor, an iframe, a form).
"""

from __future__ import annotations

from typing import ClassVar

from .base import Viewport


__all__ = ["Virtualize"]


class Virtualize(Viewport):
    """The browser mounts only the cells near the view.

    Attributes:
        virtualize_enabled: Whether it starts on.
    """

    virtualize_enabled: ClassVar[bool] = True

    @classmethod
    def virtualizes(cls) -> bool:
        """``virtualize_enabled``."""
        return cls.virtualize_enabled
