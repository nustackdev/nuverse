"""``nuverse.plane.arrangement.List``: every cell, or with ``lazy`` a window that grows at its edges.

Each line runs as plane ``p``'s prog inside a run of ``p``, on a store,
with a fake tab bound as the Session: what the List ships is the ops the
tab kept, applied as the browser applies them; what the browser asks
(``arrangement.near_edge``) is a notify fired by hand. The window's reads
and loads are also run alone, under a bound :class:`Window` store, so
every edge case is checked without a tab.
"""

from __future__ import annotations

import asyncio

import pytest
from _support import fixed
from _support.plane import SLOW, SRC, Tab, do, ran, running, started, until
from _support.plane import attempts as child_runs

import nu
import nuspace
import nustd.kv
from nuspace.kernel.here import inside
from nuspace.shapes import ROOT, Space
from nuspace.web.refs.plane import here
from nuspace.web.refs.plane.arrangement import ENABLED as ARRANGEMENT_ENABLED
from nuspace.web.refs.plane.arrangement import END, KIND, LAZY_ENABLED, NEAR_EDGE, START
from nuverse.plane import Plane, arrangement, executors, membership, viewport
from nuverse.plane.arrangement import Window, window_ids
from nuverse.plane.arrangement.list import _loaded


#: On both backends: in memory, and the space's sqlite files.
STORES = ("memory", "sqlite")

#: Long enough for a pass that should not happen to have happened.
QUIET = 0.3

#: A cell that runs until it is cancelled.
LONG = "import nu\n\n\ndef out():\n    return nu.ForeverDo(nu.Delay(1.0))\n"


# --- Lines ----------------------------------------------------------------------------------


class Every(Plane, arrangement.List):
    """Not lazy: its window and page are there and ignored."""

    window = 2
    page = 2


class Lazy(Plane, arrangement.List):
    """Lazy, from the oldest: two cells, two more per ask."""

    lazy = True
    window = 2
    page = 2


class Following(Plane, arrangement.List, viewport.Follow):
    """Lazy, from the newest: three cells, two more per ask."""

    lazy = True
    window = 3
    page = 2


class Newest(Plane, arrangement.List):
    """Lazy, newest first: two cells from the start, two older per ask at the end."""

    lazy = True
    newest_first = True
    window = 2
    page = 2


class Running(Following):
    """``Following`` whose window alone runs."""

    executor = executors.web.lazy_list()


class RunningFromTop(Lazy):
    """``Lazy`` whose window alone runs."""

    executor = executors.web.lazy_list()


@pytest.fixture
async def p(store) -> str:
    """Plane ``p``, cells ``a`` and ``b``, and a started run of it: the run's id."""
    await do(store, fixed.plane(ROOT, SRC, id="p", name="p"))
    await do(store, fixed.cell("p", SRC, id="a") >> fixed.cell("p", SRC, id="b"))
    return await started(store)


async def cells(store, n: int, src: str = SRC) -> list[str]:
    """``n`` more cells ``c0 ..`` appended to ``p``: every cell of ``p``, in order."""
    ids = [f"c{i}" for i in range(n)]
    await do(store, nu.Sequential(*(fixed.cell("p", src, id=c) for c in ids)))
    return ["a", "b", *ids]


async def attempts(store, run: str) -> dict[str, str]:
    return {c: a["attempt"] for c, a in (await child_runs(store, run)).items() if a["attempt"]}


async def _live(store, run: str, every: list[str]) -> list[str]:
    held = await store.read(Space.runs[run].live_children.extract()) or {}
    return [c for c in every if c in held]


