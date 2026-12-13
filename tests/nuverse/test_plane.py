"""``nuverse.plane``: plane progs built from a base, mixins and an executor, run over a tab with no socket.

Each test runs a preset's ``build()`` as plane ``p``'s prog, inside a run
of ``p`` (``Here`` bound as the kernel binds it), on a store, with a fake
tab bound as the Session: what the prog paints is the frames the tab
kept (a List's ids applied op by op, as the browser applies them), what
the browser sends is a notify fired by hand, and what the prog keeps is
read back from State. Cells run in the prog's own process (``supervise``'s
default placement), so their execs are the run's.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import TYPE_CHECKING

import pytest
from _support import fixed
from _support.made import MADE

import nu
import nuspace
import nustd.kv
from nu.lang import wire
from nuspace.kernel.here import inside
from nuspace.shapes import ROOT, Space
from nuspace.shapes.state import State
from nuspace.web.refs.plane import here
from nustd.ui.core import OP_NOTIFY, Frame, WsSession
from nustd.ui.core.session import Session
from nuverse.plane import (
    PRESETS,
    Add,
    BoardPlane,
    ChatPlane,
    DocPlane,
    Layout,
    LayoutState,
    List,
    ListPlane,
    Plane,
    Remove,
    Screen,
    Scroll,
    Window,
    executors,
)
from nuverse.plane.arrangement import window_ids
from nuverse.progs.blocks import own_process
from nuverse.progs.parallel import serve


if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable


#: On both backends: in memory, and the space's sqlite files.
STORES = ("memory", "sqlite")

#: Twice the time a pass takes on a loaded machine; met early, it costs nothing.
SLOW = 10.0

SRC = "def out():\n    return nu.Noop()\n"

#: A cell that runs until it is cancelled.
LONG = "import nu\n\n\ndef out():\n    return nu.ForeverDo(nu.Delay(1.0))\n"

#: What the browser names a cell it asks for, until the prog answers with its id.
TOKEN = "t1"  # noqa: S105


def env(slot: str = "left") -> dict:
    """The env nav gives the run of ``p`` in ``slot``."""
    return {"web": {"sid": "tab-1", "slot": slot, "plane": "p"}}


def at(run: str, slot: str = "left") -> tuple[str, ...]:
    """Where ``p``'s PlaneRef sits in ``slot`` for ``run``."""
    return ("shell", "ui", slot, run, "p")


def applied(held: list[str], op: str, w: dict) -> list[str]:
    """One List op applied as the browser applies it (``nuspace``'s wire contract)."""
    if op == "clear":
        return []
    ids = list(w["ids"])
    kept = [i for i in held if i not in ids]
    if op == "remove":
        return kept
    after = w["after"]
    spot = 0 if after == "" else kept.index(after) + 1
    return kept[:spot] + ids + kept[spot:]


def cell(c: str) -> dict:
    return {"kind": "cell", "cell": c}


def strip(*columns: list[str]) -> dict:
    share = 1 / len(columns)
    return {"kind": "strip", "columns": [{"cells": c, "share": share} for c in columns]}


class Tab(WsSession):
    """A tab with no socket: frames kept, events fired by hand, reads answered by none.

    One run draws on it (``run``, set by :func:`running`).
    """

    def __init__(self) -> None:
        super().__init__(ws=None)
        self.frames: list[Frame] = []
        self.run = ""

    async def send(self, frame: Frame) -> None:
        self.frames.append(frame)

    def mine(self, f: Frame, slot: str) -> bool:
        return tuple(f.ref) == at(self.run, slot)

    def event(self, slot: str, event: str, **fields: object) -> None:
        """One PlaneRef event, as the browser emits it."""
        payload = {"event": event, **fields}
        self._dispatch(Frame(OP_NOTIFY, ref=at(self.run, slot), payload=payload))

    def props(self, slot: str = "left") -> dict:
        """The PlaneRef's props as the browser holds them: every write merged, by key."""
        out: dict = {}
        for f in self.frames:
            if f.op == "write" and self.mine(f, slot):
                out |= f.payload
        return out

    def writes(self, slot: str = "left") -> list[dict]:
        return [f.payload for f in self.frames if f.op == "write" and self.mine(f, slot)]

    def sent(self, op: str) -> list[dict]:
        return [f.payload for f in self.frames if f.op == op]

    def ops(self, slot: str = "left") -> list[tuple[str, dict]]:
        """A List's ops in order: ``(insert|remove|clear, payload)``."""
        names = {"arrangement.insert", "arrangement.remove", "arrangement.clear"}
        return [
            (f.op.split(".")[1], f.payload)
            for f in self.frames
            if f.op in names and self.mine(f, slot)
        ]

    def ids(self, slot: str = "left") -> list[str] | None:
        """A List's ids as the browser holds them; None before its first op."""
        held: list[str] | None = None
        for op, w in self.ops(slot):
            held = applied(held or [], op, w)
        return held

    async def heard(self, event: str, slot: str = "left") -> None:
        """Until the prog listens to ``event``: the browser sends nothing before."""
        await until(lambda: (at(self.run, slot), event) in self._watching)


