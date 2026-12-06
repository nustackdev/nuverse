"""nuverse's Cells, loaded the way the kernel loads them and run on a real store."""

from __future__ import annotations

import asyncio
import datetime
from typing import TYPE_CHECKING

import pytest
from _support import fixed

import nu
import nuspace
import nuspace.web
import nuverse
from nuspace.kernel.here import inside
from nuspace.shapes.node import NOOP
from nuspace.specs import kind_name
from nuspace.utils.tree import parent_of
from nuspace.web.shell import Shell
from nuspace.web.utils import CellRoot
from nustd.ui.core import OP_NOTIFY, Frame, WsSession
from nustd.ui.core.session import Session
from nuverse.cells._editing import ITEM, Target, located
from nuverse.cells.debugging import cell_lens, entity_lens, plane_lens
from nuverse.cells.examples import converter, password, ticker
from nuverse.cells.inputs import (
    checkbox,
    date_picker,
    number_input,
    select,
    slider,
    switch,
    text_input,
)
from nuverse.cells.items import item, item_picker, items
from nuverse.cells.planes import plane
from nuverse.cells.text import table, text_editor
from nuverse.entities.date import Date
from nuverse.entities.flag import Flag
from nuverse.entities.number import Number
from nuverse.entities.row import Row
from nuverse.entities.text import Text
from nuverse.progs import parallel


CELLS = nuverse.extension().cells


if TYPE_CHECKING:
    from collections.abc import Callable


Space = nuspace.Space


class _Browser(WsSession):
    """A session with no socket. Keeps frames, and plays the select's part.

    Attributes:
        select: The name of the select it plays.
    """

    select = "cell"

    def __init__(self) -> None:
        super().__init__(ws=None)
        self.frames: list[Frame] = []
        self.selected = ""

    async def send(self, frame: Frame) -> None:
        self.frames.append(frame)
        if frame.ref[-1] == self.select and isinstance(frame.payload, str):
            self.selected = frame.payload

    async def aread(self, path: tuple[str, ...], field: str | None = None) -> object:
        assert path[-1] == self.select
        return self.selected

    def notify(self, path: tuple[str, ...], payload: object) -> None:
        self._dispatch(Frame(OP_NOTIFY, ref=path, payload=payload))

    def pick(self, cell_id: str) -> None:
        """What the dropdown does: select locally, notify a change."""
        self.selected = cell_id
        self.notify(self.path(self.select), {"event": "change", "value": cell_id})

    def path(self, name: str) -> tuple[str, ...]:
        return next(f.ref for f in self.frames if f.ref[-1] == name)

    def last(self, name: str) -> object:
        return next(f.payload for f in reversed(self.frames) if f.ref[-1] == name)

    def options(self) -> list:
        """The dropdown's latest list."""
        writes = [f.payload for f in self.frames if f.ref[-1] == self.select]
        return next(w["options"] for w in reversed(writes) if isinstance(w, dict))


