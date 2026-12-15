"""``Remove``: cells removed, always a SpaceRef ``remove``.

The prog hears it through its watch. Under Layout, once the core says the
cell was removed, Layout's healer marks it removed at its spot in the rows
(painted out, back there on restore), and takes it out once it leaves the
plane.
"""

from __future__ import annotations

from typing import ClassVar

from .base import Membership


__all__ = ["Remove"]


class Remove(Membership):
    """Cells removed, always a SpaceRef ``remove``: the prog hears it through its watch.

    Attributes:
        remove_enabled: Whether removing starts on.
    """

    remove_enabled: ClassVar[bool] = True

    @classmethod
    def removes(cls) -> bool:
        """``remove_enabled``."""
        return cls.remove_enabled