async def until(ok: Callable[[], object]) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + SLOW
    while not ok():
        assert loop.time() < deadline, "timed out"
        await asyncio.sleep(0.02)


async def do(store, term: nu.Nu) -> object:
    return await store.run(nuspace.atomic(term))


@pytest.fixture
async def p(store) -> str:
    """Plane ``p``, cells ``a`` and ``b``, and a started run of it: the run's id."""
    await do(store, fixed.plane(ROOT, serve.async_.SOURCE, id="p", name="p"))
    await do(store, fixed.cell("p", SRC, id="a") >> fixed.cell("p", SRC, id="b"))
    r = await store.made(nuspace.atomic(nuspace.run.add(nuspace.Cell.from_id("p"), into=MADE)))
    await do(store, nuspace.run.start(r))
    return r


async def another(store) -> str:
    """One more started run of ``p``: another slot's."""
    r = await store.made(nuspace.atomic(nuspace.run.add(nuspace.Cell.from_id("p"), into=MADE)))
    await do(store, nuspace.run.start(r))
    return r


@contextlib.asynccontextmanager
async def running(
    store, run: str, prog: nu.Nu, tab: Tab | None, slot: str | None = "left"
) -> AsyncIterator[asyncio.Task]:
    """``prog`` as ``p``'s, in ``slot`` on ``tab`` (no slot: headless, nothing bound), until the block ends."""
    held = inside(prog, cell=nuspace.Cell.from_id("p"), run=run, env=env(slot) if slot else {})
    if tab is not None:
        tab.run = run
    ctx = store.ctx if tab is None else store.ctx.bind(Session, tab)
    task = asyncio.create_task(nu.arun(held, ctx))
    try:
        yield task
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


def rows() -> nu.Nu:
    """Layout's rows on ``p``."""
    return nuspace.Cell.from_id("p").state(LayoutState).layout


def removed() -> nu.Nu:
    """The removed cells Layout's rows on ``p`` keep at their spots."""
    return nuspace.Cell.from_id("p").state(LayoutState).removed.fallback([])


