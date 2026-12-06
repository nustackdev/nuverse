"""A plane content lens: one plane's own items, as kind, then content key, then the item (:mod:`._content_lens`).

It starts on the plane its cell sits on. A dropdown picks another: the
planes holding content items, a page per kind (never every plane of the
space), listed again as a plane first gets an item of a kind.
"""

from __future__ import annotations

import nu
import nuspace
from nuspace.kernel.here import here_container
from nuspace.specs import CellSpec, content_specs
from nuverse import installs

from .. import source
from ._content_lens import picked
from ._options import plane_options


__all__ = ["CELL", "out"]


def out() -> nu.Nu:
    """The dropdown and the picked plane's items as columns, for as long as the cell runs."""
    held = nuspace.State.entities_by_kind
    moved = nu.OnAny(*(held[name].nodes.on_children_change() for name in content_specs()))
    return picked(plane_options(here_container()), here_container(), moved)


CELL = CellSpec(
    "plane_content_lens",
    "Plane content lens",
    description="Browses one plane's own content items by kind, raw and rendered. This plane first.",
    group="Debugging",
    icon="folder-open",
    install=installs.cell(source(__name__)),
)
