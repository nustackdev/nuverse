"""``List``, the driver half: core order is what you see.

The prog paints ``cells``, the plane's live cells in core order (a
window of them when a paging policy such as :class:`~.tail.Tail` is in the
line), again on every membership change. Reorder
is a SpaceRef ``move`` the browser sends to the core; the prog sees it
through its watch, as it sees an agent's.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

import nu
from nuspace.ops.brackets import atomic
from nuspace.web.refs.plane import CAP_LIST


if TYPE_CHECKING:
    from nuspace.web.refs.plane import PlaneRef


__all__ = ["List"]


class List:
    """Core order is what you see. List or Layout, exactly one per line."""

    cap: ClassVar[str] = CAP_LIST

    @classmethod
    def _arms(cls, ref: PlaneRef) -> list[nu.Nu]:
        items, wake = cls.items, cls.wake  # type: ignore[attr-defined]
        painter = nu.Reconcile(
            atomic(wake()), nu.let(lambda cells: ref.set_cells(cells), cells=atomic(items()))
        )
        return [painter]
