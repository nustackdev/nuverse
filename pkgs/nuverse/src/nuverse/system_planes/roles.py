"""The role planes' shared install tree: home, search and settings, each found through its role.

A role plane has a minted id, its name when free under root (else its
id: the role finds it, never the name), is system (remove refuses it),
runs :class:`~nuverse.plane.DocPlane`, editable, and is made with fixed
cells that draw. The sidebar draws it in its nav section, out of the
tree. The tree makes it where missing and leaves one that is there
exactly as it is: after the space's init its cells are the owner's to
edit. Missing is the role not set, or set to an id with no node; one that
is removed is left alone for now.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
import nuspace
from nuspace.ops import node
from nuspace.ops.brackets import atomic
from nuspace.shapes.node import ROOT
from nuspace.shapes.space import Space
from nuspace.web import ops as web
from nuspace.web.shapes import Web
from nuverse.plane import DocPlane, Kept, state_of


if TYPE_CHECKING:
    from collections.abc import Sequence


__all__ = ["install", "role_plane"]


class _Made(nu.Shape):
    """The id a role plane's add hands back, for its cells, its State and its role."""

    id = nu.ObjectRef.slot()


def role_plane(role: nu.StrArg) -> nu.Str:
    """The plane id a role resolves to, ``""`` when it is not set. A read of Web."""
    return nu.Str(Web.roles[role].fallback(""))


def _cells(plane: nu.StrArg, cells: Sequence[tuple[str, str]]) -> nu.Nu:
    """A new plane's cells, in order, no build. Each draws, so each is ``web`` with the ``ui`` fabric."""
    adds: nu.Nu = nu.Noop()
    for name, source in cells:
        adds = adds >> nuspace.cell.add(
            plane,
            source,
            name=name,
            classes=["web"],
            fabrics=["ui"],
            origin="system",
            skip_validation=True,
        )
    return adds


def install(
    role: str, name: str, icon: str, cells: tuple[tuple[str, str], ...], *, spec: str
) -> nu.Nu:
    """One role's install tree: its plane and cells where missing, then the role.

    The plane lands with its cells in one Space commit, its node recording
    ``spec``; its lock opens in one State commit (``editable``: a system
    plane's cells are still the owner's to edit); the role follows in one
    Web commit.

    Args:
        role: The role that finds it (``Web.roles``).
        name: Its name under root, when free.
        icon: Its icon.
        cells: ``(name, source)`` per cell, in order.
        spec: The registered name of the spec it is made from.
    """
    held = role_plane(role)
    there = (held != "").and_(Space.nodes.contains(held))

    plane = nu.Str(_Made.id)
    adds = nuspace.plane.add(
        ROOT,
        DocPlane.SOURCE,
        name=node.free_name(ROOT, name),
        icon=icon,
        system=True,
        spec=spec,
        classes=["web"],
        origin="system",
        skip_validation=True,
        id_into=_Made.id,
    )
    opened = state_of(Kept, plane).editable.set(True)
    made = (
        atomic(adds >> _cells(plane, cells)) >> atomic(opened) >> atomic(web.set_role(role, plane))
    )
    return nu.IfDo(nu.Bool(atomic(there)).not_(), nu.let(_Made, made, id=""))
