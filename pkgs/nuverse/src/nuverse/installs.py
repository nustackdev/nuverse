"""Install builders for spec authors: what a PlaneSpec's or a CellSpec's ``install`` usually is.

A spec only names its install (:mod:`nuspace.specs`); these build the
common ones, so a spec stays a few lines:

- :func:`cell`: one cell from a source, for a CellSpec.
- :func:`plane`: a plane on a prog with its cells in order, its web view
  and its child planes, for a PlaneSpec.

A plane's cells are plain data (:class:`Cell`), never CellSpecs. Its child
planes are PlaneSpecs, each installed under it, named as its own install
names it. Drawing cells keep the ``web`` class
(:data:`WEB`, the default): the web device's selector wraps them on a tab.

Example::

    PLANE = PlaneSpec(
        "counter",
        "Counter",
        icon="hash",
        install=plane(parallel.serve.async_.SOURCE, cells=(("count", COUNT), ("about", ABOUT))),
    )
    CELL = CellSpec("slider", "Slider", group="Inputs", install=cell(source(__name__)))
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal, NamedTuple

import nu
import nu.meta
import nuspace
import nustd.kv
from nu.lang import UNSET, Unset
from nuspace.ops import node
from nuspace.ops.brackets import atomic
from nuspace.shapes import ROOT, Space
from nuspace.shapes.node import PLANE
from nuspace.specs import registered_name, short_name
from nuspace.utils.fabrics import GetFabricsList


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
    """What a plane install works out before its commit (each prog's fabrics) and its add hands back (the id, the name)."""

    id = nu.ObjectRef.slot()
    name = nu.ObjectRef.slot()
    fabrics = nu.DictRef.slot(list)


def _named(parent: nu.StrArg, wanted: nu.StrArg | Unset, own: str | None) -> nu.StrArg:
    """``wanted`` unless unset or ``""``, else ``own`` when free in ``parent``, else ``""``: the add names it by its id. Read in the commit."""
    fallback: nu.StrArg = "" if own is None else node.free_name(parent, own)
    if wanted is UNSET:
        return fallback
    return nu.Str(nu.If(nu.Str(wanted) == "", fallback, wanted))


def _handed(
    id_into: nu.Ref | Unset, name_into: nu.Ref | Unset, id: nu.StrArg, name: nu.StrArg
) -> list[nu.Nu]:
    """The caller's refs set to what was made, each in its own commit (a store ref) or as is (a ref in memory)."""
    pairs = ((id_into, id), (name_into, name))
    return [nustd.kv.atomic(ref.set(value)) for ref, value in pairs if ref is not UNSET]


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
        parent: nu.StrArg | Unset = UNSET,
        name: nu.StrArg | Unset = UNSET,
        id_into: nu.Ref | Unset = UNSET,
        name_into: nu.Ref | Unset = UNSET,
    ) -> nu.Nu:
        """The cell, its fabrics worked out first, outside its one commit."""
        if parent is UNSET:
            msg = f"cell install {spec.name!r} takes a plane: parent="
            raise TypeError(msg)

        def add(under: nu.ObjectRef, fabrics: nu.ObjectRef) -> nu.Nu:
            plane_id = nu.Str(under)
            made = atomic(
                nuspace.cell.add(
                    plane_id,
                    self.source,
                    name=_named(plane_id, name, short_name(spec.name)),
                    classes=list(self.classes),
                    spec=registered_name(spec),
                    fabrics=nu.Object(fabrics),
                    id_into=_Made.id,
                    name_into=_Made.name,
                )
            )
            handed = _handed(id_into, name_into, nu.Str(_Made.id), nu.Str(_Made.name))
            return nu.let(_Made, nu.Sequential(made, *handed), id="", name="", fabrics=nu.Dict.of())

        # The cell has no id before its add: the build is offered none.
        return nu.let(
            add,
            under=parent,
            fabrics=nu.TryCatch(
                GetFabricsList(
                    nu.MSource(self.source).construct(scope={"plane": parent, "cell": ""})
                ),
                errors=nu.meta.ConstructionError,
                catch=nu.Literal([]),
            ),
        )


def cell(source: str, *, classes: Iterable[str] = WEB) -> CellInstall:
    """A CellSpec's install: one cell running ``source``, with ``classes``.

    Called as ``spec.install(spec, parent=, name=, id_into=, name_into=)``.
    The fabrics are worked out first, outside the commit, then the cell is
    added in one commit, named ``name`` when one is wanted, else the spec's
    short name when free in the plane, else its id. ``id_into`` and
    ``name_into`` are set to what it made.

    Args:
        source: The cell's prog.
        classes: Its classes. ``web`` (the default) for one that draws.
    """
    return CellInstall(source, tuple(classes))


