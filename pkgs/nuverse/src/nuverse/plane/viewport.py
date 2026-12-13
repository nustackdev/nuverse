"""Viewport: the plane's body on screen. ``Scroll`` and ``Screen``.

With ``Scroll`` in the line a List's window slides on ``viewport.scrolled``
(:mod:`.arrangement`). A prog that needs more reads and drives them on its
own ref (``ref.viewport.scroll()``, ``on_scrolled()``, ``to_bottom()``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from nuspace.web.refs.plane.viewport import FOLLOW_BOTTOM, FOLLOW_NONE

from ._mixin import Category


if TYPE_CHECKING:
    import nu
    from nuspace.web.refs.plane import PlaneRef


__all__ = ["Screen", "Scroll", "Viewport"]


class Viewport(Category):
    """The body on screen.

    Attributes:
        scroll_enabled: Whether scroll reports and commands start on, when ``Scroll`` is in the line.
        screen_enabled: Whether size reports start on, when ``Screen`` is in the line.
        follows: ``viewport.follow`` with ``Scroll`` in the line: ``bottom`` keeps the
            end in view as the body grows (a List then holds its newest cells),
            ``none`` leaves it where the reader puts it.
    """

    category: ClassVar[str] = "viewport"
    scroll_enabled: ClassVar[bool] = True
    screen_enabled: ClassVar[bool] = True
    follows: ClassVar[str] = FOLLOW_NONE

    @classmethod
    def enable(cls, ref: PlaneRef) -> nu.Nu:
        """``viewport.scroll.enabled`` and ``viewport.screen.enabled``, and ``viewport.follow`` when it follows the bottom."""
        scrolls = issubclass(cls, Scroll) and cls.scroll_enabled
        screens = issubclass(cls, Screen) and cls.screen_enabled
        switches = ref.viewport.enable(scrolls, screens)
        if scrolls and cls.follows == FOLLOW_BOTTOM:
            return switches >> ref.viewport.follow(FOLLOW_BOTTOM)
        return switches


class Scroll(Viewport):
    """The prog reads and drives the body's scroll."""


class Screen(Viewport):
    """The prog reads the body's size on screen."""
