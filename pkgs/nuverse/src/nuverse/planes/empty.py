"""The empty plane: no cells, no child planes, on ``core.inproc-async``.

What a bare new plane is made from: the ``plane`` cell and quickstart's
"Make a page" make one. With nothing under it, it works as a folder too:
grouping in the sidebar is nesting.

Not registered yet, and named ``""``: the planes made from it record no
spec, as before. It joins the ``+`` list, first, with the core progs.
"""

from __future__ import annotations

from nuspace.specs import PlaneSpec, WebOptions
from nuverse.system import core


__all__ = ["PLANE"]


PLANE = PlaneSpec(
    "",
    "Empty",
    description="An empty plane. Add cells with /, or nest planes under it.",
    web=WebOptions(editable=True),
    prog=core.INPROC_ASYNC,
)
