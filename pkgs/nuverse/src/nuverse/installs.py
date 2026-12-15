"""Install builders for spec authors: what a PlaneSpec's or a CellSpec's ``install`` usually is.

A spec only names its install (:mod:`nuspace.specs`); these build the
common ones, so a spec stays a few lines:

- :func:`cell`: one cell from a source, for a CellSpec.
- :func:`plane`: a plane on a prog (a :mod:`nuverse.plane` preset or a
  source) with its cells in order and its child planes, for a PlaneSpec.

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
from nuverse.plane.arrangement import LayoutNamed, LayoutState


if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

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
        before: nu.StrArg | Unset = UNSET,
        after: nu.StrArg | Unset = UNSET,
    ) -> nu.Nu:
        """The cell, in one commit, at the end or ``before``/``after`` a sibling."""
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
                    before=before,
                    after=after,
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


def _runs(cells: Iterable[Cell]) -> list[list[Cell]]:
    """``cells`` cut into runs in order, each run one source and one set of classes."""
    runs: list[list[Cell]] = []
    for c in cells:
        if runs and (runs[-1][0].source, runs[-1][0].classes) == (c.source, c.classes):
            runs[-1].append(c)
        else:
            runs.append([c])
    return runs


def _cells(pid: nu.Str, run: list[Cell]) -> nu.Nu:
    """One run's cells, added in order: a loop over the names, so the term stays one add however long the run."""
    first = run[0]

    def one(name: nu.StrArg) -> nu.Nu:
        return nuspace.cell.add(
            pid,
            first.source,
            name=name,
            classes=list(first.classes),
            fabrics=_fabrics(first.classes),
            skip_validation=True,
            origin="spec",
        )

    if len(run) == 1:
        return one(first.name)
    return nu.ForEachDo(nu.List([c.name for c in run]), lambda name: one(nu.Str(name)))


def _tree(
    spec: PlaneSpec,
    made: PlaneInstall,
    parent: nu.Str,
    name: nu.StrArg | Unset,
    origin: Literal["", "system"],
    id_into: nu.Ref | Unset,
    name_into: nu.Ref | Unset,
    before: nu.StrArg | Unset = UNSET,
    after: nu.StrArg | Unset = UNSET,
) -> nu.Nu:
    """The plane in ``parent`` with its cells (one Space commit), its first rows, then its child planes.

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
            before=before,
            after=after,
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
    adds += [_cells(pid, run) for run in _runs(cells)]
    steps = [nustd.kv.atomic(nu.Sequential(*adds))]
    if made.rows:
        steps.append(_rows(pid, made.rows))
    steps += [
        child.install(child, parent=pid, name=UNSET, id_into=UNSET, name_into=UNSET)
        for child in made.planes
    ]
    steps += _handed(id_into, name_into, pid, nu.Str(_Made.name))
    return nu.let(_Made, nu.Sequential(*steps), id="", name="")


def _rows(pid: nu.Str, rows: tuple[Mapping[str, Any], ...]) -> nu.Nu:
    """A Layout plane's first rows, spelled with its cells' names, written with their ids: State's own commit after the Space one."""
    slot = nuspace.Cell.from_id(pid).state(LayoutState).layout

    def write(ids: nu.ObjectRef) -> nu.Nu:
        return atomic(slot.set(nu.List(LayoutNamed([dict(r) for r in rows], ids))))

    return nu.let(write, ids=atomic(Space.indexes.by_name[pid].ids.extract()))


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
    rows: tuple[Mapping[str, Any], ...] = field(default=(), compare=False)
    web: bool = True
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
        before: nu.StrArg | Unset = UNSET,
        after: nu.StrArg | Unset = UNSET,
    ) -> nu.Nu:
        """The plane, placed as asked (``before``/``after`` a sibling, else last), or seeded under root."""
        if parent is UNSET:
            made = _tree(spec, self, nu.Str(ROOT), UNSET, "system", id_into, name_into)
            if self.name is None:
                return made
            free = Space.indexes.by_name[ROOT].ids.get_item(self.name, "") == ""
            return nu.IfDo(atomic(free), made)

        # The parent rides the frame: a child's install reads its own, not this
        # one's. The name stays a term, read in the commit.
        def placed(up: nu.ObjectRef) -> nu.Nu:
            return _tree(spec, self, nu.Str(up), name, "", id_into, name_into, before, after)

        return nu.let(placed, up=parent)


def plane(
    prog: str | type[Plane],
    *,
    cells: Iterable[Cell | tuple[str, str] | tuple[str, str, tuple[str, ...]]] = (),
    planes: Iterable[PlaneSpec] = (),
    classes: Iterable[str] = (),
    meta: dict[str, Any] | None = None,
    rows: Iterable[Mapping[str, Any]] = (),
    web: bool = True,
    width: Literal["doc", "board", "full"] | Unset = UNSET,
    name: str | None = None,
    icon: str | None = None,
) -> PlaneInstall:
    """A PlaneSpec's install: a plane on ``prog`` with ``cells`` and ``planes`` under it.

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
    its ``rows`` in State's; then each child plane's own install, in order.

    Args:
        prog: The plane's program over its children: a :mod:`nuverse.plane`
            preset (eg :class:`~nuverse.plane.DocPlane`, stored as its
            ``SOURCE``) or a source (eg ``parallel.once.async_.SOURCE``
            for a headless plane).
        cells: Its cells, in order: :class:`Cell` or ``(name, source)``.
        planes: Child planes, each installed under it, named by its own install.
        classes: The plane's classes. ``web`` is added when ``web`` is True.
        meta: What its meta starts as.
        rows: A Layout plane's first rows (:mod:`nuspace.web.refs.plane.rows`),
            each cell spelled by the name it has in ``cells``, eg a strip of
            a chart beside a table. Unset: Layout lays every cell on its own
            row, in order.
        web: It shows on the web: the ``web`` class. False: headless.
        width: How wide its content runs in a slot, ``doc``, ``board`` or
            ``full``: baked into the shim the plane stores, never State. Not
            given: the preset's (eg :class:`~nuverse.plane.BoardPlane`'s
            ``board``).
        name: Its own name, for a plane held once in a place (eg
            ``"Research"``). None: a repeatable plane, named by its id.
        icon: The plane's own icon, spelled as the spec's. None: the spec's.
            ``""``: none, so it draws the gricon of its id, for a spec whose
            icon is for the picker only (eg the empty plane).
    """
    if isinstance(prog, str) and width is not UNSET:
        msg = "plane install: width= takes a plane class, a source says its own"
        raise TypeError(msg)
    if isinstance(prog, str):
        source = prog
    else:
        source = prog.SOURCE if width is UNSET else prog.source(width=width)
    return PlaneInstall(
        source,
        cells=tuple(Cell(*c) for c in cells),
        planes=tuple(planes),
        classes=tuple(classes),
        meta=dict(meta or {}),
        rows=tuple(rows),
        web=web,
        name=name,
        icon=icon,
    )
