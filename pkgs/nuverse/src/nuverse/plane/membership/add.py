"""``Add``: new cells, each needing an arrangement.

Under List an add is structural: the browser sends SpaceRef ``create``
with an anchor and the core makes it there, so the prog hears nothing.
Under Layout an add writes the space and the rows both, so it goes to the
more specific owner, the prog: ``membership.add {token, at, spec?}``, ``at``
the whole rows with ``token`` where the cell goes. The prog appends the
cell (the core create, as SpaceRef's), puts the id where the token sits
(:func:`~nuverse.plane.arrangement.swapped`), writes State and answers
``membership.added``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

import nu
import nuspace
from nuspace.kernel.here import here_id
from nuspace.ops.brackets import atomic
from nuspace.utils import policies
from nuspace.web.ops.space import create

from ..arrangement.layout import Layout, LayoutHeld, LayoutReconcile, LayoutState, LayoutSwapped
from .base import Membership


if TYPE_CHECKING:
    from nuspace.web.refs.plane import PlaneRef


__all__ = ["Add", "add"]


def add(ref: PlaneRef, event: nu.Nu) -> nu.Nu:
    """One ``membership.add`` under Layout: the cell appended, placed at the token, State written, answered.

    Two commits, the space's then State's: they are two stores. The
    healer may put the new cell last in between; the rows written here are
    the last word: the browser's rows with the id at the token, kept to
    the cells State holds and the new one (:func:`~nuverse.plane.arrangement.reconcile`).
    O(rows), never O(plane).
    """
    said = nu.Dict(event)
    token = nu.Str(said.get_item("token", ""))
    at = said.get_item("at", [])
    spec = nu.Str(said.get_item("spec", ""))

    slot = nuspace.Cell.from_id(here_id()).state(LayoutState).layout

    def made(id: nu.ObjectRef, name: nu.ObjectRef) -> nu.Nu:
        def put(now: nu.ObjectRef) -> nu.Nu:
            cells = nu.List(LayoutHeld(now)) + nu.List.of(id)
            return slot.set(nu.List(LayoutReconcile(LayoutSwapped(at, token, id), cells)))

        placed = atomic(nu.let(put, now=slot.fallback([])))
        answer = ref.membership.added(token, nu.Str(id), nu.Str(name))
        return create("cell", here_id(), spec, "", id_into=id, name_into=name) >> placed >> answer

    return nu.let(made, id="", name="")


class Add(Membership):
    """New cells: at an anchor under List (SpaceRef), at a spot in the rows under Layout (the prog).

    Attributes:
        add_enabled: Whether adding starts on.
    """

    add_enabled: ClassVar[bool] = True

    @classmethod
    def adds(cls) -> bool:
        """``add_enabled``."""
        return cls.add_enabled

    @classmethod
    def reactions(cls, ref: PlaneRef) -> list[nu.Nu]:
        """Under Layout, the ``membership.add`` handler; under List, nothing to hear."""
        if not issubclass(cls, Layout):
            return []

        def heard(event: nu.ObjectRef) -> nu.Nu:
            return policies.isolated(add(ref, event), "plane add")

        return [nu.ReactEvery(ref.membership.on_add(), heard)]
