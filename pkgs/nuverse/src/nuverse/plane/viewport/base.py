"""``Viewport``: the category every viewport mixin (Scroll, Screen, Virtualize, Follow) is one of.

Each mixin in the line says its own part (:meth:`Viewport.scrolls`,
:meth:`Viewport.screens`, :meth:`Viewport.virtualizes`,
:meth:`Viewport.follows`); the category paints the switches in one write,
then the follow command.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from nuspace.web.refs.plane.viewport import FOLLOW_BOTTOM

from .._mixin import Category


if TYPE_CHECKING:
    import nu
    from nuspace.web.refs.plane import PlaneRef


__all__ = ["Viewport"]


class Viewport(Category):
    """The body on screen."""

    category: ClassVar[str] = "viewport"

    @classmethod
    def scrolls(cls) -> bool:
        """Whether ``viewport.scroll.enabled`` starts on. Off unless ``Scroll`` is in the line."""
        return False

    @classmethod
    def screens(cls) -> bool:
        """Whether ``viewport.screen.enabled`` starts on. Off unless ``Screen`` is in the line."""
        return False

    @classmethod
    def virtualizes(cls) -> bool:
        """Whether ``viewport.virtualize.enabled`` starts on. Off unless ``Virtualize`` is in the line."""
        return False

    @classmethod
    def follows(cls) -> bool:
        """Whether the body follows its end from the start. Off unless ``Follow`` is in the line."""
        return False

    @classmethod
    def enable(cls, ref: PlaneRef) -> nu.Nu:
        """The three switches in one write, then ``viewport.follow`` bottom when the line follows."""
        switches = ref.viewport.enable(cls.scrolls(), cls.screens(), cls.virtualizes())
        if cls.follows():
            return switches >> ref.viewport.follow(FOLLOW_BOTTOM)
        return switches
