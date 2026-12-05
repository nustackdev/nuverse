"""A plane cell: a new empty plane under its own, and a link to it in its place.

The first run makes the plane, an empty one nested under the cell's own,
and keeps its id in the cell's state. Every run after finds it there, so
a restart or a reload never makes a second one. The link follows the
plane: rename it or change its icon and the link draws again.
"""

from __future__ import annotations

import nu
import nuspace
import nuspace.web
import nustd.kv
import nustd.ui
from nuspace.ops.node import free_name
from nuspace.places import here_container
from nuspace.specs import CellSpec
from nuverse import installs
from nuverse.planes import empty

from .. import source


__all__ = ["CELL", "NAME", "Made", "out"]


#: What a new plane is called until it is renamed, when no sibling has it.
NAME = "Untitled"


class Made(nu.Shape):
    """The cell's state: the id of the plane it made."""

    plane = nustd.kv.StrRef.slot()


LINK = nustd.ui.PageLinkRef("plane")


def _make(held: nu.Ref) -> nu.Nu:
    """An empty plane under the cell's own, its id into ``held``. Brackets itself."""
    return nu.let(
        lambda parent: nuspace.specs.install(
            empty.PLANE, parent=nu.Str(parent), name=free_name(nu.Str(parent), NAME), into=held
        ),
        parent=nu.Str(here_container()),
    )


def _shown(plane: nu.Nu) -> nu.Nu:
    """The link to ``plane``, drawn again whenever its row changes."""
    pid = nu.Str(plane)
    draw = nuspace.web.link(LINK, pid)
    return nuspace.bracketed(draw >> nu.ReactEvery(nuspace.plane.on_change(pid), draw))


def out() -> nu.Nu:
    """Make the plane on the first run, then show the link to it for as long as the cell runs."""
    held = nuspace.at(".").state(Made).plane
    first = nu.let(
        lambda made: nu.IfDo(nu.Str(made) == "", _make(held)),
        made=nuspace.atomic(held.fallback("")),
    )
    return first >> nu.let(_shown, plane=nuspace.atomic(held))


CELL = CellSpec(
    "plane",
    "Plane",
    description="A new plane under this one, and a link to it here.",
    group="Planes",
    icon="file-plus",
    install=installs.cell(source(__name__)),
)