async def ran(store, run: str, want: list[str]) -> list[str]:
    """The cells the run has an exec for, once they are ``want`` or the wait is over."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + SLOW
    while True:
        got = sorted(await store.read(Space.execs[run].cells.keys().to_list()))
        if got == sorted(want) or loop.time() > deadline:
            return got
        await asyncio.sleep(0.05)


# --- The class line -------------------------------------------------------------------------


def test_each_preset_stores_a_shim_and_names_its_view():
    assert (DocPlane.width, BoardPlane.width, ChatPlane.frame, DocPlane.frame) == (
        "doc",
        "board",
        "bare",
        "full",
    )
    assert set(PRESETS) == {"plane.doc", "plane.board", "plane.list", "plane.chat"}
    for name, preset in PRESETS.items():
        assert preset.SOURCE == (
            f"# {name}\nfrom nuverse.plane.presets import {preset.__name__}\n\n"
            f"out = {preset.__name__}.build()\n"
        )
        scope: dict = {}
        exec(preset.SOURCE, scope)  # noqa: S102  (the shim, as the kernel loads it)
        assert isinstance(scope["out"], nu.Nu)


def test_presets_are_their_contract_lines():
    assert all(issubclass(DocPlane, m) for m in (Layout, Add, Remove, Scroll))
    assert all(issubclass(ListPlane, m) for m in (List, Add, Remove, Scroll))
    assert issubclass(ChatPlane, List) and issubclass(ChatPlane, Add)
    assert not issubclass(ChatPlane, Remove)
    assert isinstance(ChatPlane.executor, executors.web.LazyList)
    assert isinstance(DocPlane.executor, executors.Supervise)


def test_a_source_carries_view_settings_given_at_install():
    src = DocPlane.source(width="board")
    assert src.endswith('out = DocPlane.build(width="board")\n')
    scope: dict = {}
    exec(src, scope)  # noqa: S102
    assert isinstance(scope["out"], nu.Nu)


def test_a_plane_of_ones_own_gets_a_shim_by_its_path():
    class Mine(Plane, Layout):
        width = "full"

    assert Mine.NAME == f"{__name__}.{Mine.__qualname__}"
    assert "Plane" not in Plane.SOURCE


def test_two_arrangements_fail_at_build():
    class Both(Plane, List, Layout): ...

    with pytest.raises(TypeError, match="one arrangement"):
        Both.build()


@pytest.mark.parametrize("mixin", [Add, Remove])
def test_membership_without_an_arrangement_fails_at_build(mixin):
    class Loose(Plane, mixin): ...

    with pytest.raises(TypeError, match="need an arrangement"):
        Loose.build()


def test_an_executor_missing_its_mixins_fails_at_build():
    class NoScroll(Plane, List):
        executor = executors.web.lazy_list()

    class NoList(Plane, Layout, Scroll):
        executor = executors.web.lazy_list()

    with pytest.raises(TypeError, match="needs Scroll"):
        NoScroll.build()
    with pytest.raises(TypeError, match="needs List"):
        NoList.build()
    with pytest.raises(TypeError, match="needs List"):
        DocPlane.build(executor=executors.web.lazy_list())


def test_a_plane_with_no_mixins_builds():
    assert isinstance(Plane.build(), nu.Nu)


# --- Headless -------------------------------------------------------------------------------


async def test_headless_a_doc_plane_supervises_its_cells_and_draws_nothing(store, p):
    tab = Tab()
    async with running(store, p, DocPlane.build(), tab, slot=None) as task:
        assert await ran(store, p, ["a", "b"]) == ["a", "b"]
        await asyncio.sleep(0.2)
        assert not task.done()
    assert tab.frames == []
    assert tab._watching == {}
    assert await store.read(rows().exists()) is False


async def test_headless_a_lazy_list_runs_the_newest_window(store, p):
    every = await _cells(store, 5)
    tab = Tab()
    async with running(store, p, Short.build(), tab, slot=None):
        assert await ran(store, p, every[-3:]) == sorted(every[-3:])
        await asyncio.sleep(0.3)
        assert await ran(store, p, every[-3:]) == sorted(every[-3:])
    assert tab.frames == []


def test_serve_is_a_doc_plane():
    """Its stored source is the same; what it builds is DocPlane's, by its placement."""
    assert serve.async_.SOURCE.splitlines()[0] == "# parallel.serve.async"
    assert wire.dumps(serve.async_.prog()) == wire.dumps(DocPlane.build())
    assert wire.dumps(serve.multiproc.prog()) == wire.dumps(
        DocPlane.build(executor=executors.supervise(own_process))
    )


# --- First paint ----------------------------------------------------------------------------


async def test_a_doc_plane_paints_protocol_view_and_switches_then_its_rows(store, p):
    tab = Tab()
    async with running(store, p, DocPlane.build(), tab):
        await until(lambda: tab.props().get("arrangement.rows") == [cell("a"), cell("b")])
    assert tab.writes()[0] == {"protocol": 3}
    props = tab.props()
    assert (props["view.width"], props["view.frame"], props["view.gutter"]) == ("doc", "full", True)
    assert (props["arrangement.kind"], props["arrangement.enabled"]) == ("layout", True)
    assert (props["membership.add.enabled"], props["membership.remove.enabled"]) == (True, True)
    assert (props["viewport.scroll.enabled"], props["viewport.screen.enabled"]) == (True, False)
    assert not {"caps", "editable", "width", "layout"} & props.keys()


