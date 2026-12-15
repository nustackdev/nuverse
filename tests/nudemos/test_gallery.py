"""nudemos ``planes``: the gallery's class lines, its installs, and what the presets do of their own on a tab.

The presets run as plane ``p``'s prog on a fake tab (``_support.plane``):
what they paint and ask is the frames the tab kept, what the browser sends
is a notify fired by hand.
"""

from __future__ import annotations

import asyncio
import zlib

import pytest
from _support import fixed
from _support.plane import SRC, Tab, do, running, started, until

import nu
import nuspace
from nudemos import chat, planes
from nudemos.planes import cells, kit, presets
from nuspace.kernel.here import inside
from nuspace.shapes import ROOT, Space
from nuspace.web.refs.plane.viewport import SCROLL_TO
from nuspace.web.refs.shell import Shell
from nuspace.web.tab.rooting import CellRoot
from nustd.ui.core.session import Session
from nuverse.plane import DocPlane, arrangement, membership, viewport
from nuverse.plane.arrangement import LayoutState


#: Long enough for a pass in flight to land.
QUIET = 0.3

#: Each source the gallery's own planes seed, once.
SOURCES = list(dict.fromkeys(c.source for spec in planes.GALLERY[1:] for c in spec.install.cells))


async def _plane(store, n: int, src: str = SRC, prefix: str = "x") -> list[str]:
    """Plane ``p`` with ``n`` cells named ``<prefix>0001 ..``, and a started run of it: the run, the cells."""
    await do(store, fixed.plane(ROOT, SRC, id="p", name="p"))
    ids = [f"c{i}" for i in range(n)]
    adds = [fixed.cell("p", src, id=c, name=kit.numbered(prefix, i + 1)) for i, c in enumerate(ids)]
    await do(store, nu.Sequential(*adds))
    return [await started(store), *ids]


def test_the_gallery_nests_its_planes_each_on_its_class_line():
    made = planes.PLANE.install
    assert made.prog == DocPlane.SOURCE
    assert [c.name for c in made.cells] == ["intro"]
    assert made.planes == planes.GALLERY
    assert made.planes[0] is chat.PLANE
    lines = [p.install.prog for p in made.planes[1:]]
    want = [
        presets.Document,
        presets.Kanban,
        presets.Board,
        presets.Notebook,
        presets.LogTail,
        presets.Feed,
        presets.Slides,
        presets.Article,
    ]
    assert lines == [p.SOURCE for p in want]
    # The variations the gallery shows, by class attr and by mixin.
    assert issubclass(presets.Board, viewport.Screen)
    assert (presets.Board.width, presets.Board.frame) == ("board", "bare")
    assert presets.LogTail.lazy and presets.LogTail.follows() and presets.LogTail.virtualizes()
    assert presets.Feed.newest_first and not presets.Feed.follows()
    assert not issubclass(presets.LogTail, membership.Add)
    assert issubclass(presets.Slides, viewport.Scroll)
    assert (presets.Slides.frame, presets.Slides.gutter) == ("bare", False)
    assert not issubclass(presets.Article, membership.Membership)
    assert presets.Article.arrangement_enabled is False
    for line in want:
        assert isinstance(line.build(), nu.Nu)


@pytest.mark.parametrize("source", SOURCES, ids=lambda s: f"{zlib.crc32(s.encode()):08x}")
async def test_each_gallery_cell_loads_and_validates(store, source):
    await do(store, fixed.plane(ROOT, SRC, id="p") >> fixed.cell("p", source, id="c"))
    term = await store.read(Space.nodes["c"].prog.construct(scope={"plane": "p", "cell": "c"}))
    assert isinstance(term, nu.Nu)
    nu.validate(nu.compile(term))


