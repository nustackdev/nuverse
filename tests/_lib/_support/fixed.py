"""Nodes under fixed ids, for tests that name what they make: the kernel's private path.

Adds mint their ids; a test that wants to say ``"p"`` for the plane it
made takes this path, the one ``/.init`` takes. Same args as
``nuspace.plane.add`` and ``nuspace.cell.add``, plus ``id``.
:func:`spec_cell` is a CellSpec's install made under a fixed id.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from nuspace.cell import CellRef
from nuspace.ops import node
from nuspace.shapes.node import CELL, PLANE
from nuspace.specs import registered_name, short_name


if TYPE_CHECKING:
    import nu


def plane(parent: nu.StrArg | CellRef, prog: nu.StrArg, *, id: str, **kw: Any) -> nu.Nu:
    """A plane under ``id``, as ``nuspace.plane.add`` makes it."""
    container = parent.id if isinstance(parent, CellRef) else parent
    return node.add(PLANE, container, prog, _id=id, **kw)


def cell(plane: nu.StrArg | CellRef, prog: nu.StrArg, *, id: str, **kw: Any) -> nu.Nu:
    """A cell under ``id``, as ``nuspace.cell.add`` makes it."""
    container = plane.id if isinstance(plane, CellRef) else plane
    return node.add(CELL, container, prog, _id=id, **kw)


def spec_cell(plane: nu.StrArg | CellRef, spec: Any, *, id: str, **kw: Any) -> nu.Nu:
    """A cell under ``id`` as ``spec``'s install makes it: its source, its classes, its short name when free, the spec recorded."""
    made = spec.install
    container = plane.id if isinstance(plane, CellRef) else plane
    kw.setdefault("name", node.free_name(container, short_name(spec.name)))
    kw.setdefault("classes", list(made.classes))
    return cell(plane, made.source, id=id, spec=registered_name(spec), **kw)
