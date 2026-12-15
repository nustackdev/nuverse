"""``Follow``: the body keeps its end in view as it grows (``viewport.follow {mode: "bottom"}``).

Sent once on first paint, after the switches; the browser applies it
whatever they say, so it needs no ``Scroll``. Scrolling up pauses it, back
at the end resumes it. A List in the same line starts at its newest cells.
"""

from __future__ import annotations

from .base import Viewport


__all__ = ["Follow"]


class Follow(Viewport):
    """The body follows its end as it grows."""

    @classmethod
    def follows(cls) -> bool:
        """Always: it is what the mixin is."""
        return True
