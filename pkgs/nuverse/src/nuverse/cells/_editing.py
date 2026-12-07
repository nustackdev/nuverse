"""What the input, text and media Cells share: where their value is, their name as their label.

An editor (a text input, a number input, a media cell, ...) edits its own
cell by default. Its Config's Item section can point it at another cell by
path (``../notes``, ``/team/notes``, ``@id/notes``; relative paths from this
cell, blank for this cell). The path is resolved when it is set, and the id
it found is kept beside it in the cell's own state (:class:`Target`), so the
editor follows that cell through renames and moves. A path that finds no
cell says so on the editor's entry until it is set again, and so does a
cell pointed at while it is removed, until it is restored. Two editors
pointed at one cell edit its value together, and a program can point one by
writing its target (``nuspace.Cell.from_id(c).state(Target).target.set(...)``).

What an editor edits is the cell's raw State: an input and the prose editor
keep their value in a Shape of their own (:class:`Text`, :class:`Number`,
:class:`Flag`, :class:`Date`) under the cell (:func:`state`), so two editors
of one Shape pointed at one cell share it. Each Shape names its slot apart,
since State is flat: a cell's Shapes share one namespace.

Every editor draws on one surface, :class:`Editor`: its control in a Field
labelled with the cell's name, and Config behind a gear at the label's end
(:data:`CONFIG`), floating, so it takes no room until asked for. An editor
names only its control's kind and its own settings; :func:`editor` runs the
rest.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, TypeVar

import nu
import nuspace
import nuspace.entity
import nustd.datetime.kv
import nustd.kv
import nustd.ui
from nu.lang import UNSET, Unset
from nuspace.errors import Exists, Missing, Refused
from nuspace.kernel.here import here_container, here_id


if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from nu.domains.shape import Slot


__all__ = [
    "BOUNDS",
    "CONFIG",
    "ENTRY",
    "GEAR",
    "ITEM",
    "NAME",
    "PATH",
    "ROW",
    "ROWS",
    "SETTINGS",
    "TARGET",
    "Date",
    "Editing",
    "Editor",
    "Flag",
    "Number",
    "Target",
    "Text",
    "bounded",
    "editing",
    "editor",
    "kept",
    "named",
    "point",
    "pointing",
    "setting",
    "state",
]


S = TypeVar("S", bound=nu.Shape)
E = TypeVar("E", bound=nuspace.Entity)


#: The key a single file cell keeps its file under, in its collection.
ITEM = "value"

#: The gear a cell's Config opens from: an icon button, the panel floating under it.
GEAR = nustd.ui.PopoverRef.slot(icon="settings-2", tooltip="Config", title="Config", width=300)


class Text(nu.Shape):
    """A text an editor keeps: what text input, select and prose cells edit.

    Searchable: kept in the space's text index as the editor writes it.
    """

    text = nuspace.IndexedStrRef.slot()


class Number(nu.Shape):
    """A number an editor keeps: what number input and slider cells edit."""

    number = nustd.kv.FloatRef.slot()


class Flag(nu.Shape):
    """An on or off an editor keeps: what switch and checkbox cells edit."""

    flag = nustd.kv.BoolRef.slot()


class Date(nu.Shape):
    """A day an editor keeps, stored ISO ``YYYY-MM-DD``: what a date picker edits."""

    date = nustd.datetime.kv.DateRef.slot()


def state(shape: type[S]) -> Callable[[nu.Str], S]:
    """What an editor of ``shape`` edits at a node: the node's own State, typed as ``shape``."""
    return lambda node: nuspace.Cell.from_id(node).state(shape)


def kept(kind: type[E]) -> Callable[[nu.Str], E]:
    """What a single item editor of Entity ``kind`` edits at a node: its item under :data:`ITEM`."""
    return lambda node: nuspace.entity.collection(kind, node)[ITEM]


class Target(nu.Shape):
    """Where the cell's value is, plain data: ``path`` as it was set, ``node`` the id it found then.

    ``node`` blank with ``path`` blank is this cell; with a path, the path
    found no cell. Kept in the cell's own state (:data:`TARGET`).
    """

    target = nustd.kv.PrimitiveDictRef.slot()


#: The running cell's :class:`Target`.
TARGET = nuspace.Cell.from_entry(nuspace.Here.cell).state(Target).target


#: One row of a Config panel: its label in a left column, the control beside it.
ROW = {"inline": True, "label_width": 64}

#: The space between a Config panel's rows.
ROWS = 2


class Item(nustd.ui.Column):
    """An editor's Item section: its heading, then the cell it edits, by path."""

    heading = nustd.ui.TextRef.slot(size="sm", weight="medium")
    path = nustd.ui.FieldRef.slot(label="Cell", **ROW)


