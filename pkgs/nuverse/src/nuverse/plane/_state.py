"""Where a half keeps what it keeps: its own Shape, flat on the plane's State."""

from __future__ import annotations

from typing import TYPE_CHECKING, TypeVar, cast

import nu
import nustd.kv
from nu.lang import UNSET, Unset
from nuspace.kernel.here import here_id
from nuspace.shapes.state import State


if TYPE_CHECKING:
    from nu.lang import StrArg


__all__ = ["state_of"]

S = TypeVar("S", bound=nu.Shape)


def state_of(shape: type[S], plane: StrArg | Unset = UNSET) -> S:
    """``shape`` on ``plane``'s own State, ``State.nodes[plane]``: the running plane's when left out.

    Flat: the slots sit right under the node, beside every other Shape's
    on it, so a slot's name is the whole of its address there.
    """
    node = here_id() if plane is UNSET else plane
    return cast("S", State.nodes[node].to(nustd.kv.ShapeRef.slot(shape)))
