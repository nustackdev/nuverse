"""``Scrollbar`` and ``Screen``, the driver halves: caps only, in v0.

The UI halves carry everything (:class:`~nuspace.web.refs.plane.Scrollbar`
and :class:`~nuspace.web.refs.plane.Screen`): a prog reads ``current()``
and ``size()``, hears ``on_scroll()`` and ``on_size_change()``, and calls
``to_bottom()`` or ``follow()`` on ``here()`` itself. The driver halves
name the cap, so the browser sends the events, and add no arm.
"""

from __future__ import annotations

from typing import ClassVar

from nuspace.web.refs.plane import CAP_SCREEN, CAP_SCROLLBAR


__all__ = ["Screen", "Scrollbar"]


class Scrollbar:
    """The prog reads and drives the body's scroll."""

    cap: ClassVar[str] = CAP_SCROLLBAR


class Screen:
    """The prog reads the plane's size on screen."""

    cap: ClassVar[str] = CAP_SCREEN