async def test_switches_are_class_attrs_and_off_for_mixins_not_in_the_line(store, p):
    class Still(Plane, List, Add, Screen):
        arrangement_enabled = False
        width = "full"

    tab = Tab()
    async with running(store, p, Still.build(), tab):
        await until(lambda: tab.ids() == ["a", "b"])
    props = tab.props()
    assert props["view.width"] == "full"
    assert (props["arrangement.kind"], props["arrangement.enabled"]) == ("list", False)
    assert (props["membership.add.enabled"], props["membership.remove.enabled"]) == (True, False)
    assert (props["viewport.scroll.enabled"], props["viewport.screen.enabled"]) == (False, True)


async def test_a_width_given_at_build_is_painted_and_nothing_is_kept(store, p):
    tab = Tab()
    async with running(store, p, DocPlane.build(width="board"), tab):
        await until(lambda: tab.props().get("view.width") == "board")
    keys = await store.read(State.nodes["p"].extract())
    assert set(keys) <= {"layout"}


# --- Layout ---------------------------------------------------------------------------------


async def test_a_reorder_is_checked_reconciled_and_kept(store, p):
    tab = Tab()
    async with running(store, p, DocPlane.build(), tab):
        await tab.heard("arrangement.reorder")
        # Off the shape: refused, nothing written.
        tab.event("left", "arrangement.reorder", rows=[{"kind": "row"}])
        # A cell not on the plane is dropped, one left out goes last.
        tab.event("left", "arrangement.reorder", rows=[strip(["b", "gone"], ["a"])])
        await until(lambda: tab.props().get("arrangement.rows") == [strip(["b"], ["a"])])
    assert await store.read(rows()) == [strip(["b"], ["a"])]


async def test_an_agents_add_and_remove_land_in_the_rows_by_the_owners_heal(store, p):
    tab = Tab()
    async with running(store, p, DocPlane.build(), tab):
        await until(lambda: tab.props().get("arrangement.rows") == [cell("a"), cell("b")])
        await do(store, fixed.cell("p", SRC, id="c"))
        await until(
            lambda: tab.props().get("arrangement.rows") == [cell("a"), cell("b"), cell("c")]
        )
        await do(store, nuspace.cell.remove(nuspace.Cell.from_id("a")))
        await until(lambda: tab.props().get("arrangement.rows") == [cell("b"), cell("c")])
    # The removed cell keeps its spot in State, marked, for its restore.
    assert await store.read(rows()) == [cell("a"), cell("b"), cell("c")]
    assert await store.read(removed()) == ["a"]


def _painted(tab: Tab) -> list[list[dict]]:
    return [w["arrangement.rows"] for w in tab.writes() if "arrangement.rows" in w]


async def test_a_layout_heals_and_paints_once_per_change(store, p):
    tab = Tab()
    async with running(store, p, DocPlane.build(), tab):
        await until(lambda: tab.props().get("arrangement.rows") == [cell("a"), cell("b")])
        await asyncio.sleep(0.3)
        start = len(_painted(tab))
        await do(store, fixed.cell("p", SRC, id="c"))
        await until(lambda: len(_painted(tab)) > start)
        await do(store, nuspace.cell.remove(nuspace.Cell.from_id("a")))
        await until(lambda: len(_painted(tab)) > start + 1)
        # A rename, a move and a child plane change no row: nothing more is painted.
        await do(store, nuspace.cell.rename(nuspace.Cell.from_id("b"), "b2"))
        await do(store, nuspace.cell.move(nuspace.Cell.from_id("c"), before="b"))
        await do(store, fixed.plane("p", SRC, id="k", name="k"))
        await asyncio.sleep(0.4)
        assert _painted(tab)[start:] == [
            [cell("a"), cell("b"), cell("c")],
            [cell("b"), cell("c")],
        ]
        # Restored: back at its old spot, one paint, nothing else moved.
        await do(store, nuspace.cell.restore(nuspace.Cell.from_entry(["root", "p", "a"])))
        await until(lambda: len(_painted(tab)) > start + 2)
        await asyncio.sleep(0.3)
        assert _painted(tab)[start + 2 :] == [[cell("a"), cell("b"), cell("c")]]
    assert await store.read(removed()) == []


