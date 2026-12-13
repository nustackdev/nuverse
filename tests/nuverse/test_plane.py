"""``nuverse.plane``: plane progs built from a class line, run through the tree over a tab with no socket.

Each test runs a preset's ``build()`` as plane ``p``'s prog, inside a run
of ``p`` (``Here`` bound as the kernel binds it), on a store, with a fake
tab bound as the Session: what the prog paints is the frames the tab
kept, what the browser sends is a notify fired by hand, and what the prog
keeps is read back from State. Cells run in the prog's own process
(``supervise``'s default placement), so their execs are the run's.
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
from nuspace.web.refs.plane import here
from nuspace.web.shapes import Web
from nustd.ui.core import OP_NOTIFY, Frame, WsSession
from nustd.ui.core.session import Session
from nuverse.plane import (
    PRESETS,
    BoardPlane,
    ChatPlane,
    DocPlane,
    Edit,
    Kept,
    Layout,
    LayoutState,
    List,
    ListPlane,
    Plane,
    Tail,
    state_of,
    window,
)
from nuverse.progs.blocks import own_process
from nuverse.progs.parallel import serve


if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable


#: On both backends: in memory, and the space's sqlite files.
STORES = ("memory", "sqlite")

#: Twice the time a pass takes on a loaded machine; met early, it costs nothing.
SLOW = 10.0

SRC = "def out():\n    return nu.Noop()\n"

#: What the browser names a cell it asks for, until the prog answers with its id.
TOKEN = "t1"  # noqa: S105


def env(slot: str = "left") -> dict:
    """The env nav gives the run of ``p`` in ``slot``."""
    return {"web": {"sid": "tab-1", "slot": slot, "plane": "p"}}


def at(slot: str = "left") -> tuple[str, ...]:
    """Where ``p``'s PlaneRef sits in ``slot``."""
    return ("shell", "ui", slot, "p")


def cell(c: str) -> dict:
    return {"kind": "cell", "cell": c}


def strip(*columns: list[str]) -> dict:
    share = 1 / len(columns)
    return {"kind": "strip", "columns": [{"cells": c, "share": share} for c in columns]}


class Tab(WsSession):
    """A tab with no socket: frames kept, events fired by hand, reads answered by none."""

    def __init__(self) -> None:
        super().__init__(ws=None)
        self.frames: list[Frame] = []

    async def send(self, frame: Frame) -> None:
        self.frames.append(frame)

    def event(self, slot: str, event: str, **fields: object) -> None:
        """One PlaneRef event, as the browser emits it."""
        self._dispatch(Frame(OP_NOTIFY, ref=at(slot), payload={"event": event, **fields}))

    def props(self, slot: str = "left") -> dict:
        """The PlaneRef's props as the browser holds them: every write merged, by key."""
        out: dict = {}
        for f in self.frames:
            if f.op == "write" and tuple(f.ref) == at(slot):
                out |= f.payload
        return out

    def writes(self, slot: str = "left") -> list[dict]:
        return [f.payload for f in self.frames if f.op == "write" and tuple(f.ref) == at(slot)]

    def sent(self, op: str) -> list[dict]:
        return [f.payload for f in self.frames if f.op == op]

    async def heard(self, event: str, slot: str = "left") -> None:
        """Until the prog listens to ``event``: the browser sends nothing before."""
        await until(lambda: (at(slot), event) in self._watching)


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
    ctx = store.ctx if tab is None else store.ctx.bind(Session, tab)
    task = asyncio.create_task(nu.arun(held, ctx))
    try:
        yield task
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


def state() -> Kept:
    """The base's kept props on ``p``."""
    return state_of(Kept, "p")


def rows() -> nu.Nu:
    """The Layout half's rows on ``p``."""
    return state_of(LayoutState, "p").layout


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


def test_each_preset_names_its_caps_and_defaults_and_stores_a_shim():
    assert DocPlane.caps() == ["layout", "edit", "scrollbar"]
    assert ListPlane.caps() == ["list", "edit", "scrollbar"]
    assert ChatPlane.caps() == ["list", "edit", "scrollbar", "screen"]
    assert (DocPlane.width, BoardPlane.width, ChatPlane.frame, DocPlane.frame) == (
        "doc",
        "board",
        "bare",
        "full",
    )
    assert BoardPlane.caps() == DocPlane.caps()
    assert set(PRESETS) == {"plane.doc", "plane.board", "plane.list", "plane.chat"}
    for name, preset in PRESETS.items():
        assert preset.SOURCE == (
            f"# {name}\nfrom nuverse.plane.presets import {preset.__name__}\n\n"
            f"out = {preset.__name__}.build()\n"
        )
        scope: dict = {}
        exec(preset.SOURCE, scope)  # noqa: S102  (the shim, as the kernel loads it)
        assert isinstance(scope["out"], nu.Nu)


