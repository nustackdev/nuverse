"""nudemos: found through the entry point, its Planes made from their specs, and their cells run on a real store."""

from __future__ import annotations

import asyncio
import subprocess
import sys
import zlib
from typing import TYPE_CHECKING

import pytest
from _support import fixed

import nu
import nu.meta
import nuspace
import nustd.kv
from nudemos import (
    bases,
    counter,
    data,
    design,
    knowledge,
    lists,
    movies,
    ops,
    recipes,
    research,
    sampled,
    tour,
)
from nuspace import Space
from nuspace.kernel.here import inside
from nuspace.shapes import CELL
from nuspace.shapes import PLANE as PLANE_KIND
from nuspace.web.refs.shell import Shell
from nuspace.web.tab.rooting import CellRoot
from nustd.ui.core import Frame, WsSession
from nustd.ui.core.session import Session
from nuverse.plane import BoardPlane, DocPlane, ListPlane, viewport
from nuverse.plane.executors import web
from nuverse.progs import parallel


if TYPE_CHECKING:
    from collections.abc import Callable

    from nuspace.specs import PlaneSpec
    from nuverse.installs import Cell


DEMOS = [counter, sampled]
MOVIES = [movies]
SPECS = [tour.PLANE, *(m.PLANE for m in (*DEMOS, *MOVIES))]
#: Each source once: specs that share a cell source share its test id.
SOURCES = list(dict.fromkeys(c.source for spec in SPECS for c in spec.install.cells))


def _every_cell(spec: PlaneSpec) -> list[Cell]:
    """Every cell a spec and its child planes seed: a demo held once, through its inner install."""
    made = spec.install.inner if isinstance(spec.install, bases.Once) else spec.install
    return [*made.cells, *(c for child in made.planes for c in _every_cell(child))]


#: The demos held once per space, and every cell the bigger demos' roots seed, each source once:
#: built as the kernel builds them.
KEYED = [ops, research, data]
KEYED_SOURCES = list(
    dict.fromkeys(
        c.source for m in (*KEYED, recipes, design, knowledge) for c in _every_cell(m.PLANE)
    )
)


class _Counter(nu.Shape):
    """The counter cell's state, as its source declares it."""

    value = nustd.kv.IntRef.slot()


class _Series(nu.Shape):
    """The sampled plane's state, as its cells declare it."""

    cursor = nustd.kv.IntRef.slot()


class _Browser(WsSession):
    """A session with no socket. Keeps the frames it is sent, answers reads from ``values``."""

    def __init__(self, values: dict | None = None) -> None:
        super().__init__(ws=None)
        self.frames: list[Frame] = []
        self.values = values or {}

    async def send(self, frame: Frame) -> None:
        self.frames.append(frame)

    async def aread(self, path: tuple[str, ...], field: str | None = None) -> object:
        return self.values[path[-1]]

    def drawn(self, name: str) -> list:
        """Every payload sent to the ref ``name``, in order."""
        return [f.payload for f in self.frames if f.ref[-1] == name]


