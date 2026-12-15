"""Membership: which cells the plane holds, each mixin needing an arrangement.

- :class:`Add` (:mod:`.add`): new cells.
- :class:`Remove` (:mod:`.remove`): cells removed.
"""

from __future__ import annotations

from .add import Add
from .base import Membership
from .remove import Remove


__all__ = ["Add", "Membership", "Remove"]