async def _until(check: Callable[[], bool], timeout: float = 3.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while not check():
        assert asyncio.get_running_loop().time() < deadline, "timed out"
        await asyncio.sleep(0.01)


# --- the space, as a test makes and reads it ---------------------------------------


async def _plane(store, plane: str = "p", **fields: object) -> None:
    """A plane on ``parallel.serve.async``, under root unless ``parent=`` says otherwise, one commit."""
    parent = fields.pop("parent", "root")
    await store.do(fixed.plane(parent, parallel.serve.async_.SOURCE, id=plane, **fields))


async def _cell(store, plane: str, prog: str, cell: str, **fields: object) -> None:
    """A cell from source, one commit."""
    await store.do(fixed.cell(plane, prog, id=cell, **fields))


async def _spec_cell(store, spec: object, cell: str = "c", plane: str = "p") -> None:
    """A cell made from ``spec`` as ``cell``, on ``plane``, made first when missing."""
    if not await store.read(nuspace.cell.exists(nuspace.Cell.from_id(plane))):
        await _plane(store, plane)
    await store.do(fixed.spec_cell(plane, spec, id=cell))


async def _write(store, term: nu.Nu) -> None:
    """``term`` as a program would write it: one commit to the State store."""
    await store.do(term)


def _value(kind: type, cell: str = "c", key: str = ITEM) -> nu.Nu:
    """The ``value`` of an item of ``kind`` on ``cell``, by its address."""
    return nuspace.Cell.from_id(cell).entity(kind).get(key).value


def _state(cell: str, shape: type) -> object:
    """``cell``'s own state, typed as ``shape``."""
    return nuspace.Cell.from_id(cell).state(shape)


async def _load(store, plane: str, cell: str) -> nu.Nu:
    """The cell's program, loaded as a cell run on a tab loads it: its ui under the cell's node in a pane."""
    rewrite = CellRoot(Shell.viewer, "pane", cell)
    prog = Space.nodes[cell].prog
    load = prog.construct(scope={"plane": plane, "cell": cell}).transform(rewrite)
    return await store.run(nuspace.atomic(load))


async def _running(store, plane: str, cell: str, browser: _Browser) -> asyncio.Task:
    """The cell's program run as the kernel runs it: inside its ``Here`` frame."""
    term = inside(
        await _load(store, plane, cell), cell=nuspace.Cell.from_entry(["root", plane, cell])
    )
    return asyncio.create_task(nu.arun(term, store.ctx.bind(Session, browser)))


async def _settles(store, term: nu.Nu, check: Callable[[object], bool]) -> object:
    """``term`` read until ``check`` holds for it, then that value."""
    deadline = asyncio.get_running_loop().time() + 3.0
    while not check(value := await store.read(term)):
        assert asyncio.get_running_loop().time() < deadline, f"timed out on {value!r}"
        await asyncio.sleep(0.01)
    return value


async def _listening() -> None:
    """A beat for a running cell's reactions to subscribe after its first paint.

    An editor paints, then subscribes: a notify landing in between is lost,
    as it would be in a browser that typed within the same milliseconds.
    """
    await asyncio.sleep(0.1)


# --- lenses -------------------------------------------------------------------------


def _keys(columns: dict) -> dict:
    """``{key: preview}`` of a lens frame's first column."""
    return {e["key"]: e["preview"] for e in columns["columns"][0]["entries"]}


async def test_plane_lens_browses_its_own_plane(store):
    await _plane(store, name="Home")
    await _cell(store, "p", plane_lens.CELL.install.source, "me")
    browser = _Browser()
    task = await _running(store, "p", "me", browser)
    try:
        await _until(lambda: any(f.ref[-1] == "lens" for f in browser.frames))
        shown = _keys(browser.last("lens"))
        # A node keeps no name: its entry in root does.
        assert shown["kind"] == "plane"
        assert {"prog", "fabrics", "version"} <= set(shown)
        # State is in the other store: a lens on the plane does not see it.
        assert "state" not in shown
    finally:
        task.cancel()


async def test_cell_lens_follows_the_select(store):
    await _plane(store)
    await _cell(store, "p", cell_lens.CELL.install.source, "me", name="lens")
    # Every cell has a name now: c1's is its id, as an unnamed cell was listed.
    await _cell(store, "p", "one", "c1", name="c1")
    await _cell(store, "p", "two", "c2", name="second")
    await store.do(nuspace.cell.set_meta("c2", {"marker": 1}))
    browser = _Browser()
    task = await _running(store, "p", "me", browser)
    try:
        # Every cell listed in order, by name. The first other cell picked.
        await _until(lambda: any(f.ref[-1] == "lens" for f in browser.frames))
        assert browser.last("cell") == "c1"
        assert browser.options() == [
            {"value": "me", "label": "lens"},
            {"value": "c1", "label": "c1"},
            {"value": "c2", "label": "second"},
        ]
        assert _keys(browser.last("lens"))["prog"] == "one"

        # A pick restarts the lens on the other cell.
        before = len(browser.frames)
        browser.pick("c2")
        await _until(lambda: any(f.ref[-1] == "lens" for f in browser.frames[before:]))
        assert _keys(browser.last("lens"))["prog"] == "two"

        # Moving the cursor reads the picked cell, not the first one.
        before = len(browser.frames)
        browser.notify(browser.path("lens"), {"event": "change", "value": ["meta"]})
        await _until(lambda: any(f.ref[-1] == "lens" for f in browser.frames[before:]))
        meta = browser.last("lens")["columns"][1]["entries"]
        assert [(e["key"], e["preview"]) for e in meta] == [("marker", "1")]

        # A cell added shows up in the list, a cell removed leaves it.
        await _cell(store, "p", "three", "c3", name="c3")
        await _until(lambda: browser.options()[-1] == {"value": "c3", "label": "c3"})
        await store.do(nuspace.cell.remove(nuspace.Cell.from_id("c1")))
        await _until(lambda: {"value": "c1", "label": "c1"} not in browser.options())
    finally:
        task.cancel()


async def test_cell_lens_alone_on_its_plane_browses_itself(store):
    await _plane(store)
    await _cell(store, "p", cell_lens.CELL.install.source, "me")
    browser = _Browser()
    task = await _running(store, "p", "me", browser)
    try:
        await _until(lambda: any(f.ref[-1] == "lens" for f in browser.frames))
        assert browser.selected == "me"
        assert cell_lens.CELL.install.source.startswith(_keys(browser.last("lens"))["prog"][:20])
    finally:
        task.cancel()


TEXT, NUMBER, FLAG = kind_name(Text), kind_name(Number), kind_name(Flag)


def _at(kind: type, path: str, key: str) -> nu.Nu:
    """An item's ``value`` in the cell at ``path``: ``@<id>`` for one by id, ``/`` for the space's own."""
    return nuspace.Cell.from_path(path).entity(kind).get(key).value


# --- every Cell: a shim in the cell, the code in the package ------------------------


@pytest.mark.parametrize("spec", CELLS, ids=lambda s: s.name)
async def test_every_cell_runs_from_its_shim(store, spec):
    """The cell stores the shim and nothing else; loaded, it is the Cell's whole program."""
    await _spec_cell(store, spec)
    assert await store.read(Space.nodes["c"].prog) == spec.install.source
    assert await store.read(Space.nodes["c"].spec) == f"nuverse.{spec.name}"
    nu.validate(nu.compile(await _load(store, "p", "c")))


def test_every_cell_is_one_import_line_or_an_editable_lens():
    for spec in CELLS:
        lines = spec.install.source.strip().splitlines()
        if spec.group != "Debugging":
            assert lines == [f"from nuverse.cells.{_module(spec)} import out"], spec.name


def _module(spec: object) -> str:
    category = spec.group.lower()
    name = {"text": "text_editor"}.get(spec.name, spec.name)
    return f"{category}.{name}"


def _shown(browser: _Browser, text: str) -> Callable[[], bool]:
    """Whether the editor was handed ``text``."""
    return lambda: any(f.ref[-1] == "text" and f.payload == text for f in browser.frames)


async def test_text_editor_shows_what_a_program_writes_and_keeps_what_is_typed(store):
    await _spec_cell(store, text_editor.CELL)
    browser = _Inputs()
    task = await _running(store, "p", "c", browser)
    try:
        await _until(_shown(browser, ""))
        await _write(store, _value(Text).set("Water the basil"))
        await _until(_shown(browser, "Water the basil"))
        browser.type("text", value="Basil likes sun")
        await _settles(store, _value(Text), lambda v: v == "Basil likes sun")
    finally:
        task.cancel()


async def test_text_editor_keeps_what_the_send_key_sent(store):
    await _spec_cell(store, text_editor.CELL)
    browser = _Inputs()
    task = await _running(store, "p", "c", browser)
    try:
        await _until(_shown(browser, ""))
        path = next(f.ref for f in browser.frames if f.ref[-1] == "text")
        browser.notify(path, {"event": "submit", "value": "Basil likes sun"})
        await _settles(store, _value(Text), lambda v: v == "Basil likes sun")
    finally:
        task.cancel()


async def test_add_cell_hands_the_new_cell_to_what_follows(store):
    """The id is minted when the term runs; ``id_into`` holds it for the writes after."""
    await _plane(store)
    spec = text_editor.CELL
    made = nu.let(
        lambda cell: (
            spec.install(spec, parent="p", id_into=cell)
            >> nuspace.atomic(
                nuspace.Cell.from_id(nu.Str(cell)).entity(Text).get(ITEM).value.set("Basil")
            )
        ),
        cell="",
    )
    await store.run(made >> made)
    first, second = await store.read(nuspace.plane.children("p"))
    assert first != second
    for cell in (first, second):
        assert await store.read(Space.nodes[cell].spec) == "nuverse.text"
        assert await store.read(_value(Text, cell)) == "Basil"


async def test_table_seeds_once_and_stores_what_the_browser_asks(store):
    await _spec_cell(store, table.CELL)
    order = nu.ToList(_state("c", table.Sheet).order)
    name = nuspace.Cell.from_id("c").entity(Row).get("r2").cells["name"]
    browser = _Browser()
    task = await _running(store, "p", "c", browser)
    try:
        await _until(lambda: any(f.ref[-1] == "table" for f in browser.frames))
        assert await store.read(order) == ["r1", "r2", "r3"]

        # An edit is stored as asked and shipped back.
        browser.notify(
            browser.path("table"),
            {"event": "edit", "key": "r2", "row_index": 1, "column": "name", "value": "Basil"},
        )
        await _settles(store, name, lambda v: v == "Basil")
        await _until(lambda: "Basil" in str(browser.last("table")))

        # A row added lands where asked under a fresh key; a delete takes it out again.
        browser.notify(browser.path("table"), {"event": "add", "index": 0})
        added = (await _settles(store, order, lambda v: len(v) == 4))[0]
        assert added not in ("r1", "r2", "r3")
        browser.notify(
            browser.path("table"), {"event": "delete", "keys": [added], "row_indexes": [0]}
        )
        await _settles(store, order, lambda v: v == ["r1", "r2", "r3"])
    finally:
        task.cancel()

    # A second run finds it seeded and leaves the rows alone.
    browser = _Browser()
    task = await _running(store, "p", "c", browser)
    try:
        await _until(lambda: any(f.ref[-1] == "table" for f in browser.frames))
        assert await store.read(name) == "Basil"
        assert await store.read(order) == ["r1", "r2", "r3"]
    finally:
        task.cancel()


async def test_table_rows_are_the_cells_row_entities(store):
    """The grid's typed rows and the place's row items are one mapping in State."""
    await _spec_cell(store, table.CELL)
    await _write(store, table.rows("c")["r1"].cells["name"].set("Basil"))
    placed = nuspace.Cell.from_id("c").entity(Row)
    assert await store.read(placed.get("r1").cells["name"]) == "Basil"
    assert await store.read(nuspace.atomic(Row.search(text="basil"))) == [
        ({"kind": kind_name(Row), "node": "c", "key": "r1"}, "Basil")
    ]


async def test_a_row_a_program_adds_shows_last_and_leaves_the_order_alone(store):
    await _spec_cell(store, table.CELL)
    order = nu.ToList(_state("c", table.Sheet).order)
    browser = _Browser()
    task = await _running(store, "p", "c", browser)
    try:
        await _until(lambda: _painted_whole(browser))
        rows = nuspace.Cell.from_id("c").entity(Row)
        await _write(store, rows.get("a0").cells["name"].set("Mint"))
        await _until(lambda: "Mint" in str(browser.last("table")))
        assert await store.read(order) == ["r1", "r2", "r3"]
    finally:
        task.cancel()

    # Painted whole, it comes after every row the order names.
    browser = _Browser()
    task = await _running(store, "p", "c", browser)
    try:
        await _until(lambda: _painted_whole(browser))
        whole = next(f.payload for f in browser.frames if f.ref[-1] == "table")
        keys = [row["_key"] for row in whole["rows"]]
        assert keys == ["r1", "r2", "r3", "a0"]
    finally:
        task.cancel()


def _painted_whole(browser: _Browser) -> bool:
    """Whether the table was painted whole once."""
    return any(f.ref[-1] == "table" and isinstance(f.payload, dict) for f in browser.frames)


# --- inputs: user input, stored, shown back -----------------------------------------


class _Inputs(_Browser):
    """A session whose inputs hold what was typed, by ref path, and answer reads with it.

    A read of an input nothing was typed into answers what was last written to it.
    """

    def __init__(self) -> None:
        super().__init__()
        self.values: dict[tuple[str, ...], object] = {}

    async def aread(self, path: tuple[str, ...], field: str | None = None) -> object:
        typed = [k for k in self.values if path[-len(k) :] == k]
        if typed:
            return self.values[max(typed, key=len)]
        written = [
            f.payload for f in self.frames if f.ref == path and not isinstance(f.payload, dict)
        ]
        return written[-1] if written else ""

    def type(self, *names: str, value: object) -> None:
        """What an input does: hold the value locally, notify a change."""
        self.values[names] = value
        self.notify(
            next(f.ref for f in self.frames if f.ref[-len(names) :] == names),
            {"event": "change", "value": value},
        )

    def shown(self, *names: str) -> list:
        """Every payload written to the ref ending in ``names``, oldest first."""
        return [f.payload for f in self.frames if f.ref[-len(names) :] == names]


async def _input(store, module: object, cell: str = "c") -> tuple[_Inputs, asyncio.Task]:
    """A cell of ``module`` made as ``cell`` on ``p``, running, its first paint done."""
    await _spec_cell(store, module.CELL, cell)
    browser = _Inputs()
    task = await _running(store, "p", cell, browser)
    await _until(lambda: browser.shown("entry") and browser.shown("entry", "control"))
    await _listening()
    return browser, task


async def test_number_input_stores_what_is_typed_and_shows_what_is_set(store):
    browser, task = await _input(store, number_input)
    try:
        # Labelled with the cell's name, bounded 0 to 100, a step of 1.
        assert {"label": "number_input"} in browser.shown("entry")
        assert {"min": 0.0} in browser.shown("entry", "control")
        assert {"max": 100.0} in browser.shown("entry", "control")
        assert {"step": 1.0} in browser.shown("entry", "control")

        browser.type("entry", "control", value=42)
        await _settles(store, _value(Number), lambda v: v == 42.0)

        # Set by a program: the running cell shows it.
        await _write(store, _value(Number).set(7.5))
        await _until(lambda: 7.5 in browser.shown("entry", "control"))

        # Config: a bound typed is stored in the cell's own state and applied.
        browser.type("min", "control", value=-3)
        await _until(lambda: {"min": -3.0} in browser.shown("entry", "control"))
        assert await store.read(_state("c", number_input.Bounds).min) == -3.0

        # Renamed under Config: the cell is renamed.
        browser.type("name", "control", value="budget")
        await _until(lambda: {"label": "budget"} in browser.shown("entry"))
        assert await store.read(Space.entries["p"].children["c"].name) == "budget"
    finally:
        task.cancel()


@pytest.mark.parametrize(
    ("module", "kind", "typed", "stored", "set_to", "shown"),
    [
        (text_input, Text, "Basil", "Basil", "Thyme", "Thyme"),
        (switch, Flag, True, True, False, False),
        (checkbox, Flag, True, True, False, False),
        (select, Text, "Two", "Two", "Three", "Three"),
        (
            date_picker,
            Date,
            "2026-10-06",
            datetime.date(2026, 10, 6),
            "2027-01-01",
            "2027-01-01",
        ),
        (slider, Number, 30, 30.0, 55.0, 55.0),
    ],
    ids=lambda v: getattr(v, "__name__", "").rpartition(".")[2] or None,
)
async def test_an_input_stores_what_is_typed_and_shows_what_is_set(
    store, module, kind, typed, stored, set_to, shown
):
    browser, task = await _input(store, module)
    try:
        browser.type("entry", "control", value=typed)
        await _settles(store, _value(kind), lambda v: v == stored)
        await _write(store, _value(kind).set(set_to))
        await _until(lambda: browser.shown("entry", "control")[-1] == shown)
        # Labelled by the cell's name, renamed from Config.
        browser.type("name", "control", value="mine")
        await _until(lambda: {"label": "mine"} in browser.shown("entry"))
        assert await store.read(Space.entries["p"].children["c"].name) == "mine"
    finally:
        task.cancel()


async def test_a_cleared_date_is_gone(store):
    browser, task = await _input(store, date_picker)
    try:
        assert browser.shown("entry", "control")[0] == ""
        browser.type("entry", "control", value="2026-10-06")
        await _settles(store, _value(Date), lambda v: v == datetime.date(2026, 10, 6))
        # Cleared, the picker holds no date: it reads NULL.
        browser.type("entry", "control", value=None)
        await _settles(store, _value(Date).exists(), lambda v: not v)
    finally:
        task.cancel()


async def test_select_options_come_from_config(store):
    browser, task = await _input(store, select)
    try:
        assert {"options": select.OPTIONS} in browser.shown("entry", "control")
        browser.type("options", "control", value=["Red", "Blue"])
        await _until(lambda: browser.shown("entry", "control")[-1] == {"options": ["Red", "Blue"]})
        assert browser.shown("options", "control")[-1] == ["Red", "Blue"]
        assert await store.read(nu.ToList(_state("c", select.Choice).options)) == ["Red", "Blue"]
    finally:
        task.cancel()


async def test_slider_range_comes_from_config(store):
    browser, task = await _input(store, slider)
    try:
        assert {"max": 100.0} in browser.shown("entry", "control")
        browser.type("max", "control", value=10)
        await _until(lambda: {"max": 10.0} in browser.shown("entry", "control"))
        assert 10.0 in browser.shown("max", "control")
    finally:
        task.cancel()


# --- one item, many editors: pointed by a cell path ----------------------------------


@pytest.mark.parametrize(
    ("given", "path"),
    [
        ("", ""),
        (".", "."),
        ("../notes", "../notes"),
        ("/team/notes", "/team/notes"),
        ("@p_1", "@p_1"),
        ("/c/team/my%20notes", "/team/my notes"),
        ("/c/@p_1", "/@p_1"),
        ("/c/@p_1/notes?tab=2#top", "/@p_1/notes"),
        ("/c/", "/"),
        ("https://space.local:8000/c/team/notes?k=v", "/team/notes"),
        ("/cat", "/cat"),
        ("/c", "/c"),
    ],
)
def test_a_path_is_kept_and_a_link_is_the_path_it_routes_to(given, path):
    assert located(given) == path


async def test_config_points_an_editor_at_another_cells_item(store):
    mine, first = await _input(store, text_input, "a")
    theirs, second = await _input(store, text_input, "b")
    try:
        # Its Config shows where its item is: blanks, this cell's value.
        assert theirs.shown("where", "path", "control")[-1] == ""
        assert theirs.shown("key", "control")[-1] == ""

        await store.do(nuspace.cell.rename(nuspace.Cell.from_id("a"), "herbs"))
        mine.type("entry", "control", value="Basil")
        await _settles(store, _value(Text, "a"), lambda v: v == "Basil")

        # Pointed at a's item by its path from b, b shows it and edits it.
        theirs.type("path", "control", value="../herbs")
        target = _state("b", Target).target
        await _settles(store, target, lambda v: (v or {}).get("path") == "../herbs")
        await _until(lambda: theirs.shown("entry", "control")[-1] == "Basil")
        theirs.type("entry", "control", value="Thyme")
        await _settles(store, _value(Text, "a"), lambda v: v == "Thyme")
        await _until(lambda: mine.shown("entry", "control")[-1] == "Thyme")
        # b's own item was never written.
        assert await store.read(_value(Text, "b").exists()) is False
    finally:
        first.cancel()
        second.cancel()


@pytest.mark.parametrize(
    ("path", "key", "owner"),
    [
        ("..", "title", "@p"),
        ("/", "readme", "/"),
        ("../x", "v", "@x"),
        ("/pantry/x", "v", "@x"),
        ("@x", "v", "@x"),
        ("/c/@x", "v", "@x"),
        ("/c/pantry/x", "v", "@x"),
        ("https://space.local/c/pantry/x?tab=1", "v", "@x"),
    ],
)
async def test_a_program_points_an_editor_at_any_cell_by_path_or_link(store, path, key, owner):
    await _plane(store, name="pantry")
    await _spec_cell(store, number_input.CELL)
    await _cell(store, "p", NOOP, "x", name="x")
    await _write(store, _state("c", Target).target.set({"path": path, "key": key}))
    browser = _Inputs()
    task = await _running(store, "p", "c", browser)
    try:
        await _until(lambda: browser.shown("entry", "control"))
        await _listening()
        browser.type("entry", "control", value=12)
        await _settles(store, _at(Number, owner, key), lambda v: v == 12.0)
        # Nothing written to its own cell.
        assert await store.read(_value(Number).exists()) is False
    finally:
        task.cancel()


async def test_an_editor_adds_the_item_on_its_first_write_and_edits_it_after(store):
    browser, task = await _input(store, text_input)
    held = nuspace.Cell.from_id("c").entity(Text)
    try:
        # Shown, not written: nothing holds the key yet.
        assert await store.read(held.keys()) == []
        browser.type("entry", "control", value="Basil")
        await _settles(store, _value(Text), lambda v: v == "Basil")
        assert await store.read(held.keys()) == [ITEM]
        browser.type("entry", "control", value="Thyme")
        await _settles(store, _value(Text), lambda v: v == "Thyme")
        assert await store.read(held.keys()) == [ITEM]
    finally:
        task.cancel()


async def test_an_editor_by_a_path_no_cell_holds_says_so_and_follows_it_when_named(store):
    await _spec_cell(store, text_input.CELL, "a")
    await _write(store, _value(Text, "a").set("Basil"))
    await _spec_cell(store, text_input.CELL, "b")
    await _write(store, _state("b", Target).target.set({"path": "../herbs"}))
    browser = _Inputs()
    task = await _running(store, "p", "b", browser)
    try:
        # Nothing at the path: said on the entry, nothing written anywhere.
        await _until(lambda: {"error": "No cell at ../herbs"} in browser.shown("entry"))
        assert await store.read(_value(Text, "b").exists()) is False

        # a renamed to the path's name: resolved, the error cleared, a's item edited.
        await store.do(nuspace.cell.rename(nuspace.Cell.from_id("a"), "herbs"))
        await _until(lambda: browser.shown("entry", "control")[-1:] == ["Basil"])
        assert browser.shown("entry")[-1] == {"error": ""}
        await _listening()
        browser.type("entry", "control", value="Thyme")
        await _settles(store, _value(Text, "a"), lambda v: v == "Thyme")

        # Renamed away: nothing at the path again, and said so.
        await store.do(nuspace.cell.rename(nuspace.Cell.from_id("a"), "basil"))
        await _until(lambda: browser.shown("entry")[-1] == {"error": "No cell at ../herbs"})
    finally:
        task.cancel()


async def test_a_malformed_path_is_no_cell(store):
    await _spec_cell(store, text_input.CELL)
    await _write(store, _state("c", Target).target.set({"path": "a//b"}))
    browser = _Inputs()
    task = await _running(store, "p", "c", browser)
    try:
        await _until(lambda: {"error": "No cell at a//b"} in browser.shown("entry"))
    finally:
        task.cancel()


# --- the entity lens: one cell's items, by kind, raw and rendered ----------------------


class _Lens(_Inputs):
    """An entity lens's session: its lens moves, its Config path is typed."""

    def column(self, index: int) -> dict:
        """``{key: preview}`` of the latest cascade's column ``index``, ``{}`` when it has none or is gone."""
        painted = self.last("lens")
        if not isinstance(painted, dict):
            return {}
        columns = painted["columns"]
        return _rows(columns[index]) if index < len(columns) else {}

    async def nav(self, cursor: list[str]) -> None:
        """What a click does: the whole new cursor sent, then its cascade painted."""
        before = len(self.frames)
        self.notify(self.path("lens"), {"event": "change", "value": cursor})
        await _until(
            lambda: (
                any(f.ref[-1] == "lens" for f in self.frames[before:])
                and self.last("lens")["cursor"] == cursor
            )
        )


def _rows(column: dict) -> dict:
    return {e["key"]: e["preview"] for e in column["entries"]}


async def _lens_cell(store, cell: str = "me") -> None:
    """An entity lens made as ``cell`` on ``p``."""
    await _cell(store, "p", entity_lens.CELL.install.source, cell, name="lens")


async def _lens(store, cell: str = "me") -> tuple[_Lens, asyncio.Task]:
    """The entity lens ``cell`` on ``p`` running, its first cascade painted."""
    browser = _Lens()
    task = await _running(store, "p", cell, browser)
    await _until(lambda: any(f.ref[-1] == "lens" for f in browser.frames))
    await _listening()
    return browser, task


def test_the_entity_lens_is_one_import_line():
    assert entity_lens.CELL.install.source == f"from {entity_lens.__name__} import out\n"
    assert (entity_lens.CELL.name, entity_lens.CELL.label) == ("entity_lens", "Entity lens")
    assert entity_lens.CELL.group == "Debugging"


async def test_entity_lens_browses_its_own_cells_items_by_kind(store):
    await _plane(store)
    await _lens_cell(store)
    await _cell(store, "p", "one", "c1", name="c1")
    await _write(
        store,
        _at(Text, "@me", "value").set("# Basil")
        >> _at(Number, "@me", "n").set(42.0)
        >> _at(Text, "@c1", "x").set("Thyme")
        >> _at(Text, "@p", "title").set("Garden"),
    )
    browser, task = await _lens(store)
    try:
        # Its own cell by default: the kinds holding its items, by label.
        assert browser.shown("which", "path", "control")[-1] == ""
        assert browser.column(0) == {NUMBER: "Number", TEXT: "Text"}

        # A kind: its keys. An item: its stored fields, and drawn by its kind.
        await browser.nav([TEXT])
        assert browser.column(1) == {"value": ""}
        await browser.nav([TEXT, "value"])
        assert browser.column(2) == {"value": "# Basil"}
        await _until(lambda: browser.shown("drawn", "view")[-1:] == ["# Basil"])

        # A write repaints both, the cursor kept.
        await _write(store, _at(Text, "@me", "value").set("# Thyme"))
        await _until(lambda: browser.column(2) == {"value": "# Thyme"})
        await _until(lambda: browser.shown("drawn", "view")[-1:] == ["# Thyme"])

        # A kind written later shows up.
        await _write(store, _at(Flag, "@me", "f").set(True))
        await _until(lambda: browser.column(0) == {FLAG: "Flag", NUMBER: "Number", TEXT: "Text"})

        # A cursor naming no kind: one error column, the rest kept.
        await browser.nav(["nope", "x"])
        assert list(browser.column(1)) == ["error"]
    finally:
        task.cancel()


async def test_entity_lens_follows_the_path_its_config_names(store):
    await _plane(store, name="garden")
    await _lens_cell(store)
    await _cell(store, "p", "one", "c1", name="c1")
    await _write(
        store,
        _at(Text, "@c1", "x").set("Thyme")
        >> _at(Text, "@p", "title").set("Garden")
        >> _at(Flag, "/", "done").set(True),
    )
    browser, task = await _lens(store)
    try:
        # Its plane, by a relative path.
        browser.type("path", "control", value="..")
        await _settles(store, _state("me", Target).target, lambda v: (v or {}).get("path") == "..")
        await _until(lambda: browser.column(0) == {TEXT: "Text"})
        await browser.nav([TEXT, "title"])
        assert browser.column(2) == {"value": "Garden"}

        # The space's own, from the root: the cursor back at the root.
        browser.type("path", "control", value="/")
        await _until(
            lambda: browser.last("lens")["cursor"] == [] and browser.column(0) == {FLAG: "Flag"}
        )

        # A sibling by its permalink.
        browser.type("path", "control", value="/c/@c1")
        await _until(lambda: browser.column(0) == {TEXT: "Text"})
        await browser.nav([TEXT])
        assert browser.column(1) == {"x": ""}

        # A path no cell holds: said so, until a cell is named there.
        browser.type("path", "control", value="/garden/herbs")
        await _until(lambda: {"value": "No cell at /garden/herbs"} in browser.shown("note"))
        await store.do(nuspace.cell.rename(nuspace.Cell.from_id("c1"), "herbs"))
        await _until(lambda: browser.column(0) == {TEXT: "Text"})
    finally:
        task.cancel()


# --- items of any kind ---------------------------------------------------------------


async def test_item_draws_any_item_in_full_and_again_when_it_changes(store):
    await _spec_cell(store, item.CELL)
    await _write(store, _value(Text).set("# Basil"))
    browser = _Inputs()
    task = await _running(store, "p", "c", browser)
    try:
        # Left as it is: its own cell's text, drawn by the kind's render.
        await _until(lambda: browser.shown("view") and browser.shown("view")[-1] == "# Basil")
        await _write(store, _value(Text).set("# Thyme"))
        await _until(lambda: browser.shown("view")[-1] == "# Thyme")

        # Pointed at a number on its plane.
        await _write(store, _at(Number, "@p", "n").set(42.0))
        pointed = {"kind": NUMBER, "path": "..", "key": "n"}
        await _write(store, _state("c", Target).target.set(pointed))
        await _until(lambda: {"value": "42"} in browser.shown("view"))
        assert browser.shown("which", "kind", "control")[-1] == NUMBER
        assert browser.shown("which", "path", "control")[-1] == ".."
        assert browser.shown("which", "key", "control")[-1] == "n"
        # The number written again: drawn again.
        await _write(store, _at(Number, "@p", "n").set(7.0))
        await _until(lambda: {"value": "7"} in browser.shown("view"))
    finally:
        task.cancel()


async def test_item_draws_a_plane_item_by_the_planes_path(store):
    await _spec_cell(store, item.CELL)
    await _plane(store, "q", name="pantry")
    await _write(store, _at(Number, "@q", "n").set(42.0))
    pointed = {"kind": NUMBER, "path": "/pantry", "key": "n"}
    await _write(store, _state("c", Target).target.set(pointed))
    browser = _Inputs()
    task = await _running(store, "p", "c", browser)
    try:
        await _until(lambda: {"value": "42"} in browser.shown("view"))
        # Renamed away: nothing left at the path to draw, and why.
        await store.do(nuspace.cell.rename(nuspace.Cell.from_id("q"), "larder"))
        await _until(lambda: {"value": "No cell at /pantry"} in browser.shown("note"))
        # Named back: drawn again.
        await store.do(nuspace.cell.rename(nuspace.Cell.from_id("q"), "pantry"))
        await _until(lambda: browser.shown("view")[-1:] == [{"value": "42"}])
    finally:
        task.cancel()


async def test_item_says_why_it_cannot_draw_a_kind_not_installed(store):
    await _spec_cell(store, item.CELL)
    await _write(store, _state("c", Target).target.set({"kind": "nowhere.Kind"}))
    browser = _Inputs()
    task = await _running(store, "p", "c", browser)
    try:
        await _until(lambda: any("Cannot draw this item" in str(n) for n in browser.shown("note")))
    finally:
        task.cancel()


async def test_items_lists_adds_opens_and_removes(store):
    await _spec_cell(store, items.CELL)
    held = nuspace.Cell.from_id("c").entity(Text)
    await _write(store, held.add({"value": "Basil"}, key="one"))
    browser = _Inputs()
    task = await _running(store, "p", "c", browser)
    opened = _state("c", items.Open).opened
    try:
        # Each item a line drawn by its kind's render_hit.
        await _until(lambda: {"value": "Basil"} in browser.shown("one", "hit", "hit"))

        # Add: a new item under a fresh key, opened. Edited through its handle, as an
        # editor does, its line follows.
        browser.notify((*browser.path("lines")[:-1], "actions"), {"event": "click"})
        made = await _settles(store, opened, lambda v: bool(v))
        assert made.startswith("i_")
        assert sorted(await store.read(held.keys())) == sorted(["one", made])
        await _write(store, held.update(made, {"value": "Thyme"}))
        await _until(lambda: {"value": "Thyme"} in browser.shown(made, "hit", "hit"))

        # Open another, then remove it.
        browser.notify((*browser.path("lines"), "one", "open"), {"event": "click"})
        await _settles(store, opened, lambda v: v == "one")
        browser.notify((*browser.path("lines"), "one", "delete"), {"event": "click"})
        await _settles(store, held.keys(), lambda v: v == [made])
        await _settles(store, opened, lambda v: v == "")
    finally:
        task.cancel()


async def test_items_lists_another_cells_items_by_its_path(store):
    await _spec_cell(store, items.CELL)
    await _plane(store, "q", name="pantry")
    await _write(store, _at(Text, "@q", "salt").set("Salt"))
    await _write(store, _state("c", Target).target.set({"path": "/pantry"}))
    browser = _Inputs()
    task = await _running(store, "p", "c", browser)
    try:
        await _until(lambda: {"value": "Salt"} in browser.shown("salt", "hit", "hit"))
        assert browser.shown("which", "path", "control")[-1] == "/pantry"
        # Added there, not here.
        browser.notify((*browser.path("lines")[:-1], "actions"), {"event": "click"})
        await _settles(store, nuspace.Cell.from_id("q").entity(Text).keys(), lambda v: len(v) == 2)
        assert await store.read(nuspace.Cell.from_id("c").entity(Text).keys()) == []
        # Nothing at the path: why, and no listing.
        await store.do(nuspace.cell.rename(nuspace.Cell.from_id("q"), "larder"))
        await _until(lambda: {"value": "No cell at /pantry"} in browser.shown("note"))
    finally:
        task.cancel()


async def test_item_picker_keeps_the_picked_items_address(store):
    await _spec_cell(store, item_picker.CELL)
    await _cell(store, "p", NOOP, "a", name="a")
    await _write(
        store,
        _value(Text, "a").set("Basil") >> _at(Text, "@p", "title").set("Garden"),
    )
    browser = _Inputs()
    task = await _running(store, "p", "c", browser)
    link = _state("c", item_picker.Link).address
    try:
        # Every text, node by node in id order: cell a, then plane p, then root's.
        await _until(lambda: {"value": "Garden"} in browser.shown("1", "about", "hit", "hit"))
        assert {"value": "Basil"} in browser.shown("0", "about", "hit", "hit")
        assert {"value": "Nothing picked."} in browser.shown("none")
        # Each with the path of the cell holding it.
        path = await store.read(nuspace.web.path("a"))
        assert {"value": path} in browser.shown("0", "about", "where", "0")
        await _listening()

        browser.notify((*browser.path("rows"), "1", "pick"), {"event": "click"})
        picked = await _settles(store, link, lambda v: bool(v))
        assert picked == {"kind": kind_name(Text), "node": "p", "key": "title"}
        await _until(lambda: {"value": "Garden"} in browser.shown("picked", "hit", "hit"))

        # A text written anywhere lists again.
        await _write(store, _at(Text, "/", "readme").set("Mint"))
        await _until(lambda: {"value": "Mint"} in browser.shown("2", "about", "hit", "hit"))
        assert {"value": "/"} in browser.shown("2", "about", "where", "0")

        browser.notify((*browser.path("none")[:-1], "picked", "unpick"), {"event": "click"})
        await _settles(store, link.exists(), lambda v: not v)
    finally:
        task.cancel()


# --- examples ------------------------------------------------------------------------


async def _example(store, kind: object, first: tuple[str, ...]) -> tuple[_Inputs, asyncio.Task]:
    await _spec_cell(store, kind.CELL)
    browser = _Inputs()
    task = await _running(store, "p", "c", browser)
    await _until(lambda: browser.shown(*first))
    return browser, task


async def test_password_draws_again_when_an_option_changes(store):
    browser, task = await _example(store, password, ("charset", "symbols"))
    try:
        first = browser.shown("password")[-1]
        assert len(first) == 20
        assert await store.read(_state("c", password.Pass).password) == first
        browser.type("length", value=12)
        await _until(lambda: len(browser.shown("password")[-1]) == 12)
        browser.type("digits", value=False)
        browser.type("symbols", value=False)
        browser.type("upper", value=False)
        await _until(lambda: browser.shown("password")[-1].isalpha())
        # Generate draws a new one with the same options.
        last = browser.shown("password")[-1]
        # Never written, so no frame names it: its address is its sibling's.
        browser.notify((*browser.path("password")[:-1], "generate"), {"event": "click"})
        await _until(lambda: browser.shown("password")[-1] != last)
        assert browser.shown("password")[-1].islower()
    finally:
        task.cancel()


async def test_converter_follows_either_side(store):
    browser, task = await _example(store, converter, ("right", "amount"))
    try:
        # 1 m on the left, in km on the right.
        assert browser.shown("left", "amount")[-1] == 1.0
        assert browser.shown("right", "amount")[-1] == 0.001
        browser.type("right", "amount", value=2)
        await _until(lambda: browser.shown("left", "amount")[-1] == 2000.0)

        # Temperature: 100 °C is 212 °F, and back.
        browser.type("kind", value="Temperature")
        await _until(lambda: browser.shown("right", "unit")[-1] == "°F")
        browser.type("left", "amount", value=100)
        await _until(lambda: browser.shown("right", "amount")[-1] == 212.0)
        browser.type("right", "amount", value=32)
        await _until(lambda: browser.shown("left", "amount")[-1] == 0.0)
        assert await store.read(_state("c", converter.Convert).kind) == "Temperature"

        # Mass, then back: a select echoing a unit of the old kind is ignored.
        browser.type("kind", value="Mass")
        await _until(lambda: browser.shown("right", "unit")[-1] == "g")
        browser.type("kind", value="Temperature")
        browser.type("right", "unit", value="g")
        await _until(lambda: browser.shown("right", "unit")[-1] == "°F")
        browser.type("left", "amount", value=100)
        await _until(lambda: browser.shown("right", "amount")[-1] == 212.0)
        assert await store.read(_state("c", converter.Convert).right) == "°F"
    finally:
        task.cancel()


async def test_ticker_counts_in_its_own_state(store):
    await _spec_cell(store, ticker.CELL)
    browser = _Browser()
    task = await _running(store, "p", "c", browser)
    try:
        await _settles(store, _state("c", ticker.Tick).n, lambda v: v == 1)
        await _until(lambda: any(f.payload == {"value": "1"} for f in browser.frames))
    finally:
        task.cancel()


async def test_plane_makes_one_plane_under_its_own_and_links_it(store):
    await _spec_cell(store, plane.CELL)
    browser = _Browser()
    task = await _running(store, "p", "c", browser)
    try:
        made = await _settles(store, _state("c", plane.Made).plane.fallback(""), lambda v: v != "")
        assert await store.read(parent_of(made)) == "p"
        # An empty plane passes no name: named by its id.
        assert await store.read(nuspace.cell.title(nuspace.Cell.from_id(made))) == made
        await _until(
            lambda: any(
                f.ref[-1] == "plane" and isinstance(f.payload, dict) for f in browser.frames
            )
        )
        assert browser.last("plane")["href"] == f"/c/@{made}"
        # Renamed, the link follows.
        await store.do(nuspace.cell.rename(nuspace.Cell.from_id(made), "Basil"))
        await _until(lambda: browser.last("plane").get("title") == "Basil")
    finally:
        task.cancel()

    # Run again, it keeps the plane it made.
    task = await _running(store, "p", "c", _Browser())
    try:
        await asyncio.sleep(0.2)
        children = await store.read(nuspace.plane.children("p"))
        kids = [k for k in children if await store.read(Space.nodes[k].kind) == "plane"]
        assert kids == [made]
    finally:
        task.cancel()
