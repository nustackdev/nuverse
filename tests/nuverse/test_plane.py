"""``nuverse.plane``: plane progs built from a base, mixins and an executor, run over a tab with no socket.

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
    executors,
)
from nuverse.plane.executors.web import window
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


def rows() -> nu.Nu:
    """Layout's rows on ``p``."""
    return nuspace.Cell.from_id("p").state(LayoutState).layout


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


async def test_headless_a_lazy_list_supervises_every_cell(store, p):
    every = await _cells(store, 3)
    tab = Tab()
    async with running(store, p, Short.build(), tab, slot=None):
        assert await ran(store, p, every) == sorted(every)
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
        await until(lambda: "arrangement.rows" in tab.props())
    assert tab.writes()[0] == {"protocol": 2}
    props = tab.props()
    assert (props["view.width"], props["view.frame"], props["view.gutter"]) == ("doc", "full", True)
    assert (props["arrangement.kind"], props["arrangement.enabled"]) == ("layout", True)
    assert (props["membership.add.enabled"], props["membership.remove.enabled"]) == (True, True)
    assert (props["viewport.scroll.enabled"], props["viewport.screen.enabled"]) == (True, False)
    assert props["arrangement.rows"] == [cell("a"), cell("b")]
    assert not {"caps", "editable", "width", "layout"} & props.keys()


async def test_switches_are_class_attrs_and_off_for_mixins_not_in_the_line(store, p):
    class Still(Plane, List, Add, Screen):
        arrangement_enabled = False
        width = "full"

    tab = Tab()
    async with running(store, p, Still.build(), tab):
        await until(lambda: "arrangement.cells" in tab.props())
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
    assert await store.read(rows()) == [cell("b"), cell("c")]
    # Healed once each, painted once each: a heal's own write paints, nothing else does.
    painted = [w["arrangement.rows"] for w in tab.writes() if "arrangement.rows" in w]
    assert painted == [[cell("a"), cell("b")], [cell("a"), cell("b"), cell("c")], painted[-1]]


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
        await until(lambda: tab.props().get("arrangement.cells") == ["a", "b"])
        await do(store, nuspace.cell.move(nuspace.Cell.from_id("a"), after="b"))
        await until(lambda: tab.props().get("arrangement.cells") == ["b", "a"])
    assert "arrangement.rows" not in tab.props()


class Short(ChatPlane):
    """A chat plane with a window of two."""

    executor = executors.web.lazy_list(page=2)


async def _cells(store, n: int) -> list[str]:
    ids = [f"c{i}" for i in range(n)]
    await do(store, nu.Sequential(*(fixed.cell("p", SRC, id=c) for c in ids)))
    return ["a", "b", *ids]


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


def scrolled(tab: Tab, top: float, height: float = 100, tall: float = 400) -> None:
    tab.event("left", "viewport.scrolled", top=top, height=height, max=tall)


async def test_a_lazy_list_shows_its_window_and_grows_it_near_the_top(store, p):
    every = await _cells(store, 3)
    tab = Tab()
    async with running(store, p, Short.build(), tab):
        await until(lambda: tab.props().get("arrangement.cells") == every[-2:])
        assert tab.props()["view.frame"] == "bare"
        assert tab.sent("viewport.follow") == [{"mode": "bottom"}]
        # supervise keeps arms for the window only.
        assert await ran(store, p, every[-2:]) == sorted(every[-2:])
        await tab.heard("viewport.scrolled")
        # Far from the top: nothing grows.
        scrolled(tab, top=300)
        await asyncio.sleep(0.3)
        assert tab.props()["arrangement.cells"] == every[-2:]
        scrolled(tab, top=10)
        await until(lambda: tab.props().get("arrangement.cells") == every[-4:])
        # Sent before the grown window landed (same height): no double growth.
        scrolled(tab, top=5)
        await asyncio.sleep(0.3)
        assert tab.props()["arrangement.cells"] == every[-4:]
        # Landed (a new height), still near the top: one more page.
        scrolled(tab, top=5, tall=600)
        await until(lambda: tab.props().get("arrangement.cells") == every)
        assert await ran(store, p, every) == sorted(every)
        # A new cell lands in the window, at its end.
        await do(store, fixed.cell("p", SRC, id="n"))
        await until(lambda: tab.props().get("arrangement.cells", [])[-1:] == ["n"])


async def test_a_lazy_lists_window_is_its_runs_own(store, p):
    every = await _cells(store, 3)
    left, right = Tab(), Tab()
    async with (
        running(store, p, Short.build(), left, "left"),
        running(store, await another(store), Short.build(), right, "right"),
    ):
        await left.heard("viewport.scrolled", "left")
        scrolled(left, top=0)
        await until(lambda: left.props("left").get("arrangement.cells") == every[-4:])
        await asyncio.sleep(0.3)
        assert right.props("right")["arrangement.cells"] == every[-2:]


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