async def test_a_burst_of_adds_lands_every_cell_once(store, p):
    tab = Tab()
    burst = [f"n{i}" for i in range(8)]
    async with running(store, p, DocPlane.build(), tab):
        await until(lambda: tab.props().get("arrangement.rows") == [cell("a"), cell("b")])
        await asyncio.gather(*(do(store, fixed.cell("p", SRC, id=c)) for c in burst))
        await until(lambda: len(tab.props().get("arrangement.rows", [])) == 10)
    kept = await store.read(rows())
    assert sorted(r["cell"] for r in kept) == sorted(["a", "b", *burst])


async def test_a_reorder_leaving_out_a_live_cell_keeps_it_last(store, p):
    tab = Tab()
    async with running(store, p, DocPlane.build(), tab):
        await until(lambda: tab.props().get("arrangement.rows") == [cell("a"), cell("b")])
        await tab.heard("arrangement.reorder")
        tab.event("left", "arrangement.reorder", rows=[cell("b")])
        await until(lambda: tab.props().get("arrangement.rows") == [cell("b"), cell("a")])


async def test_two_runs_of_one_plane_share_its_rows_through_state(store, p):
    left, right = Tab(), Tab()
    async with (
        running(store, p, DocPlane.build(), left, "left"),
        running(store, await another(store), DocPlane.build(), right, "right"),
    ):
        await left.heard("arrangement.reorder", "left")
        await until(lambda: "arrangement.rows" in right.props("right"))
        left.event("left", "arrangement.reorder", rows=[strip(["a"], ["b"])])
        await until(lambda: right.props("right").get("arrangement.rows") == [strip(["a"], ["b"])])


# --- Membership -----------------------------------------------------------------------------


async def test_an_add_under_layout_appends_the_cell_places_it_and_answers(store, p):
    tab = Tab()
    async with running(store, p, DocPlane.build(), tab):
        await tab.heard("membership.add")
        tab.event("left", "membership.add", token=TOKEN, at=[cell("a"), strip(["t1"], ["b"])])
        await until(lambda: tab.sent("membership.added"))
        ((answer,),) = [tab.sent("membership.added")]
        made = answer["id"]
        assert answer["token"] == TOKEN
        assert made not in ("", "t1")
        await until(
            lambda: tab.props().get("arrangement.rows") == [cell("a"), strip([made], ["b"])]
        )
    assert await store.read(rows()) == [cell("a"), strip([made], ["b"])]
    assert await store.read(Space.nodes[made].kind) == "cell"
    assert await store.read(nuspace.ops.node.children("p", exclude_planes=True)) == [
        "a",
        "b",
        made,
    ]


def test_under_list_an_add_is_not_the_progs():
    """The browser adds through SpaceRef: Add brings no reaction to a List plane."""
    ref = here()
    assert vars(Add)["reactions"].__get__(None, ListPlane)(ref) == []
    assert len(vars(Add)["reactions"].__get__(None, DocPlane)(ref)) == 1


# --- List and lazy_list ---------------------------------------------------------------------


async def test_a_list_plane_paints_core_order_and_follows_a_move(store, p):
    tab = Tab()
    async with running(store, p, ListPlane.build(), tab):
        await until(lambda: tab.ids() == ["a", "b"])
        assert tab.ops()[0] == ("clear", {})
        await do(store, nuspace.cell.move(nuspace.Cell.from_id("a"), after="b"))
        await until(lambda: tab.ids() == ["b", "a"])
    assert "arrangement.rows" not in tab.props()


class Few(ListPlane):
    """A list plane with a window of two, sliding two at a time."""

    window = 2
    page = 2


async def test_a_list_plane_paints_its_window_and_runs_every_cell(store, p):
    every = await _cells(store, 3)
    tab = Tab()
    async with running(store, p, Few.build(), tab):
        await until(lambda: tab.ids() == ["a", "b"])
        assert await ran(store, p, every) == sorted(every)
        # An append past the window paints nothing, and still runs.
        before = len(tab.ops())
        await do(store, fixed.cell("p", SRC, id="n"))
        assert await ran(store, p, [*every, "n"]) == sorted([*every, "n"])
        await asyncio.sleep(0.3)
        assert len(tab.ops()) == before


