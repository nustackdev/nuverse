"""A plane lens: the lens (:mod:`.lens`) pointed at the plane its cell sits on."""

from __future__ import annotations

from nuspace.specs import CellSpec
from nuverse import installs


__all__ = ["CELL"]


_SOURCE = '''\
"""A lens on this plane. Point the shape and the prefix elsewhere to browse something else."""

import nuspace
from nuspace.kernel.here import here_container, here_id
from nuverse.cells.debugging.lens import out as lens


# The shape: what the lens expects to find. The prefix: where in the store
# it lives. Here, this plane.
out = lens(nuspace.shapes.Node, nuspace.Space.nodes[here_container()])
'''


CELL = CellSpec(
    "plane_lens",
    "Plane lens",
    description="Browses the plane the cell sits on as cascading columns.",
    group="Debugging",
    icon="layers",
    install=installs.cell(_SOURCE),
)