def _tree(
    spec: PlaneSpec,
    made: PlaneInstall,
    parent: nu.Str,
    name: nu.StrArg | Unset,
    origin: Literal["", "system"],
    id_into: nu.Ref | Unset,
    name_into: nu.Ref | Unset,
) -> nu.Nu:
    """The plane in ``parent`` with its cells (one Space commit), its view (one Web commit), then its child planes.

    Named ``name`` when one is wanted, else the install's own name when
    free, else its id, read in the commit. The caller's refs are set last.
    """
    cells = made.cells
    pid = nu.Str(_Made.id)
    # No ids before the adds: each build is offered none.
    fabrics = [
        _Made.fabrics["p"].set(
            nu.TryCatch(
                GetFabricsList(
                    nu.MSource(made.prog).construct(scope={"plane": parent, "cell": ""})
                ),
                errors=nu.meta.ConstructionError,
                catch=nu.Literal([]),
            )
        )
    ]
    fabrics += [
        _Made.fabrics[f"c{i}"].set(
            nu.TryCatch(
                GetFabricsList(nu.MSource(c.source).construct(scope={"plane": "", "cell": ""})),
                errors=nu.meta.ConstructionError,
                catch=nu.Literal([]),
            )
        )
        for i, c in enumerate(cells)
    ]
    adds = [
        node.add(
            PLANE,
            parent,
            made.prog,
            name=_named(parent, name, made.name),
            icon=_icon(spec.icon),
            classes=made.classes,
            spec=registered_name(spec),
            meta=dict(made.meta),
            fabrics=_Made.fabrics["p"],
            id_into=_Made.id,
            name_into=_Made.name,
            origin=origin,
        )
    ]
    adds += [
        nuspace.cell.add(
            pid,
            c.source,
            name=c.name,
            classes=list(c.classes),
            fabrics=_Made.fabrics[f"c{i}"],
            origin="spec",
        )
        for i, c in enumerate(cells)
    ]
    steps = [*fabrics, nustd.kv.atomic(nu.Sequential(*adds))]
    if made.web:
        from nuspace.web import ops as web  # core loads without the web device

        steps.append(atomic(web.set_view(pid, editable=made.editable, width=made.width)))
    steps += [
        child.install(child, parent=pid, name=UNSET, id_into=UNSET, name_into=UNSET)
        for child in made.planes
    ]
    steps += _handed(id_into, name_into, pid, nu.Str(_Made.name))
    return nu.let(_Made, nu.Sequential(*steps), id="", name="", fabrics=nu.Dict.of())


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
        parent: nu.StrArg | Unset = UNSET,
        name: nu.StrArg | Unset = UNSET,
        id_into: nu.Ref | Unset = UNSET,
        name_into: nu.Ref | Unset = UNSET,
    ) -> nu.Nu:
        """The plane, placed as asked, or seeded under root when no parent is given."""
        if parent is UNSET:
            made = _tree(spec, self, nu.Str(ROOT), UNSET, "system", id_into, name_into)
            if self.name is None:
                return made
            free = Space.indexes.by_name[ROOT].ids.get_item(self.name, "") == ""
            return nu.IfDo(atomic(free), made)

        # The parent rides the frame: a child's install reads its own, not this
        # one's. The name stays a term, read in the commit.
        def placed(up: nu.ObjectRef) -> nu.Nu:
            return _tree(spec, self, nu.Str(up), name, "", id_into, name_into)

        return nu.let(placed, up=parent)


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

    Called as ``spec.install(spec, parent=, name=, id_into=, name_into=)``.
    With a ``parent`` (``+``, ``--with``, code) the plane lands there,
    named the placement's ``name`` when one is wanted (set, not
    ``""``), else its own ``name`` when free there, else its id. With none
    (seeding) it lands under root, told to telemetry as made by the system:
    with its own ``name``, only while root holds no such name (safe to run
    again); without, a new one every time. The plane carries the spec's
    icon and records the spec. ``id_into`` and ``name_into`` are set to
    what it made, last.

    Steps: every prog's fabrics worked out, outside any commit; the plane
    (its id minted by the add) and its cells in one Space commit; its view
    in one Web commit; then each child plane's own install, in order.

    Args:
        prog: The plane's program over its children (eg ``parallel.serve.async_.SOURCE``).
        cells: Its cells, in order: :class:`Cell` or ``(name, source)``.
        planes: Child planes, each installed under it, named by its own install.
        classes: The plane's classes.
        meta: What its meta starts as.
        web: It shows on the web (a view). False: headless.
        editable: Its cells can be edited in the browser.
        width: How wide its content runs in a pane: ``doc``, ``board`` or ``full``.
        name: Its own name, for a plane held once in a place (eg
            ``"Research"``). None: a repeatable plane, named by its id.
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
