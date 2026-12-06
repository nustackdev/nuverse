"""What the text, input and item Cells share: where their item is, their name as their label, kinds by name.

An editor of one item (a text input, a number input, ...) edits its own
cell's :data:`ITEM` by default. Its Config's Item section can point it at
another item of its kind: the path of the cell holding it (``.`` for this
cell, ``..`` its plane, ``../notes``, ``/team``, ``@<id>``, or a cell's
link pasted, ``/c/team`` or ``/c/@<id>``) and the item's key (blank for
:data:`ITEM`). Where it points is the cell's own state (:class:`Target`),
so two editors pointed at one item edit it together, and a program can
point one by writing it
(``nuspace.Cell.from_id(c).state(Target).target.set(...)``).

The item is reached through the kind's bound handle,
``nuspace.Cell.from_path(path).entity(Kind)``, resolved from the running
cell. An editor edits fields through the item's typed refs
(``handle.get(key).value``); on a key nothing holds yet, its first write
adds the item there (:class:`Edited`).

Every editor draws on one surface, :class:`Editor`: its control in a Field
labelled with the cell's name, and Config behind a gear at the label's end
(:data:`CONFIG`), floating, so it takes no room until asked for. An editor
names only its control's kind and its own settings; :func:`editor` runs the
rest. A viewer has no Field: its body and the gear sit side by side in a
:class:`Viewer`.

The viewers of any kind (:mod:`.items.item`, :mod:`.items.items`,
:mod:`.items.item_picker`) pick the kind too, by name, from the installed
kinds (:func:`kind_options`, read off the registry where the cell is
built), and build what they draw for it at run time with :class:`ForKind`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Generic, TypeVar
from urllib.parse import unquote, urlsplit

import nu
import nuspace
import nustd.kv
import nustd.ui
from nu.engine import Declared
from nu.lang import UNSET, ScalarQuery, Unset
from nuspace.entity import EntityHandle
from nuspace.errors import Exists, Missing, Refused
from nuspace.kernel.here import here_container, here_id
from nuspace.specs import entity_spec, entity_specs
from nuspace.web.interactions import CELL_URL
from nustd.ui.core import Ref as UiRef


if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from nu.domains.shape import Slot, StructuredRef
    from nu.lang.runtime import Runtime
    from nuspace.entity import Entity


__all__ = [
    "BOUNDS",
    "CONFIG",
    "DEFAULT_KIND",
    "ENTRY",
    "GEAR",
    "HERE",
    "ITEM",
    "KEY",
    "KIND",
    "NAME",
    "PATH",
    "ROW",
    "ROWS",
    "SETTINGS",
    "TARGET",
    "Edited",
    "Editing",
    "Editor",
    "ForKind",
    "Located",
    "Target",
    "Viewer",
    "Where",
    "bounded",
    "drawing",
    "editing",
    "editor",
    "kind_of",
    "kind_options",
    "landed",
    "located",
    "named",
    "pointed",
    "render",
    "render_hit",
    "setting",
    "where",
]


#: The path a Config names when it names none: this cell.
HERE = "."

#: The key of the item an editor edits when its Config names none.
ITEM = "value"

#: Where a cell's link starts, its slash dropped: ``/c/<path>``, or ``/c/@<id>`` for its permalink.
_LINK = CELL_URL.rstrip("/")

#: The gear a cell's Config opens from: an icon button, the panel floating under it.
GEAR = nustd.ui.PopoverRef.slot(icon="settings-2", tooltip="Config", title="Config", width=300)

#: The kind a viewer of any kind (:mod:`.item`, :mod:`.items`, :mod:`.item_picker`)
#: shows when its Config names none: text.
DEFAULT_KIND = "nuverse.Text"


class Target(nu.Shape):
    """Where the cell's item is, plain data: ``path``, ``key``, and ``kind`` for a viewer.

    A part missing or blank takes its default: :data:`HERE`, :data:`ITEM`,
    :data:`DEFAULT_KIND`. Kept in the cell's own state (:data:`TARGET`).
    """

    target = nustd.kv.PrimitiveDictRef.slot()


#: The running cell's :class:`Target`.
TARGET = nuspace.Cell.from_entry(nuspace.Here.cell).state(Target).target


#: One row of a Config panel: its label in a left column, the control beside it.
ROW = {"inline": True, "label_width": 64}

#: The space between a Config panel's rows.
ROWS = 2

#: The select a viewer's Config picks the kind with, the control of a "Kind" row.
KIND = nustd.ui.SelectRef.slot(placeholder="No entity kinds registered", size="sm")

#: The path of the cell holding the item, or its link, the control of a "Path" row.
PATH = nustd.ui.InputRef.slot(placeholder=". (this cell)", size="sm")

#: The item's key, the control of a "Key" row.
KEY = nustd.ui.InputRef.slot(placeholder=ITEM, size="sm")


class Where(nustd.ui.Column):
    """Where the item is, a row each: the path of the cell holding it, the item's key."""

    path = nustd.ui.FieldRef.slot(label="Path", **ROW)
    key = nustd.ui.FieldRef.slot(label="Key", **ROW)


