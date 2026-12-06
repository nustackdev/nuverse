"""The empty plane: no cells, no child planes, on ``parallel.serve.async``.

What a bare new plane is made from: the ``plane`` cell and quickstart's
"Make a page" make one. With nothing under it, it works as a folder too:
grouping in the sidebar is nesting.

Registered first in nuverse's extension, as ``nuverse.empty``: the first
entry of the ``+`` list, and what the planes made from it record as spec.
"""

from __future__ import annotations

from nuspace.specs import PlaneSpec
from nuverse import installs
from nuverse.progs import parallel


__all__ = ["PLANE"]


PLANE = PlaneSpec(
    "empty",
    "Empty",
    description="An empty plane. Add cells with /, or nest planes under it.",
    install=installs.plane(parallel.serve.async_.SOURCE),
)
