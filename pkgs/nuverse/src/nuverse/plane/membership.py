"""Membership: which cells the plane holds. ``Add`` and ``Remove``, each needing an arrangement.

Under List an add is structural: the browser sends SpaceRef ``create``
with an anchor and the core makes it there, so the prog hears nothing.
Under Layout an add writes the space and the rows both, so it goes to the
more specific owner, the prog: ``membership.add {token, at, spec?}``, ``at``
the whole rows with ``token`` where the cell goes. The prog appends the
cell (the core create, as SpaceRef's), puts the id where the token sits
(:func:`~.arrangement.swapped`), writes State and answers
``membership.added``. Remove is SpaceRef always: once the core says the
cell was removed, Layout's healer marks it removed at its spot in the rows
(painted out, back there on restore), and takes it out once it leaves the
plane.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

import nu
import nuspace
from nuspace.kernel.here import here_id
from nuspace.ops.brackets import atomic
from nuspace.utils import policies
from nuspace.web.ops.space import create

from ._mixin import Category
from .arrangement import Layout, LayoutHeld, LayoutReconcile, LayoutState, LayoutSwapped


if TYPE_CHECKING:
    from nuspace.web.refs.plane import PlaneRef


__all__ = ["Add", "Membership", "Remove", "add"]


def add(ref: PlaneRef, event: nu.Nu) -> nu.Nu:
    """One ``membership.add`` under Layout: the cell appended, placed at the token, State written, answered.

    Two commits, the space's then State's: they are two stores. The
    healer may put the new cell last in between; the rows written here are
    the last word: the browser's rows with the id at the token, kept to
    the cells State holds and the new one (:func:`~.arrangement.reconcile`).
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


class Membership(Category):
    """Which cells the plane holds.

    Attributes:
        add_enabled: Whether adding starts on, when ``Add`` is in the line.
        remove_enabled: Whether removing starts on, when ``Remove`` is in the line.
    """

    category: ClassVar[str] = "membership"
    add_enabled: ClassVar[bool] = True
    remove_enabled: ClassVar[bool] = True

    @classmethod
    def enable(cls, ref: PlaneRef) -> nu.Nu:
        """``membership.add.enabled`` and ``membership.remove.enabled``: off for a subcategory not in the line."""
        adds = issubclass(cls, Add) and cls.add_enabled
        removes = issubclass(cls, Remove) and cls.remove_enabled
        return ref.membership.enable(adds, removes)


class Add(Membership):
    """New cells: at an anchor under List (SpaceRef), at a spot in the rows under Layout (the prog)."""

    @classmethod
    def reactions(cls, ref: PlaneRef) -> list[nu.Nu]:
        """Under Layout, the ``membership.add`` handler; under List, nothing to hear."""
        if not issubclass(cls, Layout):
            return []

        def heard(event: nu.ObjectRef) -> nu.Nu:
            return policies.isolated(add(ref, event), "plane add")

        return [nu.ReactEvery(ref.membership.on_add(), heard)]


class Remove(Membership):
    """Cells removed, always a SpaceRef ``remove``: the prog hears it through its watch."""
