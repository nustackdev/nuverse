"""``Edit``, the driver half: membership changes, and the one that writes two owners' data.

Under List, add, remove and transfer are SpaceRef core ops the browser
sends itself: they write the space only. Under Layout an add writes the
space and the layout both, so it goes to the more specific owner, the
prog: ``add {token, at, spec?}``, ``at`` the whole rows with ``token``
where the cell goes. The prog makes the cell (the core create, as
SpaceRef's), puts the id where the token sits
(:func:`~.layout.swapped`), writes State, and answers
``created`` on the PlaneRef. Remove and transfer stay SpaceRef: the
Layout painter heals the rows once the core says the cell left.

The lock: while ``editable`` is false an add is refused (nothing made,
nothing answered). The browser hides the affordances too; the prog's
refusal is what holds when it does not.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

import nu
from nuspace.kernel.here import here_id
from nuspace.ops.brackets import atomic
from nuspace.utils import policies
from nuspace.web.ops.space import create
from nuspace.web.refs.plane import CAP_EDIT
from nuverse.progs.blocks.children import listed

from ._state import state_of
from .base import unlocked
from .layout import Layout, LayoutReconcile, LayoutState, LayoutSwapped


if TYPE_CHECKING:
    from nuspace.web.refs.plane import PlaneRef


__all__ = ["Edit", "add"]


def add(ref: PlaneRef, event: nu.Nu) -> nu.Nu:
    """One ``add`` under Layout: the cell made, placed at the token, State written, ``created`` answered.

    Two commits, the space's then State's: they are two stores. The
    painter may heal in between (the new cell last); the rows written here
    are the last word, and its next pass finds nothing to do.
    """
    said = nu.Dict(event)
    token = nu.Str(said.get_item("token", ""))
    at = said.get_item("at", [])
    spec = nu.Str(said.get_item("spec", ""))

    def made(id: nu.ObjectRef, name: nu.ObjectRef) -> nu.Nu:
        rows = LayoutReconcile(LayoutSwapped(at, token, id), listed())
        placed = atomic(state_of(LayoutState).layout.set(nu.List(rows)))
        answer = ref.created(token, nu.Str(id), nu.Str(name))
        return create("cell", here_id(), spec, "", id_into=id, name_into=name) >> placed >> answer

    return nu.let(made, id="", name="")


class Edit:
    """Change membership: add, remove, transfer. Under Layout the add is the prog's."""

    cap: ClassVar[str] = CAP_EDIT

    @classmethod
    def _arms(cls, ref: PlaneRef) -> list[nu.Nu]:
        # Under List the browser adds through SpaceRef: the prog has nothing to hear.
        if not issubclass(cls, Layout):
            return []
        lock = unlocked(cls.editable)  # type: ignore[attr-defined]

        def heard(event: nu.ObjectRef) -> nu.Nu:
            return policies.isolated(nu.IfDo(atomic(lock), add(ref, event)), "plane add")

        return [nu.ReactEvery(ref.on_add(), heard)]