class Short(ChatPlane):
    """A chat plane with a window of three, sliding two at a time."""

    window = 3
    page = 2


async def _cells(store, n: int, src: str = SRC) -> list[str]:
    ids = [f"c{i}" for i in range(n)]
    await do(store, nu.Sequential(*(fixed.cell("p", src, id=c) for c in ids)))
    return ["a", "b", *ids]


async def _window(store, size: int, *, tail: bool, after: str | None = None) -> list[str]:
    """:func:`window_ids` read in a run of ``p``, its store bound, anchored after ``after`` when given."""
    got: list = []

    @nu.host(base=nu.lang.ScalarAction, mutates=frozenset({0}))
    def kept(ids):
        got.append(ids)

    read = nu.let(lambda ids: kept(ids), ids=nuspace.atomic(window_ids(size, tail=tail)))
    if after is not None:
        read = nuspace.atomic(Window.after.set(after)) >> read
    bound = nu.With(nustd.kv.memory_navigator(tags=(Window,)), body=read)
    await store.run(inside(bound, cell=nuspace.Cell.from_id("p")))
    return list(got[0])


async def test_the_window_reads_live_cells_at_an_end_or_after_its_anchor(store, p):
    every = await _cells(store, 4)
    await do(store, nuspace.cell.remove(nuspace.Cell.from_id("c2")))
    await do(store, fixed.plane("p", SRC, id="k", name="k"))
    live = [c for c in every if c != "c2"]
    assert await _window(store, 2, tail=True) == live[-2:]
    assert await _window(store, 3, tail=True) == live[-3:]
    assert await _window(store, 50, tail=True) == live
    assert await _window(store, 2, tail=False) == live[:2]
    # Anchored: right after the anchor, a removed one included.
    assert await _window(store, 2, tail=True, after="b") == ["c0", "c1"]
    assert await _window(store, 2, tail=True, after="c2") == ["c3"]
    assert await _window(store, 2, tail=True, after="") == ["a", "b"]
    # An anchor the plane does not hold reads as the open end.
    assert await _window(store, 2, tail=True, after="gone") == live[-2:]


def scrolled(
    tab: Tab,
    top: float,
    height: float = 100,
    tall: float = 400,
    slot: str = "left",
    first: str | None = None,
) -> None:
    """One report, saying the first id the tab holds (``first`` given: that one instead)."""
    saw = (tab.ids(slot) or [""])[0] if first is None else first
    tab.event(slot, "viewport.scrolled", top=top, height=height, max=tall, first=saw)


async def test_a_lazy_list_shows_its_newest_window_and_slides_it_both_ways(store, p):
    every = await _cells(store, 6)  # a b c0 .. c5
    tab = Tab()
    async with running(store, p, Short.build(), tab):
        await until(lambda: tab.ids() == every[-3:])
        assert tab.props()["view.frame"] == "bare"
        assert tab.sent("viewport.follow") == [{"mode": "bottom"}]
        # Only the window runs.
        assert await ran(store, p, every[-3:]) == sorted(every[-3:])
        await tab.heard("viewport.scrolled")
        # Mid body: nothing slides.
        scrolled(tab, top=150)
        await asyncio.sleep(0.3)
        assert tab.ids() == every[-3:]
        # Near the top: a page up, the window's size kept.
        scrolled(tab, top=10)
        await until(lambda: tab.ids() == ["c1", "c2", "c3"])
        # Reports sent before the slide landed saw the old window: nothing, however many.
        for top in (8, 5, 2):
            scrolled(tab, top=top, first=every[-3])
        await asyncio.sleep(0.3)
        assert tab.ids() == ["c1", "c2", "c3"]
        scrolled(tab, top=5)
        await until(lambda: tab.ids() == ["b", "c0", "c1"])
        scrolled(tab, top=4)
        await until(lambda: tab.ids() == ["a", "b", "c0"])
        # Down again, then the end: the newest held once more.
        scrolled(tab, top=390)
        await until(lambda: tab.ids() == ["c0", "c1", "c2"])
        scrolled(tab, top=395)
        await until(lambda: tab.ids() == ["c2", "c3", "c4"])
        scrolled(tab, top=398)
        await until(lambda: tab.ids() == every[-3:])
        assert await ran(store, p, every) == sorted(every)


