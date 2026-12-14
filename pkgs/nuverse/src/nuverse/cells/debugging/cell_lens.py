"""A lens on one cell of its plane, picked from a dropdown.

The dropdown lists the plane's cells in order and follows cells being added
or removed. Picking one restarts the lens on it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
import nuspace
import nustd.ui
import nustd.ui.lens
from nuspace.specs import CellSpec
from nuverse import installs

from ._options import cell_options, cell_page


if TYPE_CHECKING:
    from collections.abc import Callable


__all__ = ["CELL", "out"]


def out(plane: nu.StrArg, cell: nu.StrArg, shape: type, at: Callable[[nu.Nu], nu.Ref]) -> nu.Nu:
    """The dropdown and the lens on the picked cell, for as long as the cell runs.

    Args:
        plane: The plane whose cells it lists.
        cell: The cell running it, picked first when it is alone.
        shape: A shape class: what the lens expects to find.
        at: The ref that shape lives at, given the picked cell's id.
    """
    pick = nustd.ui.SelectRef("cell")
    lens = nustd.ui.lens.LensRef("lens")

    # The plane's cells in order, labelled by name, or by id when unnamed.
    options = nuspace.atomic(cell_options(plane))
    # The first listed cell that is not this one, or this one when it is alone.
    others = cell_page(plane).iter().filter(lambda c: c != cell).first(default=cell)
    first = nuspace.atomic(nu.Str(others))

    # browse never finishes: each pick cancels it and starts it on the new cell.
    browse = nu.let(
        lambda picked: nustd.ui.lens.browse(lens, shape, prefix=at(nu.Str(picked))),
        picked=nu.Str(pick),
    )
    lens_on_pick = nu.ReactLatest(pick.on_change(), browse, initial=True)
    # Cells added or removed on the plane: list them again.
    cells_moved = nu.ReactEvery(
        nuspace.atomic(nuspace.plane.on_children_change(plane)), pick.set_options(options)
    )
    return nu.tree.strip_forms(
        pick.set_options(options) >> pick.set(first) >> nu.ParallelAsync(lens_on_pick, cells_moved)
    )


_SOURCE = f'''\
"""A lens on one cell of this plane, picked from a dropdown. Point the shape and the prefix elsewhere to browse something else of it."""

import nuspace
from nuspace.kernel.here import here_container, here_id
from {__name__} import out as lens


# The shape: what the lens expects to find. The prefix, given the picked
# cell's id: where in the store it lives. Here, the picked cell.
out = lens(
    here_container(),
    here_id(),
    nuspace.shapes.Node,
    lambda picked: nuspace.Space.nodes[picked],
)
'''


CELL = CellSpec(
    "cell_lens",
    "Cell lens",
    description="Browses one cell of this plane, picked from a dropdown.",
    group="Debugging",
    icon="box",
    install=installs.cell(_SOURCE),
)
