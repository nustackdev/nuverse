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
from nu.lang import UNSET
from nuspace.kernel.here import here_container
from nuspace.specs import CellSpec
from nuspace.utils.tree import parent_of
from nuspace.utils.watch import follow_chain
from nuverse import installs
from nuverse.planes import empty

from .. import source


__all__ = ["CELL", "Made", "out"]


class Made(nu.Shape):
    """The cell's state: the id of the plane it made."""

    plane = nustd.kv.StrRef.slot()


LINK = nustd.ui.PageLinkRef("plane")


def _make(held: nu.Ref) -> nu.Nu:
    """An empty plane under the cell's own, named by its id, its id into ``held``. Brackets itself."""
    spec = empty.PLANE
    return nu.let(
        lambda parent: spec.install(
            spec, parent=nu.Str(parent), name=UNSET, id_into=held, name_into=UNSET
        ),
        parent=nu.Str(here_container()),
    )


def _shown(plane: nu.Nu) -> nu.Nu:
    """The link to ``plane``, drawn again when its name or its icon changes.

    The name is its entry in its one parent, followed across a transfer
    (:func:`~nuspace.utils.watch.follow_chain` over that one hop); the
    icon is its node's. Nothing else of the plane wakes it.
    """
    pid = nu.Str(plane)
    hop = nu.List.of(parent_of(pid), pid)
    draw = nuspace.atomic(nuspace.web.link(LINK, pid))
    return follow_chain(hop, draw, also=nuspace.Space.nodes[pid].icon.on_change())


def out() -> nu.Nu:
    """Make the plane on the first run, then show the link to it for as long as the cell runs."""
    held = nuspace.Cell.from_entry(nuspace.Here.cell).state(Made).plane
    first = nu.let(
        lambda made: nu.IfDo(nu.Str(made) == "", _make(held)),
        made=nuspace.atomic(held.fallback("")),
    )
    return nu.tree.strip_forms(first >> nu.let(_shown, plane=nuspace.atomic(held)))


CELL = CellSpec(
    "plane",
    "Plane",
    description="A new plane under this one, and a link to it here.",
    group="Planes",
    icon="file-plus",
    install=installs.cell(source(__name__)),
)
