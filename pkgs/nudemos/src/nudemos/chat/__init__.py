"""The ``chat`` Plane: a thousand-message conversation, every message a cell, on :class:`~nuverse.plane.ChatPlane`.

A check of the plane protocol at size: newest last, older on scroll up,
only the window's cells run, each drawn bare.

- The thread is the plane's state (:class:`.kit.Thread`): each message
  keyed by the name of the cell that draws it.
- The composer is the plane's last cell; new messages land just above it.
  No sticky parts yet: it scrolls with the thread, which follows the bottom.

No agent behind it: the composer answers with a dummy reply, to test the wires.
"""

from __future__ import annotations

from dataclasses import dataclass

import nu
import nuspace
from nu.lang import UNSET, Unset
from nuspace.ops.brackets import atomic
from nuspace.specs import PlaneSpec
from nuverse import installs
from nuverse.plane import ChatPlane

from . import cells, kit


__all__ = ["PLANE"]


_BASE = installs.plane(
    ChatPlane,
    cells=(
        *(installs.Cell(name, cells.MESSAGE) for name in kit.SEED),
        installs.Cell("composer", cells.COMPOSER),
    ),
)


class _Made(nu.Shape):
    id = nu.ObjectRef.slot()


@dataclass(frozen=True)
class _Install:
    """The plane, then its thread seeded."""

    def __call__(
        self,
        spec: PlaneSpec,
        *,
        parent: nu.StrArg | Unset = UNSET,
        name: nu.StrArg | Unset = UNSET,
        id_into: nu.Ref | Unset = UNSET,
        name_into: nu.Ref | Unset = UNSET,
        before: nu.StrArg | Unset = UNSET,
        after: nu.StrArg | Unset = UNSET,
    ) -> nu.Nu:
        pid = nu.Str(_Made.id)
        thread = nuspace.Cell.from_id(pid).state(kit.Thread)
        seeded = atomic(
            thread.title.set("Chat with the agent")
            >> thread.count.set(len(kit.SEED))
            >> thread.messages.set(kit.SEED)
        )
        made = _BASE(
            spec,
            parent=parent,
            name=name,
            id_into=_Made.id,
            name_into=name_into,
            before=before,
            after=after,
        )
        handed = [] if id_into is UNSET else [atomic(id_into.set(pid))]
        return nu.let(_Made, nu.Sequential(made, seeded, *handed), id="")


PLANE = PlaneSpec(
    "chat",
    "Chat",
    group="Demos",
    icon="message-circle",
    description="A thousand-message chat, every message a cell, run from the bottom up.",
    install=_Install(),
)