async def test_a_window_under_two_screens_slides_toward_the_nearer_edge(store, p):
    every = await _cells(store, 6)  # a b c0 .. c5
    tab = Tab()
    async with running(store, p, Few.build(), tab):
        await until(lambda: tab.ids() == ["a", "b"])
        await tab.heard("viewport.scrolled")
        # Both edges within a screen: at the top with nothing before, nothing.
        scrolled(tab, top=0, height=300, tall=400)
        await asyncio.sleep(0.3)
        assert tab.ids() == ["a", "b"]
        # Nearer the bottom: down, again and again to the end.
        for want in (["c0", "c1"], ["c2", "c3"], ["c4", "c5"]):
            scrolled(tab, top=390, height=300, tall=400)
            await until(lambda w=want: tab.ids() == w)
        scrolled(tab, top=10, height=300, tall=400)
        await until(lambda: tab.ids() == ["c2", "c3"])
    tab = Tab()
    async with running(store, p, Short.build(), tab):
        await until(lambda: tab.ids() == every[-3:])
        await tab.heard("viewport.scrolled")
        # A tail at its end, under two screens: nothing slides it up.
        scrolled(tab, top=390, height=300, tall=400)
        await asyncio.sleep(0.3)
        assert tab.ids() == every[-3:]
        scrolled(tab, top=10, height=300, tall=400)
        await until(lambda: tab.ids() == ["c1", "c2", "c3"])
        # And back down.
        scrolled(tab, top=390, height=300, tall=400)
        await until(lambda: tab.ids() == every[-3:])