class Item(nustd.ui.Column):
    """An editor's Item section: its heading, then where its item is."""

    heading = nustd.ui.TextRef.slot(size="sm", weight="medium")
    where = Where.slot(gap=ROWS)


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


def setting(name: str, label: str, control: Slot) -> nustd.ui.Ref:
    """An editor's own setting ``name``: a Config row labelled ``label``, ``control`` in it."""
    return SETTINGS[name].to(nustd.ui.FieldRef.slot(label=label, **ROW)).control.to(control)


class Viewer(nustd.ui.Row):
    """A viewer's surface: its own body, growing, and the gear its Config opens from, top right.

    A viewer declares its body as ``body`` on a subclass and its Config
    under ``VIEWER.config["which"]``, rows of :data:`ROW` spaced :data:`ROWS`.
    """

    config = GEAR


#: The cell's name, the first of an editor's settings.
NAME = setting("name", "Name", nustd.ui.InputRef.slot(size="sm"))


def _given(held: nu.Nu, name: str) -> nu.Str:
    """One part of a target, ``""`` when missing."""
    return nu.Str(nu.str(nu.Dict(held).get_item(name, "")))


def kind_of(held: nu.Nu) -> nu.Str:
    """The kind a target names, :data:`DEFAULT_KIND` when it names none."""
    kind = _given(held, "kind")
    return nu.Str(nu.If(kind == "", DEFAULT_KIND, kind))


def located(given: str) -> str:
    """The cell path ``given`` names: a path as it is, a cell's link as the path it routes to. Plain python.

    A link, ``/c/<path>`` or ``/c/@<id>``, whole (``https://host/c/...``) or
    from its ``/c/``, is the path after the ``/c``: ``/c/team/notes`` is
    ``/team/notes``, ``/c/@x`` is ``/@x`` (an anchor resets, so ``x``),
    ``/c/`` is ``/``. Its query and fragment go, its names are decoded, as
    ``nuspace.web.resolve`` reads one. Anything else is a path, relative to
    the cell or absolute. A bare ``/c`` is the root's cell named ``c``;
    below it, ``/c/c/notes``.
    """
    text = str(given).strip()
    route = urlsplit(text).path if "://" in text else text
    if not route.startswith(CELL_URL):
        return text
    return unquote(route.split("?")[0].split("#")[0].removeprefix(_LINK))


#: :func:`located` as a term.
Located = nu.host(located, name="Located")


def pointed(
    held: nu.Nu,
    body: Callable[[nu.Str, nu.Str], nu.Nu],
    *,
    missing: Callable[[nu.Str], nu.Nu] | None = None,
) -> nu.Nu:
    """``body(node id, key)`` for the item a target names, blanks filled.

    Both are terms, so ``body`` builds the item's ref on them (the kind's
    handle, ``EntityHandle(kind, node).get(key)``).

    The path (:func:`located`, relative paths from this cell) is resolved
    to its cell's id with ``nuspace.Cell``, one read per segment, then
    everything goes by that id. Resolved again, ``body`` started over,
    whenever a name changes anywhere in the space (a cell added, renamed,
    moved, removed or restored), since any of them may move what the path
    finds. A path that finds no cell addresses nothing: ``missing(why)``
    runs instead of ``body``. A blank path, or :data:`HERE`, is this cell,
    nothing resolved.

    Args:
        held: A target, plain data (:class:`Target`).
        body: What to do with the item.
        missing: What to do while the path finds no cell, given why. Nothing
            when left out.
    """
    given, key = _given(held, "path"), _given(held, "key")
    key = nu.Str(nu.If(key == "", ITEM, key))
    path = nu.Str(Located(given))
    here = (path == "").or_(path == HERE)
    gone = nu.Noop() if missing is None else missing(nu.Str("No cell at ") + given)

    def found(id: nu.Nu) -> nu.Nu:
        return nu.IfDo(nu.Str(id) == "", gone, body(nu.Str(id), key))

    # Strict resolving raises on a path spelled wrong; one finding nothing is not there.
    cell = nuspace.Cell.from_entry(nuspace.Here.cell) / path
    there = nu.If(nuspace.cell.exists(cell), cell.id, "")
    found_id = nu.TryCatch(there, errors=(Missing, ValueError), catch=lambda _: nu.Literal(""))
    resolved = nu.let(found, id=nuspace.atomic(found_id))
    names = nuspace.Space.indexes.by_name.on_descendants_change("*", "ids", "*")
    pathed = nu.ReactLatest(names, resolved, initial=True)
    return nu.IfDo(here, body(here_id(), key), pathed)