async def until_live(store, run: str, every: list[str], want: list[str]) -> None:
    """Until the cells of ``every`` with a live attempt in ``run`` are ``want``."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + SLOW
    while await _live(store, run, every) != want:
        assert loop.time() < deadline, "timed out"
        await asyncio.sleep(0.05)


# --- The window alone -----------------------------------------------------------------------


async def windowed(
    store,
    size: int,
    *,
    tail: bool,
    first: nu.Nu | None = None,
    after: str | None = None,
    size_set: int | None = None,
) -> list[str]:
    """:func:`window_ids` read in a run of ``p``, a fresh :class:`Window` store bound, seeded, ``first`` run before."""
    got: list = []

    @nu.host(base=nu.lang.ScalarAction, mutates=frozenset({0}))
    def kept(ids):
        got.append(ids)

    steps: list[nu.Nu] = []
    if after is not None:
        steps.append(nuspace.atomic(Window.after.set(after)))
    if size_set is not None:
        steps.append(nuspace.atomic(Window.size.set(size_set)))
    if first is not None:
        steps.append(first)
    steps.append(nu.let(lambda ids: kept(ids), ids=nuspace.atomic(window_ids(size, tail=tail))))
    bound = nu.With(nustd.kv.memory_navigator(tags=(Window,)), body=nu.Sequential(*steps))
    await store.run(inside(bound, cell=nuspace.Cell.from_id("p")))
    return list(got[0])


async def window(
    store, size: int, *, tail: bool, after: str | None = None, size_set: int | None = None
) -> list[str]:
    """:func:`window_ids` as a run reads it, anchored after ``after`` and ``size_set`` long when given."""
    return await windowed(store, size, tail=tail, after=after, size_set=size_set)


async def loaded(
    store,
    line: type[arrangement.List],
    edge: str,
    *,
    after: str | None = None,
    size: int | None = None,
) -> list[str]:
    """``line``'s window after one ``near_edge`` at ``edge``, anchored after ``after`` and ``size`` long when given."""
    load = _loaded(line, nu.Dict({"edge": edge}))
    return await windowed(
        store, line.window, tail=line.starts_newest(), first=load, after=after, size_set=size
    )


async def test_the_window_reads_live_cells_at_an_end_or_from_its_anchor_on(store, p):
    every = await cells(store, 4)  # a b c0 .. c3
    await do(store, nuspace.cell.remove(nuspace.Cell.from_id("c2")))
    await do(store, fixed.plane("p", SRC, id="k", name="k"))
    live = [c for c in every if c != "c2"]
    # Unanchored: the newest for a tail, else the oldest; never a child plane.
    assert await window(store, 2, tail=True) == live[-2:]
    assert await window(store, 3, tail=True) == live[-3:]
    assert await window(store, 50, tail=True) == live
    assert await window(store, 2, tail=False) == live[:2]
    assert await window(store, 50, tail=False) == live
    # A tail anchored: every live cell after the anchor to the end, a removed anchor included.
    assert await window(store, 2, tail=True, after="b") == ["c0", "c1", "c3"]
    assert await window(store, 2, tail=True, after="c2") == ["c3"]
    assert await window(store, 2, tail=True, after="") == live
    # Any other anchored: its size from the anchor, ``size`` until a load sets one.
    assert await window(store, 2, tail=False, after="a") == ["b", "c0"]
    assert await window(store, 2, tail=False, after="a", size_set=3) == ["b", "c0", "c1"]
    assert await window(store, 2, tail=False, after="c2", size_set=5) == ["c3"]
    assert await window(store, 2, tail=False, after="", size_set=3) == live[:3]
    # An anchor the plane does not hold reads as unanchored.
    assert await window(store, 2, tail=True, after="gone") == live[-2:]
    assert await window(store, 2, tail=False, after="gone", size_set=3) == live[:3]


async def test_a_window_loads_a_page_at_each_edge(store, p):
    every = await cells(store, 6)  # a b c0 .. c5
    # Mid plane, held [c1 c2]: older before the first, newer after the last.
    assert await loaded(store, Lazy, START, after="c0", size=2) == every[1:5]
    assert await loaded(store, Lazy, END, after="c0", size=2) == every[3:7]
    # A following window holds to the end: older before the first, nothing newer.
    assert await loaded(store, Following, START, after="c2") == every[3:]
    assert await loaded(store, Following, END, after="c2") == every[5:]


async def test_a_load_near_the_end_of_the_plane_takes_what_is_left(store, p):
    every = await cells(store, 3)  # a b c0 c1 c2
    # One cell before the first: the window reaches the first, its end kept.
    assert await loaded(store, Lazy, START, after="a", size=2) == every[:3]
    assert await loaded(store, Following, START, after="a") == every
    # One cell after the last: it comes in.
    assert await loaded(store, Lazy, END, after="b", size=2) == every[2:]