class Config(nustd.ui.Column):
    """An editor's Config: its own settings, then the Item section, set apart by space, no rule."""

    settings = nustd.ui.ColumnRef.slot(gap=ROWS)
    item = Item.slot(gap=3)


class Editor(nustd.ui.Column):
    """Every single item editor's surface: the control in a Field labelled with the cell's name, Config behind its gear.

    An editor names its control's kind at the use site,
    ``ENTRY.control.to(nustd.ui.SliderRef.slot())``, and adds its
    own settings under :data:`SETTINGS` by name, after the cell's name.
    """

    entry = nustd.ui.FieldRef.slot()


class Editing(nu.Shape):
    """An editor cell's root: the :class:`Editor`, its parts spaced apart."""

    editor = Editor.slot(gap=3)


#: The Field an editor's control sits in: its label is the cell's name, its error why nothing is edited.
ENTRY = Editing.editor.entry

#: An editor's Config, the gear at the end of its Field's label row, the panel floating under it.
CONFIG = ENTRY.actions.to(GEAR)["config"].to(Config.slot(gap=4))

#: An editor's own settings, a row each, by name: use :func:`setting`.
SETTINGS = CONFIG.settings

#: The path of the cell the editor edits, blank for this cell: the Item section's input.
PATH = CONFIG.item.path.control.to(nustd.ui.InputRef.slot(placeholder="This cell", size="sm"))


def setting(name: str, label: str, control: Slot) -> nustd.ui.Ref:
    """An editor's own setting ``name``: a Config row labelled ``label``, ``control`` in it."""
    return SETTINGS[name].to(nustd.ui.FieldRef.slot(label=label, **ROW)).control.to(control)


#: The cell's name, the first of an editor's settings.
NAME = setting("name", "Name", nustd.ui.InputRef.slot(size="sm"))


def _given(held: nu.Nu, name: str) -> nu.Str:
    """One part of a target, ``""`` when missing."""
    return nu.Str(nu.str(nu.Dict(held).get_item(name, "")))


def point(path: nu.StrArg) -> nu.Nu:
    """The running cell pointed at the cell ``path`` finds from it: the path and the id it finds kept.

    Resolved once, here: the id is what the editor follows from then on. A
    blank path is this cell; a path that finds no cell (or one spelled
    wrong) keeps no id, and the editor says so until it is pointed again.
    Bare: reads Space, writes State, so bracket it (``nuspace.atomic``).
    """

    def keep(asked: nu.Nu) -> nu.Nu:
        p = nu.Str(asked)
        # Strict resolving raises on a path that finds nothing, or one spelled wrong.
        found = nu.Str((nuspace.Cell.from_entry(nuspace.Here.cell) / p).id)
        node = nu.TryCatch(found, errors=(Missing, ValueError), catch=lambda _: nu.Literal(""))
        return TARGET.set(nu.Dict.of(path=p, node=nu.If(p == "", "", node)))

    return nu.let(keep, asked=nu.Str(path).fallback("").strip())


def editing(
    at: Callable[[nu.Str], Any],
    body: Callable[[Any], nu.Nu],
    *,
    missing: Callable[[nu.Str], nu.Nu] | None = None,
) -> nu.Nu:
    """``body(at(node))`` over the cell the editor points at, started again when it points elsewhere.

    Runs for as long as the cell does. Bare: inside :func:`editor`, or a
    cell's ``nuspace.bracketed``. ``missing(why)`` runs instead while the
    cell's path found no cell (:func:`point`), or while the cell it points
    at is removed: every removal or restore in the space checks it again.

    Args:
        at: The node's id to what is edited there, eg :func:`state` of a Shape.
        body: What to do with it.
        missing: What to do while the path finds no cell, or the cell is
            removed, given why. Nothing when left out.
    """
    held = nuspace.atomic(TARGET.fallback({}))

    def edit(target: nu.Nu) -> nu.Nu:
        path, node = _given(target, "path"), _given(target, "node")
        # A program points by id alone: the id says where.
        said = nu.Str(nu.If(path == "", nu.Str("@") + node, path))
        gone = nu.Noop() if missing is None else missing(nu.Str("No cell at ") + said)
        own = nu.let(lambda n: body(at(nu.Str(n))), n=nu.If(node == "", here_id(), node))
        # Another cell pointed at: missing while it is removed, its own again once restored.
        live = nuspace.atomic(nuspace.cell.exists(nuspace.Cell.from_id(node)))
        there = nu.ReactLatest(
            nuspace.atomic(nuspace.Space.removed.on_change()),
            nu.IfDo(live, own, gone),
            initial=True,
        )
        return nu.IfDo(node == "", nu.IfDo(path != "", gone, own), there)

    return nu.ReactLatest(TARGET.on_change(), nu.let(edit, target=held), initial=True)


