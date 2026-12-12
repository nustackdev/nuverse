"""Install builders for spec authors: what a PlaneSpec's or a CellSpec's ``install`` usually is.

A spec only names its install (:mod:`nuspace.specs`); these build the
common ones, so a spec stays a few lines:

- :func:`cell`: one cell from a source, for a CellSpec.
- :func:`plane`: a plane on a prog (a :mod:`nuverse.plane` preset or a
  source) with its cells in order, its kept props and its child planes,
  for a PlaneSpec.

A plane's cells are plain data (:class:`Cell`), never CellSpecs. Its child
planes are PlaneSpecs, each installed under it, named as its own install
names it. Drawing cells keep the ``web`` class
(:data:`WEB`, the default): the web device's selector wraps them on a tab.

Nothing here builds a prog. Spec code is trusted, so every add skips
validation, and fabrics follow the classes: a leaf cell with ``web`` gets
``["ui"]``, any other none; a plane never has one (its ``web`` class marks
it as one a slot shows).

Example::

    PLANE = PlaneSpec(
        "counter",
        "Counter",
        icon="hash",
        install=plane(DocPlane, cells=(("count", COUNT), ("about", ABOUT))),
    )
    CELL = CellSpec("slider", "Slider", group="Inputs", install=cell(source(__name__)))
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal, NamedTuple

import nu
import nuspace
import nustd.kv
from nu.lang import UNSET, Unset
from nuspace.ops import node
from nuspace.ops.brackets import atomic
from nuspace.shapes import ROOT, Space
from nuspace.shapes.node import PLANE
from nuspace.specs import registered_name, short_name
from nuverse.plane import Kept, state_of


if TYPE_CHECKING:
    from collections.abc import Iterable

    from nuspace.specs import CellSpec, PlaneSpec
    from nuverse.plane import Plane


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
    """What an add hands back: the id, the name."""

    id = nu.ObjectRef.slot()
    name = nu.ObjectRef.slot()


def _fabrics(classes: Iterable[str]) -> list[str]:
    """A leaf cell's fabrics from its classes: ``ui`` when it draws (``web``), else none."""
    return ["ui"] if "web" in classes else []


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
        """The cell, in one commit."""
        if parent is UNSET:
            msg = f"cell install {spec.name!r} takes a plane: parent="
            raise TypeError(msg)

        def add(under: nu.ObjectRef) -> nu.Nu:
            plane_id = nu.Str(under)
            made = atomic(
                nuspace.cell.add(
                    plane_id,
                    self.source,
                    name=_named(plane_id, name, short_name(spec.name)),
                    classes=list(self.classes),
                    spec=registered_name(spec),
                    fabrics=_fabrics(self.classes),
                    skip_validation=True,
                    id_into=_Made.id,
                    name_into=_Made.name,
                )
            )
            handed = _handed(id_into, name_into, nu.Str(_Made.id), nu.Str(_Made.name))
            return nu.let(_Made, nu.Sequential(made, *handed), id="", name="")

        return nu.let(add, under=parent)