E = TypeVar("E", bound="Entity")


class Edited(Generic[E]):
    """The item an editor edits, of one kind at one node by key: its typed ref, and the writes that keep it.

    Field edits go through the typed refs, :attr:`item` (``.value``),
    each wrapped in :meth:`write`: a key nothing holds yet gets the item
    added there first (``add(..., key=key)``). A whole item goes through
    :meth:`put`: replaced when there, added when not.

    Args:
        kind: The kind.
        node: The node's id, a term.
        key: The item's key, a term.
    """

    def __init__(self, kind: type[E], node: nu.StrArg, key: nu.StrArg) -> None:
        self.handle = EntityHandle(kind, node)
        self.key = key
        #: The item, typed as the kind: its fields are refs, read and watched as any.
        self.item = self.handle.get(key)

    def write(self, edit: nu.Nu) -> nu.Nu:
        """``edit``, a write through :attr:`item`'s refs, after the item is added if nothing holds the key. One commit."""
        made = nu.IfDo(self.item.exists().not_(), self.handle.add({}, key=self.key))
        return nuspace.atomic(made >> edit)

    def put(self, fields: object) -> nu.Nu:
        """The item replaced whole by ``fields``, or added under the key when nothing holds it. One commit."""
        there = self.item.exists()
        swap = self.handle.update(self.key, fields)
        return nuspace.atomic(nu.IfDo(there, swap, self.handle.add(fields, key=self.key)))


def editing(
    kind: type[E],
    body: Callable[[Edited[E]], nu.Nu],
    *,
    missing: Callable[[nu.Str], nu.Nu] | None = None,
) -> nu.Nu:
    """``body(edited)`` over the item of ``kind`` the cell points at, started again when it points elsewhere.

    Runs for as long as the cell does. Bare: inside :func:`editor`, or a
    cell's ``nuspace.bracketed``. ``missing(why)`` runs instead while the
    cell points at a path that finds no cell (:func:`pointed`).
    """
    held = nuspace.atomic(TARGET.fallback({}))

    def edit(node: nu.Str, key: nu.Str) -> nu.Nu:
        return body(Edited(kind, node, key))

    return nu.ReactLatest(
        TARGET.on_change(),
        nu.let(lambda t: pointed(t, edit, missing=missing), t=held),
        initial=True,
    )


def where(
    controls: Mapping[str, nu.Nu],
    *,
    shown: Mapping[str, str] | None = None,
) -> tuple[nu.Nu, list[nu.Nu]]:
    """A Config section showing the cell's :class:`Target` and writing it, both ways.

    Args:
        controls: The control asking each part of the target it asks, by
            name, in the order they draw: ``kind`` a select (:data:`KIND`),
            ``path`` and ``key`` inputs (:data:`PATH`, :data:`KEY`).
        shown: What a control shows for a part the target leaves blank, by
            name, eg ``kind`` :data:`DEFAULT_KIND`. Blank otherwise: an
            input's placeholder says the default.

    Returns:
        What draws it, and the reactions keeping it and the target in step.
    """
    blanks = dict(shown or {})
    held = nu.Dict(TARGET.fallback({}))

    def given(name: str) -> nu.Nu:
        value = _given(held, name)
        return nu.If(value == "", blanks[name], value) if name in blanks else value

    show = nu.Sequential(*(control.set(given(f)) for f, control in controls.items()))
    # A select with nothing picked reads NULL: that part is blank.
    asked = nu.Dict.of(
        **{f: nu.Str(control).fallback("").strip() for f, control in controls.items()}
    )
    keep = TARGET.set(asked)
    reactions = [nu.ReactEvery(control.on_change(), keep) for control in controls.values()]
    return show, [*reactions, nu.ReactEvery(TARGET.on_change(), show)]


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
    kind: type[E],
    body: Callable[[Edited[E]], nu.Nu],
    *,
    first: nu.Nu | Unset = UNSET,
    also: Sequence[nu.Nu] = (),
) -> nu.Nu:
    """A whole single item editor on :class:`Editor`: ``body`` over its item, its name and Config, for as long as the cell runs.

    Args:
        kind: The kind it edits.
        body: The item drawn and edited, both ways, on the editor's control,
            given as :class:`Edited`. Started again whenever the cell is
            pointed at another item.
        first: Drawn right after the cell's name, eg a seed of the cell's
            settings: what it writes under :data:`SETTINGS` draws after the name.
        also: More reactions, eg the editor's own settings kept live.
    """
    show_name, renames = named()
    rows = CONFIG.item.where
    asks = {"path": rows.path.control.to(PATH), "key": rows.key.control.to(KEY)}
    show_where, points = where(asks)
    # The heading draws first in its section, before where the item is.
    heading = CONFIG.item.heading.set("Item")
    head = nu.Sequential(show_name, *([] if first is UNSET else [first]), heading, show_where)

    def found(edited: Edited[E]) -> nu.Nu:
        return ENTRY.set_error("") >> body(edited)

    # A path that finds no cell: said on the entry, nothing edited until it does.
    edits = editing(kind, found, missing=ENTRY.set_error)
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