def pointing() -> tuple[nu.Nu, list[nu.Nu]]:
    """The Item section: the path the cell is pointed by in :data:`PATH`, pointed again from there.

    Returns:
        What draws it, and the reactions keeping it live.
    """
    show = PATH.set(_given(TARGET.fallback({}), "path"))
    return show, [
        nu.ReactEvery(PATH.on_change(), nuspace.atomic(point(nu.Str(PATH)))),
        nu.ReactEvery(TARGET.on_change(), show),
    ]


def named() -> tuple[nu.Nu, list[nu.Nu]]:
    """The cell's name as the :data:`ENTRY` label and in the :data:`NAME` setting, renamed from there.

    The name is the one in the plane the cell runs in. A name another cell
    of the plane holds, or one spelled wrong, is not taken: the setting
    shows the cell's name again.

    Returns:
        What draws it, and the reactions keeping it live.
    """
    called = nuspace.Space.entries[here_container()].children[here_id()].name
    show = ENTRY.set_label(called.fallback("")) >> NAME.set(called.fallback(""))
    rename = nuspace.atomic(
        nuspace.cell.rename(nuspace.Cell.from_entry(nuspace.Here.cell), nu.Str(NAME))
    )
    renamed = nu.TryCatch(rename, errors=(Exists, Refused), catch=lambda _: show)
    return show, [
        nu.ReactEvery(NAME.on_change(), renamed),
        nu.ReactEvery(called.on_change(), show),
    ]


def editor(
    at: Callable[[nu.Str], Any],
    body: Callable[[Any], nu.Nu],
    *,
    first: nu.Nu | Unset = UNSET,
    also: Sequence[nu.Nu] = (),
) -> nu.Nu:
    """A whole single item editor on :class:`Editor`: ``body`` over what it edits, its name and Config, for as long as the cell runs.

    Args:
        at: The node's id to what is edited there, eg :func:`state` of a Shape.
        body: What is edited drawn and edited, both ways, on the editor's
            control. Started again whenever the cell is pointed elsewhere.
        first: Drawn right after the cell's name, eg a seed of the cell's
            settings: what it writes under :data:`SETTINGS` draws after the name.
        also: More reactions, eg the editor's own settings kept live.
    """
    show_name, renames = named()
    show_path, points = pointing()
    # The heading draws first in its section, before the path.
    heading = CONFIG.item.heading.set("Item")
    head = nu.Sequential(show_name, *([] if first is UNSET else [first]), heading, show_path)

    def found(held: nu.Nu) -> nu.Nu:
        return ENTRY.set_error("") >> body(held)

    # A path that found no cell: said on the entry, nothing edited until it is pointed again.
    edits = editing(at, found, missing=ENTRY.set_error)
    return nuspace.bracketed(head >> nu.ParallelAsync(edits, *renames, *points, *also))


#: The settings a number input and a slider share: min, max and step, under :data:`SETTINGS`.
BOUNDS = {
    "min": setting("min", "Min", nustd.ui.NumberInputRef.slot(size="sm")),
    "max": setting("max", "Max", nustd.ui.NumberInputRef.slot(value=100, size="sm")),
    "step": setting(
        "step", "Step", nustd.ui.NumberInputRef.slot(min=0, step=0.1, value=1, size="sm")
    ),
}


def bounded(state: nu.Shape, control: nu.Nu) -> tuple[nu.Nu, list[nu.Nu]]:
    """``state``'s min, max and step on ``control`` and in :data:`BOUNDS`, both ways.

    What a number input and a slider configure: their bounds or range, and step.
    ``state`` is the cell's own, eg ``nuspace.Cell.from_entry(nuspace.Here.cell).state(Range)``.

    Returns:
        What draws them, and the reactions keeping them live.
    """
    held = {"min": 0.0, "max": 100.0, "step": 1.0}
    setters = {"min": control.set_min, "max": control.set_max, "step": control.set_step}

    def show(name: str) -> nu.Nu:
        value = getattr(state, name).fallback(held[name])
        return setters[name](value) >> BOUNDS[name].set(value)

    reactions = []
    for name in held:
        typed = BOUNDS[name]
        # A cleared bound reads NULL: it goes back to its default.
        typed_value = nu.Float(typed).fallback(held[name])
        reactions += [
            nu.ReactEvery(typed.on_change(), getattr(state, name).set(typed_value)),
            nu.ReactEvery(getattr(state, name).on_change(), show(name)),
        ]
    return nu.Sequential(*(show(name) for name in held)), reactions