def test_a_plane_of_ones_own_gets_a_shim_by_its_path():
    class Mine(Plane, Layout):
        width = "full"

    assert Mine.NAME == f"{__name__}.{Mine.__qualname__}"
    assert Mine.caps() == ["layout"]
    assert "Plane" not in Plane.SOURCE


# --- Headless -------------------------------------------------------------------------------


async def test_headless_a_doc_plane_supervises_its_cells_and_draws_nothing(store, p):
    tab = Tab()
    async with running(store, p, DocPlane.build(), tab, slot=None) as task:
        assert await ran(store, p, ["a", "b"]) == ["a", "b"]
        await asyncio.sleep(0.2)
        assert not task.done()
    assert tab.frames == []
    assert tab._watching == {}
    assert await store.read(state().exists()) is False


def test_serve_is_a_doc_plane():
    """Its stored source is the same; what it builds is DocPlane's, by its placement."""
    assert serve.async_.SOURCE.splitlines()[0] == "# parallel.serve.async"
    assert wire.dumps(serve.async_.prog()) == wire.dumps(DocPlane.build())
    assert wire.dumps(serve.multiproc.prog()) == wire.dumps(DocPlane.build(place=own_process))


# --- Base: the first paint and the kept props -----------------------------------------------


async def test_a_doc_plane_paints_its_caps_first_then_its_defaults_and_layout(store, p):
    tab = Tab()
    async with running(store, p, DocPlane.build(), tab):
        await until(lambda: "layout" in tab.props())
        await until(lambda: {"width", "frame", "editable"} <= tab.props().keys())
    first = tab.writes()[0]
    assert first == {"protocol": 1, "caps": ["layout", "edit", "scrollbar"]}
    props = tab.props()
    assert (props["width"], props["frame"], props["editable"]) == ("doc", "full", True)
    assert props["layout"] == [cell("a"), cell("b")]


async def test_a_kept_prop_edit_lands_in_state_and_paints_back(store, p):
    tab = Tab()
    async with running(store, p, BoardPlane.build(), tab):
        await until(lambda: tab.props().get("width") == "board")
        await tab.heard("prop")
        tab.event("left", "prop", name="width", value="full")
        await until(lambda: tab.props().get("width") == "full")
        tab.event("left", "prop", name="editable", value=False)
        await until(lambda: tab.props().get("editable") is False)
    held = state()
    assert await store.read(nu.List.of(held.width, held.editable)) == ["full", False]


async def test_a_bad_kept_value_is_never_kept_or_painted(store, p):
    tab = Tab()
    await do(store, state().frame.set("thin"))
    async with running(store, p, DocPlane.build(), tab):
        await until(lambda: "frame" in tab.props())
        assert tab.props()["frame"] == "full"
        await tab.heard("prop")
        tab.event("left", "prop", name="width", value="wide")
        tab.event("left", "prop", name="editable", value="yes")
        tab.event("left", "prop", name="frame", value="bare")
        await until(lambda: tab.props().get("frame") == "bare")
    assert await store.read(state().width.exists()) is False
    assert await store.read(state().editable.exists()) is False


# --- Layout ---------------------------------------------------------------------------------


async def test_a_layout_event_is_checked_reconciled_and_kept(store, p):
    tab = Tab()
    async with running(store, p, DocPlane.build(), tab):
        await tab.heard("layout")
        # Off the shape: refused, nothing written.
        tab.event("left", "layout", layout=[{"kind": "row"}])
        # A cell not on the plane is dropped, one left out goes last.
        tab.event("left", "layout", layout=[strip(["b", "gone"], ["a"])])
        await until(lambda: tab.props().get("layout") == [strip(["b"], ["a"])])
    assert await store.read(rows()) == [strip(["b"], ["a"])]


async def test_the_lock_refuses_a_layout(store, p):
    tab = Tab()
    await do(store, state().editable.set(False))
    async with running(store, p, DocPlane.build(), tab):
        await until(lambda: tab.props().get("layout") == [cell("a"), cell("b")])
        await tab.heard("layout")
        tab.event("left", "layout", layout=[cell("b"), cell("a")])
        await asyncio.sleep(0.3)
    assert await store.read(rows()) == [cell("a"), cell("b")]
    assert tab.props()["layout"] == [cell("a"), cell("b")]