async def test_an_exhausted_or_unknown_edge_loads_nothing(store, p):
    every = await cells(store, 2)  # a b c0 c1
    # From the first, nothing before.
    assert await loaded(store, Lazy, START) == every[:2]
    assert await loaded(store, Lazy, START, after="", size=4) == every
    # To the last, nothing after.
    assert await loaded(store, Lazy, END, after="", size=4) == every
    assert await loaded(store, Lazy, END, after="b", size=2) == every[2:]
    # Following: from the first, nothing before; the end is always open.
    assert await loaded(store, Following, START, after="") == every
    assert await loaded(store, Following, END) == every[-3:]
    # Not an edge, or no edge at all.
    assert await loaded(store, Lazy, "middle", after="a", size=2) == every[1:3]
    assert await loaded(store, Lazy, "", after="a", size=2) == every[1:3]


async def test_an_empty_plane_loads_nothing_at_either_edge(store):
    await do(store, fixed.plane(ROOT, SRC, id="p", name="p"))
    for line in (Lazy, Following):
        for edge in (START, END):
            assert await loaded(store, line, edge) == []


async def test_a_newest_first_window_holds_to_its_anchor_and_loads_older_at_the_end(store, p):
    every = await cells(store, 4)  # a b c0 .. c3, the start the newest
    await do(store, nuspace.cell.remove(nuspace.Cell.from_id("c1")))
    live = [c for c in every if c != "c1"]
    # Anchored, every live cell up to it, a removed anchor included; unknown, the first ``window``.
    assert await _head(store, "c0") == live[:3]
    assert await _head(store, "c1") == live[:3]
    assert await _head(store, "gone") == live[:2]
    # End: a page older; start: nothing, the window holds from the first.
    load_end = _loaded(Newest, nu.Dict({"edge": END}))
    load_start = _loaded(Newest, nu.Dict({"edge": START}))
    assert await _head(store, "b", load_end) == live[:4]
    assert await _head(store, "c2", load_end) == live
    assert await _head(store, "b", load_start) == every[:2]


async def _head(store, until: str, first: nu.Nu | None = None) -> list[str]:
    """A newest first window anchored at ``until``, ``first`` run before the read."""
    got: list = []

    @nu.host(base=nu.lang.ScalarAction, mutates=frozenset({0}))
    def kept(ids):
        got.append(ids)

    steps = [nuspace.atomic(Window.until.set(until))]
    if first is not None:
        steps.append(first)
    steps.append(nu.let(lambda ids: kept(ids), ids=nuspace.atomic(Newest.window_ids())))
    bound = nu.With(nustd.kv.memory_navigator(tags=(Window,)), body=nu.Sequential(*steps))
    await store.run(inside(bound, cell=nuspace.Cell.from_id("p")))
    return list(got[0])


async def test_a_newest_first_list_takes_in_a_cell_landing_at_the_start_and_keeps_its_end(store, p):
    every = await cells(store, 2)  # a b c0 c1
    tab = Tab()
    async with running(store, p, Newest.build(), tab):
        await until(lambda: tab.ids() == every[:2])
        await tab.heard(NEAR_EDGE)
        n = len(tab.ops())
        await do(store, fixed.cell("p", SRC, id="n", before="a"))
        await until(lambda: tab.ids() == ["n", *every[:2]])
        assert tab.ops()[n:] == [("insert", {"ids": ["n"], "after": ""})]
        tab.near(END)
        await until(lambda: tab.ids() == ["n", *every])


def test_newest_first_with_follow_fails_at_build():
    class Both(Newest, viewport.Follow): ...

    with pytest.raises(TypeError, match="pick one"):
        Both.build()


# --- Paint ----------------------------------------------------------------------------------


def test_lazy_is_on_exactly_when_a_lazy_list_is_in_the_line():
    assert Lazy.loads_lazily() is True
    assert Following.loads_lazily() is True
    assert Every.loads_lazily() is False
    assert arrangement.List.loads_lazily() is False
    assert arrangement.Layout.loads_lazily() is False
    assert arrangement.Arrangement.loads_lazily() is False


def test_a_window_starts_at_the_newest_exactly_when_follow_is_in_the_line():
    assert Following.starts_newest() is True
    assert Lazy.starts_newest() is False
    assert type("ScrollOnly", (Lazy, viewport.Scroll), {}).starts_newest() is False
    assert type("Virtual", (Lazy, viewport.Virtualize), {}).starts_newest() is False


def test_the_settings_default_to_every_cell_a_window_of_sixty_and_a_page_of_twenty():
    assert (arrangement.List.lazy, arrangement.List.window, arrangement.List.page) == (
        False,
        60,
        20,
    )


