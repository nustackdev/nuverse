"""``Executor``: what every executor carries."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar


if TYPE_CHECKING:
    import nu


__all__ = ["Executor"]


class Executor:
    """How a plane's children run.

    Attributes:
        requires: The mixins the plane's line must hold, checked at build.
        windowed: It runs the cells of ``List``'s window (:class:`~..arrangement.Window`),
            so the window is read headless too.
    """

    requires: ClassVar[tuple[type, ...]] = ()
    windowed: ClassVar[bool] = False

    def term(self, plane: type) -> nu.Nu:
        """The prog part that runs ``plane``'s children, on a tab and headless."""
        raise NotImplementedError
