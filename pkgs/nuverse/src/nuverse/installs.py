"""Install builders for spec authors: what a PlaneSpec's or a CellSpec's ``install`` usually is.

A spec only names its install (:mod:`nuspace.specs`); these build the
common ones, so a spec stays a few lines:

- :func:`cell`: one cell from a source, for a CellSpec.
- :func:`plane`: a plane on a prog with its cells in order, its web view
  and its child planes, for a PlaneSpec.

A plane's cells are plain data (:class:`Cell`), never CellSpecs. Its child
planes are PlaneSpecs, each made through :func:`nuspace.specs.install`
under it, named by its label. Drawing cells keep the ``web`` class
(:data:`WEB`, the default): the web device's rule wraps them on a tab.

Example::

    PLANE = PlaneSpec(
        "counter",
        "Counter",
        icon="hash",
        install=plane(async_.SOURCE, cells=(("count", COUNT), ("about", ABOUT))),
    )
    CELL = CellSpec("slider", "Slider", group="Inputs", install=cell(source(__name__)))
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal, NamedTuple

import nu
import nuspace
import nustd.kv
from nuspace.ops import node
from nuspace.ops.brackets import atomic
from nuspace.ops.interactions import Fabrics
from nuspace.shapes import ROOT, Space
from nuspace.shapes.node import PLANE
from nuspace.specs import registered_name, short_name
from nuspace.utils import MintId


if TYPE_CHECKING:
    from collections.abc import Iterable

    from nuspace.specs import CellSpec, PlaneSpec


__all__ = ["WEB", "Cell", "CellInstall", "PlaneInstall", "cell", "plane"]


#: The classes of a cell that draws on a tab.
WEB: tuple[str, ...] = ("web",)


class Cell(NamedTuple):
    """One cell a :func:`plane` install makes: its name, its source, its classes. Plain data.

    A bare ``(name, source)`` tuple reads as one that draws (``web``); a
    headless cell gives ``classes=()``.
    """

    name: str
    source: str
    classes: tuple[str, ...] = WEB


class _Made(nu.Shape):
    """What a plane install works out before its commit: each cell's minted id, each prog's fabrics."""

    ids = nu.DictRef.slot(str)
    fabrics = nu.DictRef.slot(list)


def _named(parent: nu.StrArg, wanted: nu.StrArg | None, own: str | None) -> nu.Str:
    """``wanted`` unless None or ``""``, else ``own`` when free in ``parent``, else a generated name. Read in the commit."""
    fallback = node.free_name(parent) if own is None else node.free_name(parent, own)
    if wanted is None:
        return fallback
    return nu.Str(nu.If(nu.Str(wanted) == "", fallback, wanted))


def _icon(icon: str) -> str:
    """A spec's icon as a node stores it: a bare name is a lucide one."""
    if not icon or ":" in icon:
        return icon
    return f"lucide:{icon}"


@dataclass(frozen=True)
class CellInstall:
    """A CellSpec's install, from :func:`cell`: one cell running ``source``, with ``classes``. Plain data, called as an install."""

    source: str
    classes: tuple[str, ...] = WEB

    def __call__(
        self,
        spec: CellSpec,
        *,
        id: nu.StrArg | None = None,
        parent: nu.StrArg | None = None,
        name: nu.StrArg | None = None,
    ) -> nu.Nu:
        """The cell, its fabrics worked out first, outside its one commit."""
        if id is None or parent is None:
            msg = f"cell install {spec.name!r} takes an id and a plane: run it through nuspace.specs.install"
            raise TypeError(msg)

        def add(nid: nu.ObjectRef, under: nu.ObjectRef, fabrics: nu.ObjectRef) -> nu.Nu:
            plane_id = nu.Str(under)
            called = _named(plane_id, name, short_name(spec.name))
            return atomic(
                nuspace.cell.add(
                    plane_id,
                    self.source,
                    id=nu.Str(nid),
                    name=called,
                    classes=list(self.classes),
                    spec=registered_name(spec),
                    fabrics=nu.Object(fabrics),
                )
            )

        return nu.let(add, nid=id, under=parent, fabrics=Fabrics(self.source, parent, id))


def cell(source: str, *, classes: Iterable[str] = WEB) -> CellInstall:
    """A CellSpec's install: one cell running ``source``, with ``classes``.

    Called through :func:`nuspace.specs.install` with the cell's id and its
    plane. The fabrics are worked out first, outside the commit, then the
    cell is added in one commit, named ``name`` when one is wanted, else the
    spec's short name when free in the plane, else a generated one.

    Args:
        source: The cell's prog.
        classes: Its classes. ``web`` (the default) for one that draws.
    """
    return CellInstall(source, tuple(classes))