async def _first_paint(store, run: str, line: type[Plane]) -> dict:
    tab = Tab()
    async with running(store, run, line.build(), tab):
        await until(lambda: LAZY_ENABLED in tab.props())
        return tab.props()


@pytest.mark.parametrize(
    ("line", "lazy"),
    [
        (Every, False),
        (Lazy, True),
        (Following, True),
        (type("Mixed", (Lazy, viewport.Virtualize, membership.Add, viewport.Scroll), {}), True),
        (type("MixedEvery", (Every, viewport.Follow, membership.Remove), {}), False),
    ],
    ids=["alone", "lazy-alone", "lazy-follow", "lazy-in-a-line", "every-in-a-line"],
)
async def test_a_list_paints_kind_enabled_and_lazy_in_one_write(store, p, line, lazy):
    props = await _first_paint(store, p, line)
    assert (props[KIND], props[ARRANGEMENT_ENABLED], props[LAZY_ENABLED]) == ("list", True, lazy)


async def test_a_layout_paints_lazy_off(store, p):
    line = type("Rows", (Plane, arrangement.Layout), {})
    props = await _first_paint(store, p, line)
    assert (props[KIND], props[LAZY_ENABLED]) == ("layout", False)


async def test_a_list_turned_off_paints_off_and_still_lazy(store, p):
    line = type("Still", (Lazy,), {"arrangement_enabled": False})
    props = await _first_paint(store, p, line)
    assert (props[ARRANGEMENT_ENABLED], props[LAZY_ENABLED]) == (False, True)


# --- Not lazy -------------------------------------------------------------------------------


def test_a_list_that_is_not_lazy_wraps_nothing_and_reacts_with_its_painter_alone():
    prog = nu.Noop()
    assert Every.around(prog, tab=True) is prog
    assert Every.around(prog, tab=False) is prog
    assert len(Every.reactions(here())) == 1
    assert len(Lazy.reactions(here())) == 2


def test_a_windowed_executor_needs_a_lazy_list():
    line = type("Eager", (Every,), {"executor": executors.web.lazy_list()})
    with pytest.raises(TypeError, match="lazy = True"):
        line.build()
    assert isinstance(Running.build(), nu.Nu)


async def test_a_list_that_is_not_lazy_ships_every_cell_by_change(store, p):
    every = await cells(store, 4)  # a b c0 .. c3: past its window of two
    tab = Tab()
    async with running(store, p, Every.build(), tab):
        await until(lambda: tab.ids() == every)
        assert tab.ops()[0] == ("clear", {})
        assert await ran(store, p, every) == sorted(every)
        # It never listens for an edge.
        await asyncio.sleep(QUIET)
        assert not tab.hears(NEAR_EDGE)
        # An append: one insert at the end.
        n = len(tab.ops())
        await do(store, fixed.cell("p", SRC, id="n"))
        await until(lambda: tab.ids() == [*every, "n"])
        assert tab.ops()[n:] == [("insert", {"ids": ["n"], "after": "c3"})]
        # A move: the browser follows, and nothing is cleared.
        n = len(tab.ops())
        await do(store, nuspace.cell.move(nuspace.Cell.from_id("a"), after="c1"))
        await until(lambda: tab.ids() == ["b", "c0", "c1", "a", "c2", "c3", "n"])
        assert "clear" not in tab.since(n)
        # A remove: one remove; a restore comes back in place.
        n = len(tab.ops())
        await do(store, nuspace.cell.remove(nuspace.Cell.from_entry(["root", "p", "c0"])))
        await until(lambda: "c0" not in (tab.ids() or []))
        assert tab.ops()[n:] == [("remove", {"ids": ["c0"]})]
        await do(store, nuspace.cell.restore(nuspace.Cell.from_entry(["root", "p", "c0"])))
        await until(lambda: tab.ids() == ["b", "c0", "c1", "a", "c2", "c3", "n"])
        # A rename or a child plane ships nothing.
        n = len(tab.ops())
        await do(store, nuspace.cell.rename(nuspace.Cell.from_id("b"), "b2"))
        await do(store, fixed.plane("p", SRC, id="k", name="k"))
        await asyncio.sleep(QUIET)
        assert tab.ops()[n:] == []


async def test_a_list_that_is_not_lazy_starts_empty_and_fills(store):
    await do(store, fixed.plane(ROOT, SRC, id="p", name="p"))
    run = await started(store)
    tab = Tab()
    async with running(store, run, Every.build(), tab):
        await until(lambda: tab.ids() == [])
        await do(store, fixed.cell("p", SRC, id="a"))
        await until(lambda: tab.ids() == ["a"])


