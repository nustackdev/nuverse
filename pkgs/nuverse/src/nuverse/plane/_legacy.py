"""Temporary: a plane's old ``Web.views`` row, taken into its halves' own State. Delete in a later release.

Before a plane's prog kept how it shows, the web device kept it for it:
``Web.views[plane] = {width, editable, layout}``. Nothing writes that slot
any more and nuspace no longer declares it, so it is read here through a
raw ref over the Web store's old key. Each half that kept one of these
takes its own (:meth:`Plane._adopt`, ``Layout._adopt``) at the start of a
run on a tab, only into slots still unset: the prog's word wins, and a
plane with no row left reads one key and writes nothing. The rows stay in
the Web store; they are not the prog's to drop.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
import nustd.kv
from nuspace.kernel.here import here_id
from nuspace.ops.brackets import atomic
from nuspace.web.shapes import Web


if TYPE_CHECKING:
    from collections.abc import Callable, Mapping


__all__ = ["adopted", "taken"]


#: The retired slot, ``Web.views``: a plain dict of rows by plane id.
_VIEWS = nustd.kv.DictRef("views", owner_shape=Web)


def taken(row: nu.Dict, slots: Mapping[str, nu.Ref]) -> nu.Nu:
    """Each of ``slots`` set from the field of the same name in ``row``, where the row has it and the slot is unset. Bare."""
    return nu.Sequential(
        *(
            nu.IfDo(row.contains(name).and_(slot.exists().not_()), slot.set(row[name]))
            for name, slot in slots.items()
        )
    )


def adopted(halves: list[Callable[[nu.Dict], nu.Nu]]) -> nu.Nu:
    """The running plane's old row read once, then each half's take of it, in one State commit."""
    # Extracted whole: a read of the ref is a view of a snapshot closed by the time it is walked.
    row = nu.Dict(nu.If(_VIEWS.exists(), _VIEWS.extract(), {})).get_item(here_id(), {})

    def take(held: nu.ObjectRef) -> nu.Nu:
        return atomic(nu.Sequential(*(half(nu.Dict(held)) for half in halves)))

    return nu.let(take, held=atomic(row))