def kind_options() -> list[dict[str, str]]:
    """The installed kinds as select options, ``{value: name, label}``, off the registry where the cell is built."""
    return [{"value": name, "label": spec.label} for name, spec in entity_specs().items()]


def _ui(ref: StructuredRef) -> bool:
    """A ``rooted`` predicate: every chain but a bare ui one stays where it is."""
    return not isinstance(ref, UiRef)


def landed(term: nu.Nu, under: nu.Nu) -> nu.Nu:
    """``term`` with its bare ui chains spliced under ``under``, eg a kind's ``render`` under a column."""
    return nu.shape.reroot(term, under, rooted=_ui)


class ForKind(ScalarQuery):
    """The term ``build(kind, *args)`` makes for a kind known only at run time. Run it with ``nu.MEval``.

    The kind is found by name, through its installed spec
    (:func:`~nuspace.specs.entity_spec`), and ``build`` called with it and
    the arguments' values, plain python, so it can use the kind's own
    verbs (``search``, ``render``) and its handle at a node
    (``EntityHandle(kind, node)``). What it builds is a program of
    its own: its bare ui chains land under ``under``, and each of its store
    accesses is bracketed (``nuspace.bracketed``). Places in it resolve as
    the cell's own do.

    ``under`` is a ui ref the program names bare like any of its ui refs: it
    sits in a structural slot, never read, so the program's own rewrites
    land it first and what is built lands where it does.

    Args:
        kind: The kind's name.
        under: A ui ref what is built lands under.
        *args: More values ``build`` is given, evaluated first.
        build: A module level function, ``(kind, *args) -> nu.Nu``.

    Raises:
        LookupError: When it runs, no installed kind has the name
            (:func:`~nuspace.specs.entity_spec`).
    """

    _structural = Declared(value=frozenset({1}), name="structural")

    def __init__(
        self,
        kind: nu.StrArg,
        under: nu.Nu,
        *args: nu.Arg,
        build: Callable[..., nu.Nu],
    ) -> None:
        super().__init__(kind, under, *args)
        self.build = build

    def _term(self, kind: object, args: Sequence[object]) -> nu.Nu:
        made = self.build(entity_spec(str(kind)).kind, *args)
        return nuspace.bracketed(landed(made, self._children[1]))

    def _compile(self, nid: int, children: tuple[Callable, ...]) -> Callable:
        kind, rest = children[0], children[2:]

        def thunk(rt: Runtime) -> object:
            return self._term(kind(rt), [arg(rt) for arg in rest])

        return thunk

    def _acompile(self, nid: int, children: tuple[Callable, ...]) -> Callable:
        kind, rest = children[0], children[2:]

        async def athunk(rt: Runtime) -> object:
            return self._term(await kind(rt), [await arg(rt) for arg in rest])

        return athunk


def render(kind: type[Entity], node: str, key: str) -> nu.Nu:
    """One item drawn in full by its kind's ``render``: a :class:`ForKind` build."""
    return kind.render(EntityHandle(kind, node).get(key))


def render_hit(kind: type[Entity], node: str, key: str) -> nu.Nu:
    """One item drawn as a search hit by its kind's ``render_hit``: a :class:`ForKind` build."""
    return kind.render_hit(EntityHandle(kind, node).get(key))


def drawing(
    kind: nu.StrArg,
    node: nu.StrArg,
    key: nu.StrArg,
    under: nu.Nu,
    *,
    hit: bool = False,
) -> nu.Nu:
    """The item at an address, all three known only at run time, drawn under ``under``. Brackets itself.

    Raises:
        LookupError: When it runs, no installed kind has the name.
    """
    built = ForKind(kind, under, node, key, build=render_hit if hit else render)
    return nu.MEval(built)
