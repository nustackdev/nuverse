"""Home's install tree and its spec: the plane the ``home`` role names, made where missing."""

from __future__ import annotations

from typing import TYPE_CHECKING

from nuspace.specs import PlaneSpec, registered_name
from nuverse.system.core import INPROC_ASYNC

from .. import roles
from . import CELLS, ICON, NAME


if TYPE_CHECKING:
    import nu


__all__ = ["PLANE", "ROLE", "install"]


#: The role that finds it.
ROLE = "home"


def install(spec: PlaneSpec | None = None, **placement: object) -> nu.Nu:
    """Home's install tree: its plane and cells where its role finds none, then its view and the role.

    Safe to run again: one per space, under root, whatever placement is
    asked (``placement`` is what a spec's install is called with, and is
    not used). Two commits when made.
    """
    del placement
    name = registered_name(PLANE if spec is None else spec)
    return roles.install(ROLE, NAME, ICON, CELLS, spec=name)


#: Home as a spec: dot-named (hidden from ``+``), installed at every space's init.
PLANE = PlaneSpec(
    ".home",
    NAME,
    icon=ICON,
    description="A live pulse of the space, where / lands.",
    autoseed=True,
    install=install,
    prog=INPROC_ASYNC,
)
