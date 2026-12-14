"""A lens: a shape in the store, browsed as cascading columns.

Its cell's prog names what to browse, ``SHAPE`` and ``PREFIX``, so a person
points it elsewhere by editing two lines.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import nustd.ui.lens
from nu.lang import UNSET, Unset
from nuspace.specs import CellSpec
from nuverse import installs


if TYPE_CHECKING:
    import nu


__all__ = ["CELL", "out"]


def out(shape: type, prefix: nu.Ref | Unset | None = UNSET) -> nu.Nu:
    """Browse ``shape`` at ``prefix``, for as long as the cell runs.

    Args:
        shape: A shape class: what the lens expects to find.
        prefix: A ref: where in the store that shape lives. UNSET means the
            root; so does None, which lens cells made before UNSET still pass.
    """
    lens = nustd.ui.lens.LensRef("lens")
    return nustd.ui.lens.browse(lens, shape, prefix=UNSET if prefix is None else prefix)


_SOURCE = f'''\
"""A lens: browses a shape as cascading columns. Point SHAPE and PREFIX elsewhere to browse something else."""

import nuspace
from nu.lang import UNSET
from {__name__} import out as lens


# SHAPE is a shape class: what the lens expects to find.
# PREFIX is a ref: where in the store that shape lives. UNSET means the root.
#
# One plane or cell, by id, for example the root plane:
#   SHAPE = nuspace.shapes.Node
#   PREFIX = nuspace.Space.nodes["root"]
SHAPE = nuspace.Space
PREFIX = UNSET


out = lens(SHAPE, PREFIX)
'''


CELL = CellSpec(
    "lens",
    "Lens",
    description="Browses the whole space, or any shape in it, as cascading columns.",
    group="Debugging",
    icon="scan-search",
    install=installs.cell(_SOURCE),
)
