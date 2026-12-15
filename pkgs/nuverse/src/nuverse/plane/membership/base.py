"""``Membership``: the category every membership mixin (Add, Remove) is one of.

Each mixin in the line says its own switch (:meth:`Membership.adds`,
:meth:`Membership.removes`); the category paints them in one write. A
membership mixin needs an arrangement in the line (``Plane.check``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from .._mixin import Category


if TYPE_CHECKING:
    import nu
    from nuspace.web.refs.plane import PlaneRef


__all__ = ["Membership"]


class Membership(Category):
    """Which cells the plane holds."""

    category: ClassVar[str] = "membership"

    @classmethod
    def adds(cls) -> bool:
        """Whether ``membership.add.enabled`` starts on. Off unless ``Add`` is in the line."""
        return False

    @classmethod
    def removes(cls) -> bool:
        """Whether ``membership.remove.enabled`` starts on. Off unless ``Remove`` is in the line."""
        return False

    @classmethod
    def enable(cls, ref: PlaneRef) -> nu.Nu:
        """``membership.add.enabled`` and ``membership.remove.enabled``."""
        return ref.membership.enable(cls.adds(), cls.removes())
