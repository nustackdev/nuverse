"""The handler and painter pair of one kept prop: the browser's edit into State, State into the prop.

A kept prop (``width``, ``frame``, ``editable``) is the prog's: the half
bringing it keeps it in a State slot of its own Shape, shared by every
tab. The browser never keeps one; it sends ``prop {name, value}`` and
draws what the prog paints. Painting from the slot's own watch is what
makes an edit from another tab, or an agent's write, show up.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
from nuspace.ops.brackets import atomic
from nuspace.utils import policies


if TYPE_CHECKING:
    from collections.abc import Callable

    from nuspace.web.refs.plane import PlaneRef


__all__ = ["kept"]


def kept(
    ref: PlaneRef,
    name: str,
    slot: nu.Ref,
    default: object,
    paint: Callable[[nu.Nu], nu.Nu],
    *,
    valid: Callable[[nu.Nu], nu.Nu],
) -> tuple[nu.Nu, nu.Nu]:
    """The handler and the painter of the kept prop ``name``, kept in ``slot``.

    The handler writes each ``prop`` naming ``name`` to ``slot``, when
    ``valid``; the painter paints the slot's value on every change,
    ``default`` while unset or when what is there is not ``valid``. So a bad
    value never reaches the browser, from the menu or from anyone writing
    State.

    Args:
        ref: The running plane's own PlaneRef, the one it hears and paints.
        name: One of :data:`~nuspace.web.refs.plane.KEPT`, as the ``prop`` event names it.
        slot: Where the half keeps it: a slot of its own Shape on the plane's State.
        default: What the plane draws while the slot holds none: its preset's.
        paint: The prop's write on ``ref``, given the value.
        valid: Whether a value may be kept, a term.
    """

    def heard(event: nu.ObjectRef) -> nu.Nu:
        said = nu.Dict(event)
        value = said.get_item("value", None)
        ok = nu.Bool(said.get_item("name", "") == name).and_(valid(value))
        return policies.isolated(nu.IfDo(ok, atomic(slot.set(value))), "plane prop", name)

    def drawn(value: nu.ObjectRef) -> nu.Nu:
        return paint(nu.If(valid(value), value, default))

    handler = nu.ReactEvery(ref.on_prop(), heard)
    painter = nu.Reconcile(
        atomic(slot.on_change()), nu.let(drawn, value=atomic(slot.fallback(default)))
    )
    return handler, painter
