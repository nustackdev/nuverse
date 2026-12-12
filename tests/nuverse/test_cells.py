"""nuverse's Cells, loaded the way the kernel loads them and run on a real store."""

from __future__ import annotations

import asyncio
import datetime
from typing import TYPE_CHECKING

import pytest
from _support import fixed

import nu
import nuspace
import nuverse
from nuspace.kernel.here import inside
from nuspace.shapes.node import NOOP
from nuspace.utils.tree import parent_of
from nuspace.web.refs.shell import Shell
from nuspace.web.tab.rooting import CellRoot
from nustd.ui.core import OP_NOTIFY, Frame, WsSession
from nustd.ui.core.session import Session
from nuverse.cells._editing import Date, Flag, Number, Target, Text
from nuverse.cells.debugging import cell_lens, plane_lens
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
from nuverse.cells.planes import plane
from nuverse.cells.text import table, text_editor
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


def _value(shape: type, cell: str = "c") -> nu.Nu:
    """The one slot of an editor's value ``shape`` in ``cell``'s own State."""
    return getattr(nuspace.Cell.from_id(cell).state(shape), _SLOTS[shape])


#: Each editor value Shape's one slot.
_SLOTS = {Text: "text", Number: "number", Flag: "flag", Date: "date"}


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
        assert {"prog", "fabrics", "prog_version"} <= set(shown)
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
                nuspace.Cell.from_id(nu.Str(cell)).state(Text).text.set("Basil")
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
    name = _state("c", table.Sheet).rows["r2"].cells["name"]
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


async def test_table_rows_are_the_cells_own_state(store):
    """The grid's rows sit in the cell's State beside the order: no Entity of any kind."""
    await _spec_cell(store, table.CELL)
    rows = _state("c", table.Sheet).rows
    await _write(store, rows["r1"].cells["name"].set("Basil"))
    assert await store.read(nuspace.State.nodes["c"].extract()) == {
        "rows": {"r1": {"cells": {"name": "Basil"}}}
    }
    assert await store.read(nu.list(nuspace.State.entities.keys())) == []


async def test_a_row_a_program_adds_shows_last_and_leaves_the_order_alone(store):
    await _spec_cell(store, table.CELL)
    order = nu.ToList(_state("c", table.Sheet).order)
    browser = _Browser()
    task = await _running(store, "p", "c", browser)
    try:
        await _until(lambda: _painted_whole(browser))
        rows = _state("c", table.Sheet).rows
        await _write(store, rows["a0"].cells["name"].set("Mint"))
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
        # Options reach the control normalized: one value/label pair each.
        def pairs(names):
            return {"options": [{"value": n, "label": n} for n in names]}

        assert pairs(select.OPTIONS) in browser.shown("entry", "control")
        browser.type("options", "control", value=["Red", "Blue"])
        await _until(lambda: browser.shown("entry", "control")[-1] == pairs(["Red", "Blue"]))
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


# --- one item, many editors ----------------------------------------------------------


async def test_config_points_an_editor_at_another_cell_by_its_path(store):
    mine, first = await _input(store, text_input, "a")
    theirs, second = await _input(store, text_input, "b")
    try:
        # Its Config shows where its value is: blank, this cell.
        assert theirs.shown("path", "control")[-1] == ""
        await store.do(nuspace.cell.rename(nuspace.Cell.from_id("a"), "herbs"))
        mine.type("entry", "control", value="Basil")
        await _settles(store, _value(Text, "a"), lambda v: v == "Basil")

        # Pointed at a by its path from b, b shows a's text and edits it.
        theirs.type("path", "control", value="../herbs")
        target = _state("b", Target).target
        await _settles(store, target, lambda v: v == {"path": "../herbs", "node": "a"})
        await _until(lambda: theirs.shown("entry", "control")[-1] == "Basil")
        theirs.type("entry", "control", value="Thyme")
        await _settles(store, _value(Text, "a"), lambda v: v == "Thyme")
        await _until(lambda: mine.shown("entry", "control")[-1] == "Thyme")
        # b's own text was never written.
        assert await store.read(_value(Text, "b").exists()) is False

        # a renamed: b follows the id it kept, the path as it was set.
        await store.do(nuspace.cell.rename(nuspace.Cell.from_id("a"), "mint"))
        theirs.type("entry", "control", value="Sage")
        await _settles(store, _value(Text, "a"), lambda v: v == "Sage")
        assert await store.read(target) == {"path": "../herbs", "node": "a"}
    finally:
        first.cancel()
        second.cancel()


async def test_an_editor_by_a_path_no_cell_holds_says_so_until_set_again(store):
    await _spec_cell(store, text_input.CELL, "a")
    await _write(store, _value(Text, "a").set("Basil"))
    browser, task = await _input(store, text_input, "b")
    try:
        # Nothing at the path: no id kept, said on the entry, nothing written anywhere.
        browser.type("path", "control", value="../herbs")
        target = _state("b", Target).target
        await _settles(store, target, lambda v: v == {"path": "../herbs", "node": ""})
        await _until(lambda: {"error": "No cell at ../herbs"} in browser.shown("entry"))
        assert await store.read(_value(Text, "b").exists()) is False

        # a takes the path's name: still missing, nothing resolves on its own.
        await store.do(nuspace.cell.rename(nuspace.Cell.from_id("a"), "herbs"))
        await _listening()
        assert browser.shown("entry")[-1] == {"error": "No cell at ../herbs"}

        # Set again, it resolves: the error cleared, a's text edited.
        browser.type("path", "control", value="../herbs")
        await _settles(store, target, lambda v: v == {"path": "../herbs", "node": "a"})
        await _until(lambda: browser.shown("entry", "control")[-1:] == ["Basil"])
        assert browser.shown("entry")[-1] == {"error": ""}
        await _listening()
        browser.type("entry", "control", value="Thyme")
        await _settles(store, _value(Text, "a"), lambda v: v == "Thyme")
    finally:
        task.cancel()


