"""Viewport: the plane's body on screen. ``Scroll`` and ``Screen``, enable and nothing else in v2.

A prog that needs more reads and drives them on its own ref
(``ref.viewport.scroll()``, ``on_scrolled()``, ``to_bottom()``, ``follow()``);
an executor may too (:func:`~.executors.web.lazy_list`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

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
    """

    category: ClassVar[str] = "viewport"
    scroll_enabled: ClassVar[bool] = True
    screen_enabled: ClassVar[bool] = True

    @classmethod
    def enable(cls, ref: PlaneRef) -> nu.Nu:
        """``viewport.scroll.enabled`` and ``viewport.screen.enabled``: off for a subcategory not in the line."""
        scrolls = issubclass(cls, Scroll) and cls.scroll_enabled
        screens = issubclass(cls, Screen) and cls.screen_enabled
        return ref.viewport.enable(scrolls, screens)


class Scroll(Viewport):
    """The prog reads and drives the body's scroll."""


class Screen(Viewport):
    """The prog reads the body's size on screen."""
