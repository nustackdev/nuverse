"""nudemos memes: every plane's cells, run against a store the sync has written. Offline.

The root's state is seeded the way the job writes it, a :class:`~.book.Book`
flush over the fixture blocks, and each cell runs as the kernel runs it, in
a session whose browser keeps what it is sent.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

import nu
import nuspace
import nuspace.kernel.here
import nuspace.web
import nustd.http
import nustd.ui
from nudemos.memes import PLANE, cells, control
from nudemos.memes.book import Book
from nudemos.memes.chain import decode_block
from nudemos.memes.job import written
from nudemos.memes.state import OVERVIEW, TOKEN, made_at, memes_at, overview_of, root_of
from nuspace import Space
from nuspace.web.refs.shell import Shell
from nuspace.web.tab.rooting import CellRoot
from nustd.ui.core import Frame, WsSession
from nustd.ui.core.session import Session
from nuverse.progs import parallel


if TYPE_CHECKING:
    from nuspace.specs import PlaneSpec


FIXTURES = Path(__file__).parent / "fixtures" / "memes"
BLOCKS = {
    456413524: json.loads((FIXTURES / "block_456413524.json").read_text()),
    456413622: json.loads((FIXTURES / "block_456413622_create.json").read_text()),
}
#: The coin the launch block makes.
CAP = decode_block(BLOCKS[456413622], 456413622)["events"][0]["mint"]


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    """No call leaves the test: a token page asking for its picture gets refused."""

    async def refused(self, verb, path, **wire):
        raise ConnectionError(f"offline: {path}")

    monkeypatch.setattr(nustd.http.HttpFabric, "arequest", refused)


class _Browser(WsSession):
    """A session with no socket. Keeps the frames it is sent."""

    def __init__(self) -> None:
        super().__init__(ws=None)
        self.frames: list[Frame] = []

    async def send(self, frame: Frame) -> None:
        self.frames.append(frame)

    async def aread(self, path: tuple[str, ...], field: str | None = None) -> object:
        return ""

    def drawn(self, name: str) -> list:
        return [f.payload for f in self.frames if f.ref and f.ref[-1] == name]

    def tile(self, name: str) -> list:
        """Every payload sent to the stat in tile ``name`` (the card's body, ``<name>/0``)."""
        return [
            f.payload for f in self.frames if f.ref and tuple(map(str, f.ref[-2:])) == (name, "0")
        ]


def _small(spec: PlaneSpec) -> PlaneSpec:
    """``spec`` with two launch cards, not twelve: the same cells, a smaller program to check."""
    cells = tuple(
        c._replace(source=c.source.replace("\nN = 12\n", "\nN = 2\n")) for c in spec.install.cells
    )
    planes = tuple(map(_small, spec.install.planes))
    return dataclasses.replace(
        spec, install=dataclasses.replace(spec.install, cells=cells, planes=planes)
    )


#: The memes tree as the tests make it: :func:`_small`, so a run stays quick.
SMALL = _small(PLANE)


async def _seed(store) -> str:
    """The memes root and its children, and the state a sync over the fixtures writes. The root's id."""
    m = await store.installed(SMALL)
    book = Book(clock=lambda: 1791888300.0)
    book.tip, book.tip_at, book.epoch = 456413700, book.clock(), 0
    for slot, block in BLOCKS.items():
        book.cursor = slot
        book.on_reply({"what": "block", "slot": slot, "sent": book.clock()}, {"result": block})
    await store.run(nuspace.atomic(written(memes_at(m), book.flush())))
    return m


async def _cells(store, plane: str) -> dict:
    """``{name: id}`` of a plane's live entries: its cells by the names its spec gave them."""
    return await store.read(Space.indexes.by_name[plane].ids.extract())


async def _kids(store, plane: str) -> list[str]:
    """A plane's live child planes, in order."""
    kids = nuspace.plane.children(plane).iter()
    return await store.read(kids.filter(lambda n: Space.nodes[nu.Str(n)].kind == "plane").to_list())


async def _drive(store, plane: str, cell: str, quiet: float = 0.25, most: float = 8.0) -> _Browser:
    """Run the cell as the kernel would till it draws and goes quiet, then cancel it. Raises what it raised."""
    browser = _Browser()
    rewrite = CellRoot(Shell.viewer, "pane", cell)
    load = Space.nodes[cell].prog.construct(scope={"plane": plane, "cell": cell}).transform(rewrite)
    term = nuspace.kernel.here.inside(
        await store.run(nuspace.atomic(load)), cell=nuspace.Cell.from_entry(["root", plane, cell])
    )
    task = asyncio.create_task(nu.arun(term, store.ctx.bind(Session, browser)))
    loop = asyncio.get_running_loop()
    deadline, seen, still = loop.time() + most, -1, loop.time()
    while loop.time() < deadline and not task.done():
        await asyncio.sleep(0.02)
        if len(browser.frames) != seen:
            seen, still = len(browser.frames), loop.time()
        elif seen > 0 and loop.time() - still >= quiet:
            break
    if task.done():
        task.result()  # a cell that ended raised, or drew once and parked: either way, say so
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    return browser


async def test_every_cell_runs_and_draws(store):
    # One seed for every plane: making the memes tree is most of a test's time.
    m = await _seed(store)
    kids = await _kids(store, m)
    planes = [(SMALL, m), *zip(SMALL.install.planes, kids, strict=True)]
    # Every plane finds its root: the root itself, and those its spec hangs under it.
    for _, plane in planes:
        assert await store.read(root_of(plane)) == m
    runs = []
    for spec, plane in planes:
        ids = await _cells(store, plane)
        runs += [
            (f"{spec.name}.{c.name}", _drive(store, plane, ids[c.name])) for c in spec.install.cells
        ]
    drawn = dict(
        zip([n for n, _ in runs], await asyncio.gather(*(r for _, r in runs)), strict=True)
    )
    for name, browser in drawn.items():
        assert browser.frames, f"{name} drew nothing"

    # The bar offers Start while nothing runs, with no notice.
    bar = drawn["memes.sync"]
    assert bar.drawn("pill")[0]["label"] in ("idle", "down")
    assert bar.drawn("toggle")[-1]["label"] == "Start"
    assert bar.drawn("notice")[-1] == {"value": ""}

    # The tokens table lists the launch first: only coins whose launch the sync saw have a date.
    tokens = drawn["memes_overview.tokens"]
    rows = [p["rows"] for p in tokens.drawn("table") if isinstance(p, dict) and "rows" in p][-1]
    assert [(r["mint"], r["token"], r["curve"]) for r in rows] == [(CAP, "cap", rows[0]["curve"])]
    assert rows[0]["age"] is not None

    # Coins' own images are off until the Sync plane's switch is on.
    settings = drawn["memes_sync.settings"]
    assert settings.drawn("show")[-1] is False


async def test_opening_a_token_makes_its_page_once_under_the_overview(store):
    m = await _seed(store)
    history = nustd.ui.HistoryRef("history")
    session = store.ctx.bind(Session, _Browser())
    await nu.arun(control.open_token(m, CAP, history), session)
    page = await store.read(made_at(m).token_planes[CAP])
    overview = await store.read(overview_of(m))
    assert await store.read(Space.nodes[overview].spec) == OVERVIEW
    assert await store.read(nuspace.utils.tree.parent_of(page)) == overview
    assert await store.read(Space.nodes[page].spec) == TOKEN
    assert await store.read(Space.nodes[page].meta.extract()) == {"mint": CAP}
    assert await store.read(nuspace.cell.title(nuspace.Cell.from_id(page))) == "cap"
    assert await store.read(Space.nodes[page].icon) == "lucide:coins"
    assert await store.read(nuspace.web.Web.views[page].width) == "board"
    assert await store.read(root_of(page)) == m
    await nu.arun(control.open_token(m, CAP, history), session)
    assert await _kids(store, overview) == [page]


async def test_a_block_makes_a_token_page_without_opening_it(store):
    m = await _seed(store)
    await nu.arun(control.make_token(m, CAP, name="CAP"), store.ctx.bind(Session, _Browser()))
    page = await store.read(made_at(m).token_planes[CAP])
    overview = await store.read(overview_of(m))
    assert await store.read(nuspace.utils.tree.parent_of(page)) == overview
    assert await store.read(Space.nodes[page].spec) == TOKEN
    assert await store.read(nuspace.cell.title(nuspace.Cell.from_id(page))) == "CAP"
    assert await store.read(root_of(page)) == m
    await nu.arun(control.make_token(m, CAP, name="CAP"), store.ctx.bind(Session, _Browser()))
    assert await _kids(store, overview) == [page]


async def test_a_token_page_shows_its_token(store):
    m = await _seed(store)
    history = nustd.ui.HistoryRef("history")
    await nu.arun(control.open_token(m, CAP, history), store.ctx.bind(Session, _Browser()))
    page = await store.read(made_at(m).token_planes[CAP])
    ids = await _cells(store, page)
    head, numbers, trades = await asyncio.gather(
        *(_drive(store, page, ids[name]) for name in ("head", "numbers", "trades"))
    )
    assert head.drawn("title")[-1]["label"] == "dog wif cap"
    assert head.drawn("face")[0]["src"].startswith("data:image/svg+xml")
    assert await store.read(nuspace.cell.title(nuspace.Cell.from_id(page))) == "cap"
    assert numbers.tile("mc")[-1]["value"].endswith(" SOL")
    rows = [p["rows"] for p in trades.drawn("table") if isinstance(p, dict) and "rows" in p][-1]
    assert [r["side"] for r in rows] == [{"label": "buy", "variant": "ok"}]


def test_the_planes_hang_as_the_docs_say():
    assert [c.name for c in PLANE.install.planes] == [
        "memes_overview",
        "memes_monitor",
        "memes_sync",
    ]
    assert [c.name for c in PLANE.install.cells] == ["intro", "sync", "tiles", "pulse", "launches"]
    assert all(
        {c.name: c.source for c in p.install.cells}["sync"] == cells.BAR
        for p in PLANE.install.planes
    )
    assert PLANE.group == "Demos" and PLANE.install.prog == parallel.serve.async_.SOURCE
    assert "\nN = 2\n" in {c.name: c.source for c in SMALL.install.cells}["launches"]