@pytest.mark.parametrize(
    ("source", "name", "ref", "want"),
    [
        (cells.LINE, "l0023", "line", "ERROR"),
        (cells.POST, "p0003", "text", "post 3"),
        (cells.CARD, "k03", "text", "Retry the webhook"),
        (cells.SLIDE, "s02", "text", "Arrangement"),
        (cells.BY_DAY, "by_day", "busiest", "Busiest day: Sat"),
        (cells.TOTALS, "totals", "average", "$31"),
    ],
    ids=["line", "post", "card", "slide", "by_day", "totals"],
)
async def test_a_gallery_cell_draws_what_it_computes_or_its_name_keys(
    store, source, name, ref, want
):
    await do(store, fixed.plane(ROOT, SRC, id="p") >> fixed.cell("p", source, id="c", name=name))
    rooted = CellRoot(Shell.shell, "slot", "r", "c")
    built = Space.nodes["c"].prog.construct(scope={"plane": "p", "cell": "c"}).transform(rooted)
    term = inside(await store.read(built), cell=nuspace.Cell.from_entry(["root", "p", "c"]))
    tab = Tab()
    task = asyncio.create_task(nu.arun(term, store.ctx.bind(Session, tab)))
    try:
        await until(lambda: any(want in str(f.payload) for f in tab.frames if f.ref[-1] == ref))
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@pytest.mark.parametrize("spec", [planes.DOCUMENT, planes.KANBAN], ids=lambda s: s.name)
async def test_the_document_and_the_kanban_start_from_their_rows_by_id(store, spec):
    p = await store.installed(spec)
    ids = await store.read(Space.indexes.by_name[p].ids.extract())
    rows = await store.read(nuspace.Cell.from_id(p).state(LayoutState).layout)
    assert rows == arrangement.named([dict(r) for r in spec.install.rows], ids)
    assert all(c in ids.values() for c in arrangement.held(rows))


async def test_slides_turn_on_each_ask_from_the_slide_the_scroll_says_is_in_view(store):
    run, *ids = await _plane(store, 4)
    tab = Tab()
    deck = nuspace.Cell.from_id("p").state(kit.Deck)

    async def ask(step: int) -> None:
        await do(store, deck.step.set(step) >> deck.asks.set(deck.asks.fallback(0) + 1))

    def scrolled() -> list[str]:
        return [f.payload["cell"] for f in tab.frames if f.op == SCROLL_TO]

    async with running(store, run, presets.Slides.build(), tab):
        await tab.heard("viewport.scrolled")
        await asyncio.sleep(QUIET)
        await ask(1)
        await until(lambda: scrolled() == [ids[1]])
        # The person scrolls to the third slide: 4 slides of 100 in a view of 100.
        tab.event("left", "viewport.scrolled", top=200, height=100, max=300)
        await asyncio.sleep(QUIET)
        await ask(1)
        await until(lambda: len(scrolled()) == 2)
        await ask(1)
        await until(lambda: len(scrolled()) == 3)
        await ask(-1)
        await until(lambda: len(scrolled()) == 4)
    assert scrolled() == [ids[1], ids[3], ids[3], ids[2]]


class _Fast(presets.LogTail):
    """A log that adds a line every 50 ms from line 3, and stops at 5."""

    seeded = 2
    cap = 5
    every = 0.05


class _FastFeed(presets.Feed):
    """A feed that adds a post every 50 ms at the top from post 3, and stops at 4."""

    seeded = 2
    cap = 4
    every = 0.05
    window = 3


async def test_the_log_appends_a_line_a_tick_up_to_its_cap_and_follows_it(store):
    run, *ids = await _plane(store, 2, cells.LINE, "l")
    tab = Tab()
    async with running(store, run, _Fast.build(), tab):
        await until(lambda: len(tab.ids() or []) == 5)
    names = await store.read(nuspace.plane.children("p").iter().to_list())
    titles = [await store.read(nuspace.cell.title(nuspace.Cell.from_id(c))) for c in names]
    assert titles == ["l0001", "l0002", "l0003", "l0004", "l0005"]
    assert tab.ids()[:2] == ids
    assert tab.follows() == [{"mode": "bottom"}]


async def test_the_feed_puts_new_posts_at_the_top_and_keeps_what_it_holds(store):
    run, *ids = await _plane(store, 2, cells.POST, "p")
    tab = Tab()
    async with running(store, run, _FastFeed.build(), tab):
        await until(lambda: len(tab.ids() or []) == 4)
    names = await store.read(nuspace.plane.children("p").iter().to_list())
    titles = [await store.read(nuspace.cell.title(nuspace.Cell.from_id(c))) for c in names]
    # Core order newest first, the window grown past its size to hold them all.
    assert titles == ["p0004", "p0003", "p0001", "p0002"]
    assert tab.ids() == names
    assert tab.ids()[2:] == ids


def test_a_log_line_and_a_post_are_made_from_their_number_alone():
    assert kit.log_line(46) == kit.log_line(46)
    assert "ERROR" in kit.log_line(23)
    assert "WARN" in kit.log_line(7)
    assert kit.log_line(1).startswith("09:00:01 INFO")
    assert kit.post(3).startswith("**") and "post 3" in kit.post(3)