def cell(source: str, *, classes: Iterable[str] = WEB) -> CellInstall:
    """A CellSpec's install: one cell running ``source``, with ``classes``.

    Called as ``spec.install(spec, parent=, name=, id_into=, name_into=)``.
    The cell is added in one commit with no build (``ui`` fabric when
    ``classes`` has ``web``, else none), named ``name`` when one is wanted, else the spec's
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
    """The plane in ``parent`` with its cells (one Space commit), the kept props it names (one State commit), then its child planes.

    Named ``name`` when one is wanted, else the install's own name when
    free, else its id, read in the commit. The caller's refs are set last.
    """
    cells = made.cells
    pid = nu.Str(_Made.id)
    adds = [
        node.add(
            PLANE,
            parent,
            made.prog,
            name=_named(parent, name, made.name),
            icon=_icon(spec.icon if made.icon is None else made.icon),
            classes=made.plane_classes,
            spec=registered_name(spec),
            meta=dict(made.meta),
            fabrics=[],
            skip_validation=True,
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
            fabrics=_fabrics(c.classes),
            skip_validation=True,
            origin="spec",
        )
        for c in cells
    ]
    steps = [nustd.kv.atomic(nu.Sequential(*adds))]
    kept = _kept(pid, made)
    if kept:
        steps.append(nustd.kv.atomic(nu.Sequential(*kept)))
    steps += [
        child.install(child, parent=pid, name=UNSET, id_into=UNSET, name_into=UNSET)
        for child in made.planes
    ]
    steps += _handed(id_into, name_into, pid, nu.Str(_Made.name))
    return nu.let(_Made, nu.Sequential(*steps), id="", name="")


def _kept(plane: nu.Str, made: PlaneInstall) -> list[nu.Nu]:
    """The kept props the install names, written to the plane's State. Unnamed ones stay unset: the preset's default."""
    if not made.web:
        return []
    state = state_of(Kept, plane)
    given = (("width", made.width), ("editable", made.editable))
    return [getattr(state, name).set(value) for name, value in given if value is not UNSET]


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
    editable: bool | Unset = UNSET
    width: Literal["doc", "board", "full"] | Unset = UNSET
    name: str | None = None
    icon: str | None = None

    @property
    def plane_classes(self) -> list[str]:
        """The plane's classes: ``classes``, plus ``web`` when it shows on the web."""
        extra = ["web"] if self.web and "web" not in self.classes else []
        return [*self.classes, *extra]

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
    prog: str | type[Plane],
    *,
    cells: Iterable[Cell | tuple[str, str] | tuple[str, str, tuple[str, ...]]] = (),
    planes: Iterable[PlaneSpec] = (),
    classes: Iterable[str] = (),
    meta: dict[str, Any] | None = None,
    web: bool = True,
    editable: bool | Unset = UNSET,
    width: Literal["doc", "board", "full"] | Unset = UNSET,
    name: str | None = None,
    icon: str | None = None,
) -> PlaneInstall:
    """A PlaneSpec's install: a plane on ``prog`` with ``cells``, its kept props and ``planes`` under it.

    Called as ``spec.install(spec, parent=, name=, id_into=, name_into=)``.
    With a ``parent`` (``+``, ``--with``, code) the plane lands there,
    named the placement's ``name`` when one is wanted (set, not
    ``""``), else its own ``name`` when free there, else its id. With none
    (seeding) it lands under root, told to telemetry as made by the system:
    with its own ``name``, only while root holds no such name (safe to run
    again); without, a new one every time. The plane carries the spec's
    icon, unless ``icon`` says otherwise, and records the spec. ``id_into`` and ``name_into`` are set to
    what it made, last.

    Steps: the plane (its id minted by the add, no fabrics) and its cells
    (``ui`` fabric when ``web`` is in a cell's classes) in one Space commit;
    the kept props it names (the base's :class:`~nuverse.plane.Kept`),
    when any, in one State commit; then each child plane's own install, in
    order.

    Args:
        prog: The plane's program over its children: a :mod:`nuverse.plane`
            preset (eg :class:`~nuverse.plane.DocPlane`, stored as its
            ``SOURCE``) or a source (eg ``parallel.once.async_.SOURCE``
            for a headless plane).
        cells: Its cells, in order: :class:`Cell` or ``(name, source)``.
        planes: Child planes, each installed under it, named by its own install.
        classes: The plane's classes. ``web`` is added when ``web`` is True.
        meta: What its meta starts as.
        web: It shows on the web: the ``web`` class and its kept props. False: headless.
        editable: The lock written to State: false turns editing off. Not
            given: unset, the preset's default.
        width: How wide its content runs in a slot, written to State:
            ``doc``, ``board`` or ``full``. Not given: unset, the preset's default
            (eg :class:`~nuverse.plane.BoardPlane`'s ``board``).
        name: Its own name, for a plane held once in a place (eg
            ``"Research"``). None: a repeatable plane, named by its id.
        icon: The plane's own icon, spelled as the spec's. None: the spec's.
            ``""``: none, so it draws the gricon of its id, for a spec whose
            icon is for the picker only (eg the empty plane).
    """
    return PlaneInstall(
        prog if isinstance(prog, str) else prog.SOURCE,
        cells=tuple(Cell(*c) for c in cells),
        planes=tuple(planes),
        classes=tuple(classes),
        meta=dict(meta or {}),
        web=web,
        editable=editable,
        width=width,
        name=name,
        icon=icon,
    )