async def _until(check: Callable[[], bool], timeout: float = 5.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while not check():
        assert asyncio.get_running_loop().time() < deadline, "timed out"
        await asyncio.sleep(0.02)


async def _cells(store, plane: str) -> dict:
    """``{cell name: cell id}`` of a plane made from a spec: its live cells, named by the spec."""
    named = await store.read(Space.indexes.by_name[plane].ids.extract())
    return {n: c for n, c in named.items() if await store.read(Space.nodes[c].kind) == CELL}


def _planes(p: str) -> nu.Nu:
    """A plane's live child planes, in order: a read."""
    kids = nuspace.plane.children(p).iter()
    return kids.filter(lambda n: Space.nodes[nu.Str(n)].kind == PLANE_KIND).to_list()


def _cell_ids(p: str) -> nu.Nu:
    """A plane's live cells, in order: a read."""
    kids = nuspace.plane.children(p).iter()
    return kids.filter(lambda n: Space.nodes[nu.Str(n)].kind == CELL).to_list()


async def _load(store, plane: str, cell: str) -> nu.Nu:
    """The cell's program, loaded as the kernel loads it, its ui under the cell's node in a slot."""
    rewrite = CellRoot(Shell.shell, "slot", "r", cell)
    load = Space.nodes[cell].prog.construct(scope={"plane": plane, "cell": cell}).transform(rewrite)
    return await store.read(load)


async def _run(store, plane: str, cell: str, browser: _Browser) -> asyncio.Task:
    """The cell's program run as the kernel runs it, inside its ``Here`` frame."""
    term = inside(
        await _load(store, plane, cell), cell=nuspace.Cell.from_entry(["root", plane, cell])
    )
    return asyncio.create_task(nu.arun(term, store.ctx.bind(Session, browser)))


async def _stop(*tasks: asyncio.Task) -> None:
    for task in tasks:
        task.cancel()
    results = await asyncio.gather(*tasks, return_exceptions=True)
    assert all(isinstance(r, asyncio.CancelledError) for r in results), results


# --- the specs -------------------------------------------------------------------------------


def test_discovery_finds_the_tour_and_the_demos():
    from nuspace.specs import discover

    ext = discover()["nudemos"]
    assert [p.name for p in ext.planes] == [
        "nudemos.tour",
        "nudemos.counter",
        "nudemos.chat",
        "nudemos.lists",
        "nudemos.planes",
        "nudemos.sampled",
        "nudemos.movies",
        "nudemos.mnist",
        "nudemos.memes",
        "nudemos.knowledge",
        "nudemos.research",
        "nudemos.design",
        "nudemos.data",
        "nudemos.ops",
        "nudemos.recipes",
    ]


def test_the_extension_loads_without_its_extras():
    # Each demo's heavy libraries are extras: the extension, every spec and its
    # key, loads without them, so a bare install still lists every demo.
    blocked = ("numpy", "nulog", "torch", "torchvision", "PIL")
    script = (
        "import sys\n"
        f"for name in {blocked!r}:\n"
        "    sys.modules[name] = None\n"
        "import nudemos\n"
        "print(len(nudemos.extension().planes))\n"
    )
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-c", script], capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "15"


@pytest.mark.parametrize("spec", SPECS, ids=lambda s: s.name)
def test_each_spec_is_a_demo(spec: PlaneSpec):
    assert spec.group == "Demos"
    assert spec.icon
    assert spec.description
    assert spec.install.prog in (DocPlane.SOURCE, BoardPlane.SOURCE)
    assert spec.install.web
    # The preset keeps the props: the install leaves State unset.
    names = [c.name for c in spec.install.cells]
    assert names
    assert len(set(names)) == len(names)


def test_the_tour_nests_the_demos():
    assert tour.PLANE.install.planes == tuple(m.PLANE for m in DEMOS)
    assert all(not m.PLANE.install.planes for m in DEMOS)


def test_demos_meant_once_per_space_find_their_root_by_their_registered_spec():
    # No keys: the root is the newest plane made from the spec, by its registered name.
    names = [f"nudemos.{m.PLANE.name}" for m in KEYED]
    assert names == ["nudemos.ops", "nudemos.research", "nudemos.data"]
    assert all(not hasattr(m.PLANE, "key") for m in (*KEYED, *DEMOS, tour, recipes))


# --- creating them ---------------------------------------------------------------------------


@pytest.mark.parametrize("module", [*DEMOS, *MOVIES], ids=lambda m: m.PLANE.name)
async def test_each_demo_is_created_with_its_cells(store, module):
    spec = module.PLANE
    p1 = await store.installed(spec)
    row = await store.read(Space.nodes[p1].extract())
    # A repeatable plane names nothing itself: a generated name.
    assert len((await store.read(nuspace.cell.title(nuspace.Cell.from_id(p1)))).split("-")) == 3
    assert row["spec"] == f"nudemos.{spec.name}"
    assert row["prog"] == spec.install.prog
    assert row["icon"] == f"lucide:{spec.icon}"
    ids = await _cells(store, p1)
    # In the spec's order on the plane, each found by its name in the plane.
    placed = await store.read(nu.List(_cell_ids(p1))[:20])
    assert placed == [ids[c.name] for c in spec.install.cells]
    for c in spec.install.cells:
        cell = await store.read(Space.nodes[ids[c.name]].extract())
        assert await store.read(nuspace.cell.title(nuspace.Cell.from_id(ids[c.name]))) == c.name
        assert cell["prog"] == c.source
        assert await store.read(nuspace.utils.tree.parent_of(ids[c.name])) == p1
        assert cell["fabrics"] == ["ui"]


async def test_the_tour_is_created_with_the_demos_under_it(store):
    t = await store.installed(tour.PLANE)
    assert set(await _cells(store, t)) == {"intro"}
    kids = await store.read(nu.List(_planes(t))[:10])
    specs = [await store.read(Space.nodes[k].spec) for k in kids]
    assert specs == ["nudemos.counter", "nudemos.sampled"]
    for kid, module in zip(kids, DEMOS, strict=True):
        assert await store.read(nuspace.utils.tree.parent_of(kid)) == t
        assert set(await _cells(store, kid)) == {c.name for c in module.PLANE.install.cells}


async def test_a_demo_held_once_is_found_as_the_newest_of_its_spec(store):
    # No key: the root cells read is the newest plane recording the spec.
    o1 = await store.installed(ops.PLANE)
    assert await store.read(bases.newest("nudemos.ops")) == o1
    await store.do(fixed.plane("root", parallel.serve.async_.SOURCE, id="o2", spec="nudemos.ops"))
    assert await store.read(bases.newest("nudemos.ops")) == "o2"


@pytest.mark.parametrize("source", SOURCES, ids=lambda s: f"{zlib.crc32(s.encode()):08x}")
async def test_each_cell_loads_through_the_session_rewrite(store, source):
    await store.do(
        fixed.plane("root", parallel.serve.async_.SOURCE, id="p") >> fixed.cell("p", source, id="c")
    )
    term = await _load(store, "p", "c")
    assert isinstance(term, nu.Nu)
    nu.validate(nu.compile(term))


@pytest.mark.parametrize("source", KEYED_SOURCES, ids=lambda s: f"{zlib.crc32(s.encode()):08x}")
def test_each_root_cell_of_the_bigger_demos_builds(source):
    brace = nu.meta.PyBrace()
    term = brace.construct(source, scope={"plane": "p", "cell": "c"})
    assert isinstance(term, nu.Nu), term
    nu.validate(nu.compile(term))


# --- running them ----------------------------------------------------------------------------


async def test_the_counter_ticks_once_a_second_however_many_tabs(store):
    p = await store.installed(counter.PLANE)
    cid = (await _cells(store, p))["count"]
    one, two = _Browser(), _Browser()
    tabs = [await _run(store, p, cid, one), await _run(store, p, cid, two)]
    try:
        await asyncio.sleep(3.3)
    finally:
        await _stop(*tabs)
    count = await store.read(nuspace.Cell.from_id(cid).state(_Counter).value)
    assert 2 <= count <= 4
    # Both tabs follow the one count, whichever ticked.
    for tab in (one, two):
        shown = [p["value"] for p in tab.drawn("count") if "value" in p]
        assert shown[-1] == str(count)


async def test_the_counter_carries_on_from_its_state(store):
    p = await store.installed(counter.PLANE)
    cid = (await _cells(store, p))["count"]
    await store.do(nuspace.Cell.from_id(cid).state(_Counter).value.set(41))
    tab = _Browser()
    task = await _run(store, p, cid, tab)
    try:
        await _until(lambda: any(p.get("value") == "42" for p in tab.drawn("count")))
    finally:
        await _stop(task)


async def test_sampled_feeds_in_batches_and_charts_a_sample(store):
    p = await store.installed(sampled.PLANE)
    ids = await _cells(store, p)
    feed, chart = _Browser(), _Browser()
    tasks = [await _run(store, p, ids["feed"], feed), await _run(store, p, ids["chart"], chart)]
    try:
        await _until(lambda: len(chart.drawn("chart")) >= 2)
        cursor = await store.read(nuspace.Cell.from_id(p).state(_Series).cursor)
    finally:
        await _stop(*tasks)
    assert cursor > 0
    assert cursor % 25 == 0
    *_, drawn = chart.drawn("chart")
    (series,) = drawn["series"]
    points = series["data"]
    keys = [x for x, _ in points]
    assert 0 < len(keys) <= 200
    assert keys == sorted(keys)
    assert all(-11.0 <= y <= 11.0 for _, y in points)


# --- lists ------------------------------------------------------------------------------------


def test_the_lazy_list_loads_from_its_end_and_mounts_every_cell_it_loads():
    line = lists.LazyList
    assert issubclass(line, ListPlane)
    assert line.loads_lazily()
    assert line.follows()
    assert line.starts_newest()
    assert not line.virtualizes()
    assert line.executor == web.lazy_list()


def test_the_virtual_list_ships_every_cell_and_mounts_only_those_in_view():
    line = lists.VirtualList
    assert issubclass(line, ListPlane)
    assert issubclass(line, viewport.Virtualize)
    assert line.virtualizes()
    assert not line.loads_lazily()
    assert not line.follows()
    assert line.executor == ListPlane.executor


def test_the_lists_nest_a_short_a_lazy_and_a_virtual_list_under_a_doc():
    made = lists.PLANE.install
    assert made.prog == DocPlane.SOURCE
    assert [c.name for c in made.cells] == ["intro"]
    short, lazy, virtual = made.planes
    assert short.install.prog == ListPlane.SOURCE
    assert lazy.install.prog == lists.LazyList.SOURCE
    assert virtual.install.prog == lists.VirtualList.SOURCE
    for child, count in ((short, lists.SHORT), (lazy, lists.LONG), (virtual, lists.LONG)):
        cells = child.install.cells
        assert [c.name for c in cells] == [lists.cell_name(n) for n in range(1, count + 1)]
        assert {c.source for c in cells} == {lists.CELL}
        assert all("web" in c.classes for c in cells)
        assert not child.install.planes


def test_a_cell_name_is_its_number_padded_to_four():
    assert [lists.cell_name(n) for n in (1, 42, 1000)] == ["n0001", "n0042", "n1000"]


@pytest.mark.parametrize(
    ("name", "drawn"),
    [
        ("n0003", "`#3` A numbered cell."),
        ("n0001", "`#1` A numbered cell.\n\nOne line more."),
        ("n0998", "`#998` A numbered cell.\n\nOne line more.\n\nOne line more."),
    ],
)
async def test_a_list_cell_draws_its_number_from_its_name_and_n_mod_3_lines_more(
    store, name, drawn
):
    await store.do(
        fixed.plane("root", parallel.serve.async_.SOURCE, id="p")
        >> fixed.cell("p", lists.CELL, id="c", name=name)
    )
    tab = _Browser()
    task = await _run(store, "p", "c", tab)
    try:
        await _until(lambda: bool(tab.drawn("text")))
    finally:
        await _stop(task)
    assert tab.drawn("text")[-1] == drawn


# The way a demo moves the page: a HistoryRef slot in the cell's View, pushed
# a pane URL. The launches across the demos do this.
PUSHES = """\
import nu
import nu.meta
import nuspace.web as web
import nustd.ui


class View(nustd.ui.Column):
    history = nustd.ui.HistoryRef.slot()
    head = nustd.ui.HeadingRef.slot(level=4)


def out(plane):
    return View.head.set("Opening") >> View.history.push(web.href(plane + "_run", {"id": 7})) >> nu.ForeverDo(nu.Delay(3600.0))
"""


async def test_a_cell_moves_the_page_with_a_history_ref_under_itself(store):
    await store.do(
        fixed.plane("root", parallel.serve.async_.SOURCE, id="p") >> fixed.cell("p", PUSHES, id="c")
    )
    tab = _Browser()
    task = await _run(store, "p", "c", tab)
    try:
        await _until(lambda: bool(tab.drawn("history")))
    finally:
        await _stop(task)
    (frame,) = [f for f in tab.frames if f.ref[-1] == "history"]
    assert frame.payload == {"action": "push", "uri": "/c/@p_run?id=7"}
    # Rooted under the cell like any other Ref it draws, typed for the kit's History.
    assert frame.ref[-2:] == ("c", "history")
    assert frame.chain[-1][1] == "History"
