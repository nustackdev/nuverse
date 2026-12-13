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
        paints_cells: It paints ``arrangement.cells`` itself (a slice it
            runs), so ``List`` leaves the prop to it.
    """

    requires: ClassVar[tuple[type, ...]] = ()
    paints_cells: ClassVar[bool] = False

    def term(self, plane: type) -> nu.Nu:
        """The prog part that runs ``plane``'s children, on a tab and headless."""
        raise NotImplementedError