async def test_an_agents_add_and_remove_land_in_the_layout_by_the_owners_heal(store, p):
    tab = Tab()
    async with running(store, p, DocPlane.build(), tab):
        await until(lambda: tab.props().get("layout") == [cell("a"), cell("b")])
        await do(store, fixed.cell("p", SRC, id="c"))
        await until(lambda: tab.props().get("layout") == [cell("a"), cell("b"), cell("c")])
        await do(store, nuspace.cell.remove(nuspace.Cell.from_id("a")))
        await until(lambda: tab.props().get("layout") == [cell("b"), cell("c")])
    assert await store.read(rows()) == [cell("b"), cell("c")]
    # Healed once each, painted once each: a heal's own write paints, nothing else does.
    layouts = [w["layout"] for w in tab.writes() if "layout" in w]
    assert layouts == [[cell("a"), cell("b")], [cell("a"), cell("b"), cell("c")], layouts[-1]]


async def test_two_runs_of_one_plane_share_its_layout_through_state(store, p):
    left, right = Tab(), Tab()
    async with (
        running(store, p, DocPlane.build(), left, "left"),
        running(store, await another(store), DocPlane.build(), right, "right"),
    ):
        await left.heard("layout", "left")
        await until(lambda: "layout" in right.props("right"))
        left.event("left", "layout", layout=[strip(["a"], ["b"])])
        await until(lambda: right.props("right").get("layout") == [strip(["a"], ["b"])])
        await right.heard("prop", "right")
        right.event("right", "prop", name="width", value="board")
        await until(lambda: left.props("left").get("width") == "board")


# --- State: each half's own Shape ----------------------------------------------------------


def test_each_half_keeps_its_own_slots_and_none_meet():
    """State under a plane is flat: two Shapes naming one slot would share its key."""
    assert set(Kept._slots) == {"width", "frame", "editable"}
    assert set(LayoutState._slots) == {"layout"}
    assert not set(Kept._slots) & set(LayoutState._slots)


# --- The old view rows (temporary, with ``_legacy``) ----------------------------------------

#: The retired slot, as an old space holds it.
OLD = nustd.kv.DictRef("views", owner_shape=Web)


async def test_a_plane_on_a_tab_takes_its_old_view_row_where_its_slots_are_unset(store, p):
    old = [strip(["b"], ["a"])]
    await do(store, state().width.set("full"))
    await store.run(
        nuspace.atomic(OLD.set({"p": {"width": "board", "editable": False, "layout": old}}))
    )
    tab = Tab()
    async with running(store, p, DocPlane.build(), tab):
        await until(lambda: tab.props().get("layout") == old)
        await until(lambda: tab.props().get("editable") is False)
    # The prog's word wins: width was set, so the row's is not taken.
    held = state()
    assert await store.read(nu.List.of(held.width, held.editable, rows())) == ["full", False, old]
    # The row stays: not the prog's to drop.
    assert await store.read(OLD.exists()) is True


async def test_a_plane_with_no_old_view_row_takes_nothing(store, p):
    await store.run(nuspace.atomic(OLD.set({"other": {"width": "board"}})))
    tab = Tab()
    async with running(store, p, BoardPlane.build(), tab):
        await until(lambda: tab.props().get("layout") == [cell("a"), cell("b")])
        await until(lambda: tab.props().get("width") == "board")
    assert await store.read(state().width.exists()) is False
    assert await store.read(state().editable.exists()) is False


# --- Edit -----------------------------------------------------------------------------------


async def test_an_add_under_layout_makes_the_cell_where_the_token_sits_and_answers(store, p):
    tab = Tab()
    async with running(store, p, DocPlane.build(), tab):
        await tab.heard("add")
        tab.event("left", "add", token=TOKEN, at=[cell("a"), strip(["t1"], ["b"])])
        await until(lambda: tab.sent("created"))
        ((answer,),) = [tab.sent("created")]
        made = answer["id"]
        assert answer["token"] == TOKEN
        assert made not in ("", "t1")
        await until(lambda: tab.props().get("layout") == [cell("a"), strip([made], ["b"])])
    assert await store.read(rows()) == [cell("a"), strip([made], ["b"])]
    assert await store.read(Space.nodes[made].kind) == "cell"
    assert await store.read(nuspace.ops.node.children("p", exclude_planes=True)) == [
        "a",
        "b",
        made,
    ]