# --- Lazy on a tab --------------------------------------------------------------------------


async def test_a_lazy_list_starts_at_its_oldest_cells_without_follow(store, p):
    every = await cells(store, 4)
    tab = Tab()
    async with running(store, p, Lazy.build(), tab):
        await until(lambda: tab.ids() == every[:2])
        await tab.heard(NEAR_EDGE)
        # An append past the window ships nothing.
        n = len(tab.ops())
        await do(store, fixed.cell("p", SRC, id="n"))
        await asyncio.sleep(QUIET)
        assert tab.ops()[n:] == []


async def test_a_lazy_list_starts_at_its_newest_cells_with_follow_and_an_append_lands(store, p):
    every = await cells(store, 4)
    tab = Tab()
    async with running(store, p, Following.build(), tab):
        await until(lambda: tab.ids() == every[-3:])
        n = len(tab.ops())
        await do(store, fixed.cell("p", SRC, id="n"))
        await until(lambda: tab.ids() == [*every[-3:], "n"])
        assert tab.since(n) == ["insert"]


async def test_a_lazy_list_grows_newer_by_a_page_per_ask_until_the_end(store, p):
    every = await cells(store, 5)  # a b c0 .. c4: seven
    tab = Tab()
    async with running(store, p, Lazy.build(), tab):
        await until(lambda: tab.ids() == every[:2])
        await tab.heard(NEAR_EDGE)
        n = len(tab.ops())
        # The start has nothing before: nothing.
        tab.near(START)
        await asyncio.sleep(QUIET)
        assert tab.ids() == every[:2]
        for want in (4, 6, 7):
            tab.near(END)
            await until(lambda want=want: tab.ids() == every[:want])
        # Exhausted: nothing more at either edge, nothing leaves.
        tab.near(END)
        tab.near(START)
        await asyncio.sleep(QUIET)
        assert tab.ids() == every
        assert set(tab.since(n)) == {"insert"}


async def test_a_following_list_grows_older_by_a_page_per_ask_until_the_first(store, p):
    every = await cells(store, 6)  # a b c0 .. c5: eight
    tab = Tab()
    async with running(store, p, Following.build(), tab):
        await until(lambda: tab.ids() == every[-3:])
        await tab.heard(NEAR_EDGE)
        n = len(tab.ops())
        # The end is open: nothing.
        tab.near(END)
        await asyncio.sleep(QUIET)
        assert tab.ids() == every[-3:]
        for want in (5, 7, 8):
            tab.near(START)
            await until(lambda want=want: tab.ids() == every[-want:])
        tab.near(START)
        tab.near(END)
        await asyncio.sleep(QUIET)
        assert tab.ids() == every
        # Every load is one prepend.
        assert set(tab.since(n)) == {"insert"}
        assert all(op["after"] == "" for _, op in tab.ops()[n:])


async def test_asks_landing_together_each_load_a_page(store, p):
    every = await cells(store, 6)  # eight
    tab = Tab()
    async with running(store, p, Following.build(), tab):
        await until(lambda: tab.ids() == every[-3:])
        await tab.heard(NEAR_EDGE)
        tab.near(START)
        tab.near(START)
        await until(lambda: tab.ids() == every[-7:])
        await asyncio.sleep(QUIET)
        assert tab.ids() == every[-7:]


async def test_a_lazy_list_needs_no_scroll(store, p):
    every = await cells(store, 2)
    tab = Tab()
    assert not issubclass(Following, viewport.Scroll)
    async with running(store, p, Following.build(), tab):
        await until(lambda: tab.ids() == every[-3:])
        await tab.heard(NEAR_EDGE)
        assert not tab.hears("viewport.scrolled")
        tab.near(START)
        await until(lambda: tab.ids() == every)


async def test_a_lazy_list_refills_its_window_on_a_remove_and_a_restore_comes_back_in_place(
    store, p
):
    await cells(store, 3)  # a b c0 c1 c2
    tab = Tab()
    async with running(store, p, Lazy.build(), tab):
        await until(lambda: tab.ids() == ["a", "b"])
        n = len(tab.ops())
        await do(store, nuspace.cell.remove(nuspace.Cell.from_entry(["root", "p", "a"])))
        await until(lambda: tab.ids() == ["b", "c0"])
        await do(store, nuspace.cell.restore(nuspace.Cell.from_entry(["root", "p", "a"])))
        await until(lambda: tab.ids() == ["a", "b"])
        assert tab.since(n) == ["remove", "insert", "remove", "insert"]
        assert tab.ops()[-1] == ("insert", {"ids": ["a"], "after": ""})