async def until_live(store, run: str, cells: list[str], want: list[str]) -> None:
    """Until the ``cells`` with a live attempt in ``run`` are ``want``."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + SLOW
    while [c for c in cells if await store.read(nuspace.ops.execs.live(run, c))] != want:
        assert loop.time() < deadline, "timed out"
        await asyncio.sleep(0.05)


async def test_a_lazy_list_stops_cells_leaving_its_window_and_starts_them_again(store, p):
    every = await _cells(store, 4, LONG)  # a b c0 .. c3; a and b end at once
    tab = Tab()
    async with running(store, p, Short.build(), tab):
        await until(lambda: tab.ids() == every[-3:])
        await until_live(store, p, every, every[-3:])
        await tab.heard("viewport.scrolled")
        scrolled(tab, top=10)
        await until(lambda: tab.ids() == ["b", "c0", "c1"])
        # c2 and c3 left the window: cancelled, their attempts over.
        await until_live(store, p, every, ["c0", "c1"])
        old = await _attempts(store, p)
        scrolled(tab, top=390)
        await until(lambda: tab.ids() == every[-3:])
        await until_live(store, p, every, every[-3:])
        now = await _attempts(store, p)
        assert (now["c2"], now["c3"]) != (old["c2"], old["c3"])
        assert now["c1"] == old["c1"]


async def test_a_list_refills_its_window_on_a_remove_and_a_restore_comes_back_in_place(store, p):
    await _cells(store, 3)  # a b c0 c1 c2
    tab = Tab()
    async with running(store, p, Few.build(), tab):
        await until(lambda: tab.ids() == ["a", "b"])
        before = len(tab.ops())
        await do(store, nuspace.cell.remove(nuspace.Cell.from_entry(["root", "p", "a"])))
        await until(lambda: tab.ids() == ["b", "c0"])
        await do(store, nuspace.cell.restore(nuspace.Cell.from_entry(["root", "p", "a"])))
        await until(lambda: tab.ids() == ["a", "b"])
        ops = [op for op, _ in tab.ops()[before:]]
        assert ops == ["remove", "insert", "remove", "insert"]
        # The restore: one insert of the cell, at its core spot.
        assert tab.ops()[before:][-1] == ("insert", {"ids": ["a"], "after": ""})


async def test_an_append_moves_a_following_window_and_not_an_anchored_one(store, p):
    every = await _cells(store, 4)
    tab = Tab()
    async with running(store, p, Short.build(), tab):
        await until(lambda: tab.ids() == every[-3:])
        before = len(tab.ops())
        await do(store, fixed.cell("p", SRC, id="n"))
        await until(lambda: tab.ids() == [*every[-2:], "n"])
        # One remove and one insert, nothing else.
        assert [op for op, _ in tab.ops()[before:]] == ["remove", "insert"]
        await tab.heard("viewport.scrolled")
        scrolled(tab, top=10)
        await until(lambda: tab.ids() == every[-4:-1])
        held = len(tab.ops())
        await do(store, fixed.cell("p", SRC, id="m"))
        await asyncio.sleep(0.4)
        assert tab.ids() == every[-4:-1]
        assert len(tab.ops()) == held


async def test_a_lazy_lists_window_is_its_runs_own(store, p):
    every = await _cells(store, 3)
    left, right = Tab(), Tab()
    async with (
        running(store, p, Short.build(), left, "left"),
        running(store, await another(store), Short.build(), right, "right"),
    ):
        await until(lambda: right.ids("right") == every[-3:])
        await left.heard("viewport.scrolled", "left")
        scrolled(left, top=0, slot="left")
        await until(lambda: left.ids("left") == every[:3])
        await asyncio.sleep(0.3)
        assert right.ids("right") == every[-3:]


# --- supervise ------------------------------------------------------------------------------


async def _attempts(store, run: str) -> dict[str, str]:
    cells = Space.execs[run].cells
    keys = await store.read(cells.keys().to_list())
    return {k: await store.read(cells[k].attempt.fallback("")) for k in keys}


async def test_supervise_starts_one_cell_per_change_and_a_rename_or_move_none(store, p):
    async with running(store, p, DocPlane.build(), None, slot=None):
        assert await ran(store, p, ["a", "b"]) == ["a", "b"]
        await asyncio.sleep(0.3)
        first = await _attempts(store, p)
        await do(store, nuspace.cell.rename(nuspace.Cell.from_id("a"), "a2"))
        await do(store, nuspace.cell.move(nuspace.Cell.from_id("a"), after="b"))
        await do(store, fixed.plane("p", SRC, id="k", name="k"))
        await do(store, fixed.cell("p", SRC, id="c"))
        assert await ran(store, p, ["a", "b", "c"]) == ["a", "b", "c"]
        await asyncio.sleep(0.3)
        now = await _attempts(store, p)
        assert {k: now[k] for k in first} == first
        # Removed then restored: that cell alone starts again.
        await do(store, nuspace.cell.remove(nuspace.Cell.from_entry(["root", "p", "b"])))
        await do(store, nuspace.cell.restore(nuspace.Cell.from_entry(["root", "p", "b"])))
        await until_attempt(store, p, "b", first["b"])
        again = await _attempts(store, p)
        assert (again["a"], again["c"]) == (now["a"], now["c"])


async def until_attempt(store, run: str, cell_: str, old: str) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + SLOW
    while (await _attempts(store, run)).get(cell_) == old:
        assert loop.time() < deadline, "timed out"
        await asyncio.sleep(0.05)


# --- Install --------------------------------------------------------------------------------


def test_an_install_width_is_baked_into_the_shim_never_state():
    from nuverse import installs

    assert installs.plane(DocPlane).prog == DocPlane.SOURCE
    assert installs.plane(DocPlane, width="board").prog == DocPlane.source(width="board")
    with pytest.raises(TypeError, match="width= takes a plane class"):
        installs.plane(serve.async_.SOURCE, width="board")


async def test_an_install_lands_at_its_anchor_in_one_commit(store, p):
    from nuspace.specs import CellSpec, PlaneSpec
    from nuverse import installs

    cell_spec = CellSpec("anchored", "Anchored", install=installs.cell(SRC))
    plane_spec = PlaneSpec("anchored-plane", "Anchored plane", install=installs.plane(DocPlane))
    await store.run(cell_spec.install(cell_spec, parent="p", after="a", id_into=MADE))
    made = await store.read(MADE)
    await store.run(plane_spec.install(plane_spec, parent="p", before="a"))
    children = await store.read(nuspace.ops.node.children("p", exclude_planes=False))
    assert children[1:] == ["a", made, "b"]
    assert await store.read(Space.nodes[children[0]].kind) == "plane"