async def test_the_lock_refuses_an_add(store, p):
    tab = Tab()
    await do(store, state().editable.set(False))
    async with running(store, p, DocPlane.build(), tab):
        await tab.heard("add")
        tab.event("left", "add", token=TOKEN, at=[cell("t1")])
        await asyncio.sleep(0.3)
    assert tab.sent("created") == []
    assert await store.read(nuspace.ops.node.children("p", exclude_planes=True)) == ["a", "b"]


def test_under_list_an_add_is_not_the_progs():
    """The browser adds through SpaceRef: Edit brings no arm to a List plane."""
    ref = here()
    assert vars(Edit)["_arms"].__get__(None, ListPlane)(ref) == []
    assert len(vars(Edit)["_arms"].__get__(None, DocPlane)(ref)) == 1


# --- List and Tail --------------------------------------------------------------------------


async def test_a_list_plane_paints_core_order_and_follows_a_move(store, p):
    tab = Tab()
    async with running(store, p, ListPlane.build(), tab):
        await until(lambda: tab.props().get("cells") == ["a", "b"])
        await do(store, nuspace.cell.move(nuspace.Cell.from_id("a"), after="b"))
        await until(lambda: tab.props().get("cells") == ["b", "a"])
    assert "layout" not in tab.props()


class Short(ChatPlane):
    """A chat plane with a window of two."""

    page = 2


async def _cells(store, n: int) -> list[str]:
    ids = [f"c{i}" for i in range(n)]
    await do(store, nu.Sequential(*(fixed.cell("p", SRC, id=c) for c in ids)))
    return ["a", "b", *ids]


def test_a_tail_without_list_fails_at_build():
    """Tail is a paging policy over List's window: a line without List is misuse of the structure."""

    class NoList(Plane, Layout, Tail): ...

    with pytest.raises(TypeError, match="put List in the line"):
        NoList.build()


async def test_a_tail_without_scrollbar_follows_nothing(store, p):
    class Bare(Plane, List, Tail):
        page = 2

    tab = Tab()
    async with running(store, p, Bare.build(), tab):
        await until(lambda: "more_before" in tab.props())
    assert tab.sent("follow") == []
    assert tab.props()["caps"] == ["list"]


async def test_the_window_is_the_newest_live_cells_oldest_first(store, p):
    every = await _cells(store, 4)
    await do(store, nuspace.cell.remove(nuspace.Cell.from_id("c2")))
    await do(store, fixed.plane("p", SRC, id="k", name="k"))
    live = [c for c in every if c != "c2"]

    def read(size: int) -> nu.Nu:
        return inside(window(size), cell=nuspace.Cell.from_id("p"))

    assert await store.read(read(2)) == live[-2:]
    assert await store.read(read(3)) == live[-3:]
    assert await store.read(read(50)) == live


async def test_a_tail_runs_and_shows_its_window_and_grows_it_near_the_start(store, p):
    every = await _cells(store, 3)
    tab = Tab()
    async with running(store, p, Short.build(), tab):
        await until(lambda: tab.props().get("cells") == every[-2:])
        await until(lambda: tab.props().get("more_before") is True)
        assert tab.props()["more_after"] is False
        assert tab.props()["frame"] == "bare"
        # With Scrollbar in the line, the body follows its end.
        assert tab.sent("follow") == [{"mode": "bottom"}]
        # supervise keeps arms for the window only.
        assert await ran(store, p, every[-2:]) == sorted(every[-2:])
        await tab.heard("near_start")
        tab.event("left", "near_start")
        await until(lambda: tab.props().get("cells") == every[-4:])
        tab.event("left", "near_start")
        await until(lambda: tab.props().get("cells") == every)
        await until(lambda: tab.props().get("more_before") is False)
        assert await ran(store, p, every) == sorted(every)
        # A new cell lands in the window, at its end.
        await do(store, fixed.cell("p", SRC, id="n"))
        await until(lambda: tab.props().get("cells", [])[-1:] == ["n"])


async def test_a_tails_window_is_its_runs_own(store, p):
    every = await _cells(store, 3)
    left, right = Tab(), Tab()
    async with (
        running(store, p, Short.build(), left, "left"),
        running(store, await another(store), Short.build(), right, "right"),
    ):
        await left.heard("near_start", "left")
        left.event("left", "near_start")
        await until(lambda: left.props("left").get("cells") == every[-4:])
        await asyncio.sleep(0.3)
        assert right.props("right")["cells"] == every[-2:]