async def test_a_following_list_keeps_what_it_loaded_as_cells_append(store, p):
    every = await cells(store, 4)
    tab = Tab()
    async with running(store, p, Following.build(), tab):
        await until(lambda: tab.ids() == every[-3:])
        await tab.heard(NEAR_EDGE)
        tab.near(START)
        await until(lambda: tab.ids() == every[-5:])
        n = len(tab.ops())
        await do(store, fixed.cell("p", SRC, id="n"))
        await until(lambda: tab.ids() == [*every[-5:], "n"])
        assert tab.since(n) == ["insert"]


async def test_a_lazy_lists_window_is_its_runs_own(store, p):
    every = await cells(store, 3)
    left, right = Tab(), Tab()
    async with (
        running(store, p, Following.build(), left, "left"),
        running(store, await started(store), Following.build(), right, "right"),
    ):
        await until(lambda: right.ids("right") == every[-3:])
        await left.heard(NEAR_EDGE, "left")
        left.near(START, "left")
        await until(lambda: left.ids("left") == every)
        await asyncio.sleep(QUIET)
        assert right.ids("right") == every[-3:]


# --- With a windowed executor ---------------------------------------------------------------


async def test_headless_a_lazy_list_runs_its_newest_window_and_paints_nothing(store, p):
    every = await cells(store, 5)
    tab = Tab()
    async with running(store, p, Running.build(), tab, slot=None):
        assert await ran(store, p, every[-3:]) == sorted(every[-3:])
        await asyncio.sleep(QUIET)
        assert await ran(store, p, every[-3:]) == sorted(every[-3:])
    assert tab.frames == []


async def start_order(store, run: str, ids: list[str]) -> list[str]:
    """``ids`` in the order their cells started in ``run``, once each has."""
    await until_started(store, run, ids)
    held = await child_runs(store, run)
    at = {c: held[c]["started_at"] for c in ids}
    return sorted(ids, key=at.__getitem__)


async def until_started(store, run: str, ids: list[str]) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + SLOW

    async def begun() -> bool:
        held = await child_runs(store, run)
        return all(held.get(c, {}).get("started_at") is not None for c in ids)

    while not await begun():
        assert loop.time() < deadline, "timed out"
        await asyncio.sleep(0.05)


async def test_a_following_lazy_list_starts_its_window_newest_first(store, p):
    every = await cells(store, 5)
    async with running(store, p, Running.build(), None, slot=None):
        assert await start_order(store, p, every[-3:]) == every[-3:][::-1]


async def test_a_lazy_list_that_does_not_follow_starts_its_window_oldest_first(store, p):
    every = await cells(store, 5)
    async with running(store, p, RunningFromTop.build(), None, slot=None):
        assert await start_order(store, p, every[:2]) == every[:2]


async def test_a_page_landing_above_starts_nearest_the_view_first(store, p):
    every = await cells(store, 5, LONG)  # a b c0 .. c4
    tab = Tab()
    async with running(store, p, Running.build(), tab):
        await until(lambda: tab.ids() == every[-3:])
        await until_started(store, p, every[-3:])
        await tab.heard(NEAR_EDGE)
        tab.near(START)
        await until(lambda: tab.ids() == every[-5:])
        assert await start_order(store, p, every[-5:-3]) == every[-5:-3][::-1]


async def test_a_lazy_list_keeps_its_loaded_cells_running_as_more_load(store, p):
    every = await cells(store, 4, LONG)  # a b c0 .. c3; a and b end at once
    tab = Tab()
    async with running(store, p, Running.build(), tab):
        await until(lambda: tab.ids() == every[-3:])
        await until_live(store, p, every, every[-3:])
        old = await attempts(store, p)
        await tab.heard(NEAR_EDGE)
        tab.near(START)
        await until(lambda: tab.ids() == every[1:])
        # c0 starts; c1 .. c3 run on, their attempts the same.
        await until_live(store, p, every, every[2:])
        now = await attempts(store, p)
        assert [now[c] for c in every[-3:]] == [old[c] for c in every[-3:]]