def _tree(
    spec: PlaneSpec,
    made: PlaneInstall,
    pid: nu.Str,
    parent: nu.Str,
    name: nu.StrArg | None,
    origin: Literal["", "system"],
) -> nu.Nu:
    """The plane at ``pid`` with its cells (one Space commit), its view (one Web commit), then its child planes.

    Named ``name`` when one is wanted, else the install's own name when
    free, else a generated one, read in the commit.
    """
    cells = made.cells
    ids = [nu.Str(_Made.ids[f"c{i}"]) for i in range(len(cells))]
    mints = [_Made.ids[f"c{i}"].set(MintId("c")) for i in range(len(cells))]
    fabrics = [_Made.fabrics["p"].set(Fabrics(made.prog, parent, pid))]
    fabrics += [
        _Made.fabrics[f"c{i}"].set(Fabrics(c.source, pid, ids[i])) for i, c in enumerate(cells)
    ]
    adds = [
        node.add(
            PLANE,
            parent,
            made.prog,
            id=pid,
            name=_named(parent, name, made.name),
            icon=_icon(spec.icon),
            classes=made.classes,
            spec=registered_name(spec),
            meta=dict(made.meta),
            fabrics=_Made.fabrics["p"],
            origin=origin,
        )
    ]
    adds += [
        nuspace.cell.add(
            pid,
            c.source,
            id=ids[i],
            name=c.name,
            classes=list(c.classes),
            fabrics=_Made.fabrics[f"c{i}"],
            origin="spec",
        )
        for i, c in enumerate(cells)
    ]
    steps = [*mints, *fabrics, nustd.kv.atomic(nu.Sequential(*adds))]
    if made.web:
        from nuspace.web import ops as web  # core loads without the web device

        steps.append(atomic(web.set_view(pid, editable=made.editable, width=made.width)))
    steps += [nuspace.specs.install(child, parent=pid, name=child.label) for child in made.planes]
    return nu.let(_Made, nu.Sequential(*steps), ids=nu.Dict.of(), fabrics=nu.Dict.of())


@dataclass(frozen=True)
class PlaneInstall:
    """A PlaneSpec's install, from :func:`plane`. Plain data, called as an install.

    Its fields are :func:`plane`'s args, ``cells`` as :class:`Cell`.
    """

    prog: str
    cells: tuple[Cell, ...] = ()
    planes: tuple[PlaneSpec, ...] = ()
    classes: tuple[str, ...] = ()
    meta: dict[str, Any] = field(default_factory=dict, compare=False)
    web: bool = True
    editable: bool = True
    width: Literal["doc", "board", "full"] = "doc"
    name: str | None = None

    def __call__(
        self,
        spec: PlaneSpec,
        *,
        id: nu.StrArg | None = None,
        parent: nu.StrArg | None = None,
        name: nu.StrArg | None = None,
    ) -> nu.Nu:
        """The plane, placed as asked, or seeded under root when no placement is given."""
        if id is None and parent is None and name is None:

            def seeded(pid: nu.ObjectRef) -> nu.Nu:
                return _tree(spec, self, nu.Str(pid), nu.Str(ROOT), None, "system")

            made = nu.let(seeded, pid=MintId("p"))
            if self.name is None:
                return made
            free = Space.indexes.by_name[ROOT].ids.get_item(self.name, "") == ""
            return nu.IfDo(atomic(free), made)

        # The id and the parent ride the frame: a child's install reads its own,
        # not this one's. The name stays a term, read in the commit.
        def placed(pid: nu.ObjectRef, up: nu.ObjectRef) -> nu.Nu:
            return _tree(spec, self, nu.Str(pid), nu.Str(up), name, "")

        return nu.let(
            placed, pid=MintId("p") if id is None else id, up=ROOT if parent is None else parent
        )


def plane(
    prog: str,
    *,
    cells: Iterable[Cell | tuple[str, str] | tuple[str, str, tuple[str, ...]]] = (),
    planes: Iterable[PlaneSpec] = (),
    classes: Iterable[str] = (),
    meta: dict[str, Any] | None = None,
    web: bool = True,
    editable: bool = True,
    width: Literal["doc", "board", "full"] = "doc",
    name: str | None = None,
) -> PlaneInstall:
    """A PlaneSpec's install: a plane on ``prog`` with ``cells``, its web view and ``planes`` under it.

    With a placement (``+``, ``--with``, code through
    :func:`nuspace.specs.install`) the plane lands under ``id`` in
    ``parent``, named the placement's ``name`` when one is wanted (not None,
    not ``""``), else its own ``name`` when free there, else a generated
    one. With none (seeding) it lands under root, told to telemetry as made
    by the system: with its own ``name``, only while root holds no such
    name (safe to run again); without, a generated name every time. The
    plane carries the spec's icon and records the spec.

    Steps: every id minted and every prog's fabrics worked out, outside any
    commit; the plane and its cells in one Space commit; its view in one Web
    commit; then each child plane's own install, in order.

    Args:
        prog: The plane's program over its children (eg ``async_.SOURCE``).
        cells: Its cells, in order: :class:`Cell` or ``(name, source)``.
        planes: Child planes, each installed under it, named by its label.
        classes: The plane's classes.
        meta: What its meta starts as.
        web: It shows on the web (a view). False: headless.
        editable: Its cells can be edited in the browser.
        width: How wide its content runs in a pane: ``doc``, ``board`` or ``full``.
        name: Its own name, for a plane held once in a place (eg
            ``"Research"``). None: a repeatable plane, generated names.
    """
    return PlaneInstall(
        prog,
        cells=tuple(Cell(*c) for c in cells),
        planes=tuple(planes),
        classes=tuple(classes),
        meta=dict(meta or {}),
        web=web,
        editable=editable,
        width=width,
        name=name,
    )
