"""``Viewport``: the category every viewport mixin (Scroll, Screen) is one of.

Each mixin in the line says its own switch (:meth:`Viewport.scrolls`,
:meth:`Viewport.screens`); the category paints them in one write.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from nuspace.web.refs.plane.viewport import FOLLOW_BOTTOM, FOLLOW_NONE

from .._mixin import Category


if TYPE_CHECKING:
    import nu
    from nuspace.web.refs.plane import PlaneRef


__all__ = ["Viewport"]


class Viewport(Category):
    """The body on screen.

    Attributes:
        follows: ``viewport.follow`` with ``Scroll`` in the line: ``bottom`` keeps the
            end in view as the body grows (a List then holds its newest cells),
            ``none`` leaves it where the reader puts it.
    """

    category: ClassVar[str] = "viewport"
    follows: ClassVar[str] = FOLLOW_NONE

    @classmethod
    def scrolls(cls) -> bool:
        """Whether ``viewport.scroll.enabled`` starts on. Off unless ``Scroll`` is in the line."""
        return False

    @classmethod
    def screens(cls) -> bool:
        """Whether ``viewport.screen.enabled`` starts on. Off unless ``Screen`` is in the line."""
        return False

    @classmethod
    def enable(cls, ref: PlaneRef) -> nu.Nu:
        """``viewport.scroll.enabled`` and ``viewport.screen.enabled``, and ``viewport.follow`` when it follows the bottom."""
        scrolls = cls.scrolls()
        switches = ref.viewport.enable(scrolls, cls.screens())
        if scrolls and cls.follows == FOLLOW_BOTTOM:
            return switches >> ref.viewport.follow(FOLLOW_BOTTOM)
        return switches