async def test_an_editor_on_a_removed_cell_says_so_until_it_is_restored(store):
    await _spec_cell(store, text_input.CELL, "a")
    await _write(store, _value(Text, "a").set("Basil"))
    browser, task = await _input(store, text_input, "b")
    try:
        browser.type("path", "control", value="@a")
        await _settles(
            store, _state("b", Target).target, lambda v: v == {"path": "@a", "node": "a"}
        )
        await _until(lambda: browser.shown("entry", "control")[-1:] == ["Basil"])

        # a removed while b runs: said on the entry, b still running.
        await store.do(nuspace.cell.remove(nuspace.Cell.from_id("a")))
        await _until(lambda: browser.shown("entry")[-1:] == [{"error": "No cell at @a"}])
        assert not task.done()

        # a restored: its text again, edited from b.
        await store.do(nuspace.cell.restore(nuspace.Cell.from_id("a")))
        await _until(lambda: browser.shown("entry")[-1:] == [{"error": ""}])
        await _until(lambda: browser.shown("entry", "control")[-1:] == ["Basil"])
        await _listening()
        browser.type("entry", "control", value="Thyme")
        await _settles(store, _value(Text, "a"), lambda v: v == "Thyme")
    finally:
        task.cancel()


async def test_an_editor_started_on_a_removed_cell_says_so(store):
    await _spec_cell(store, number_input.CELL)
    await _cell(store, "p", NOOP, "x")
    await store.do(nuspace.cell.remove(nuspace.Cell.from_id("x")))
    # A program pointed it by id alone: the id says where.
    await _write(store, _state("c", Target).target.set({"node": "x"}))
    browser = _Inputs()
    task = await _running(store, "p", "c", browser)
    try:
        await _until(lambda: {"error": "No cell at @x"} in browser.shown("entry"))
        assert not task.done()
    finally:
        task.cancel()


async def test_a_blank_path_points_an_editor_back_at_its_own_cell(store):
    await _spec_cell(store, number_input.CELL, "x")
    browser, task = await _input(store, number_input)
    try:
        browser.type("path", "control", value="@x")
        target = _state("c", Target).target
        await _settles(store, target, lambda v: v == {"path": "@x", "node": "x"})
        browser.type("path", "control", value="  ")
        await _settles(store, target, lambda v: v == {"path": "", "node": ""})
        await _listening()
        browser.type("entry", "control", value=5)
        await _settles(store, _value(Number), lambda v: v == 5.0)
        assert await store.read(_value(Number, "x").exists()) is False
    finally:
        task.cancel()


@pytest.mark.parametrize("node", ["p", "x"])
async def test_a_program_points_an_editor_at_any_node_by_id(store, node):
    await _spec_cell(store, number_input.CELL)
    await _cell(store, "p", NOOP, "x")
    await _write(store, _state("c", Target).target.set({"node": node}))
    browser = _Inputs()
    task = await _running(store, "p", "c", browser)
    try:
        await _until(lambda: browser.shown("entry", "control"))
        await _listening()
        browser.type("entry", "control", value=12)
        await _settles(store, _value(Number, node), lambda v: v == 12.0)
        assert await store.read(_value(Number).exists()) is False
    finally:
        task.cancel()


async def test_a_program_points_the_text_editor_at_another_cell(store):
    await _spec_cell(store, text_input.CELL, "a")
    await _write(store, _value(Text, "a").set("Basil"))
    await _spec_cell(store, text_editor.CELL)
    await _write(store, _state("c", Target).target.set({"node": "a"}))
    browser = _Inputs()
    task = await _running(store, "p", "c", browser)
    try:
        await _until(_shown(browser, "Basil"))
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
        # A new icon, the link follows.
        await store.do(nuspace.cell.set_icon(made, "emoji:🌿"))
        await _until(lambda: browser.last("plane").get("icon") == "emoji:🌿")
        # A sibling renamed draws nothing.
        drawn = len(browser.frames)
        await store.do(fixed.cell("p", "x", id="sib", name="sib", fabrics=[]))
        await store.do(nuspace.cell.rename(nuspace.Cell.from_id("sib"), "sib2"))
        await asyncio.sleep(0.3)
        assert not [f for f in browser.frames[drawn:] if f.ref[-1] == "plane"]
        # Moved to another plane and renamed there, the link follows.
        await _plane(store, "elsewhere")
        await store.do(nuspace.cell.transfer(nuspace.Cell.from_id(made), "elsewhere"))
        await store.do(nuspace.cell.rename(nuspace.Cell.from_id(made), "Thyme"))
        await _until(lambda: browser.last("plane").get("title") == "Thyme")
        await store.do(nuspace.cell.transfer(nuspace.Cell.from_id(made), "p"))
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
