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

import pytest
from _support import fixed
from _support.made import MADE
from _support.plane import SLOW, SRC, Tab, do, ran, running, started, until

import nu
import nuspace
from nu.lang import wire
from nuspace.shapes import ROOT, Space
from nuspace.shapes.state import State
from nuspace.web.refs.plane import here
from nuverse.plane import (
    PRESETS,
    BoardPlane,
    ChatPlane,
    DocPlane,
    ListPlane,
    Plane,
    arrangement,
    executors,
    membership,
    viewport,
)
from nuverse.plane.arrangement import LayoutState
from nuverse.progs.blocks import own_process
from nuverse.progs.parallel import serve


#: On both backends: in memory, and the space's sqlite files.
STORES = ("memory", "sqlite")

#: What the browser names a cell it asks for, until the prog answers with its id.
TOKEN = "t1"  # noqa: S105


def cell(c: str) -> dict:
    return {"kind": "cell", "cell": c}


def strip(*columns: list[str]) -> dict:
    share = 1 / len(columns)
    return {"kind": "strip", "columns": [{"cells": c, "share": share} for c in columns]}


@pytest.fixture
async def p(store) -> str:
    """Plane ``p``, cells ``a`` and ``b``, and a started run of it: the run's id."""
    await do(store, fixed.plane(ROOT, serve.async_.SOURCE, id="p", name="p"))
    await do(store, fixed.cell("p", SRC, id="a") >> fixed.cell("p", SRC, id="b"))
    return await started(store)


def rows() -> nu.Nu:
    """Layout's rows on ``p``."""
    return nuspace.Cell.from_id("p").state(LayoutState).layout


def removed() -> nu.Nu:
    """The removed cells Layout's rows on ``p`` keep at their spots."""
    return nuspace.Cell.from_id("p").state(LayoutState).removed.fallback([])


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
    assert all(
        issubclass(DocPlane, m)
        for m in (arrangement.Layout, membership.Add, membership.Remove, viewport.Scroll)
    )
    assert all(
        issubclass(ListPlane, m)
        for m in (arrangement.List, membership.Add, membership.Remove, viewport.Scroll)
    )
    assert issubclass(ChatPlane, arrangement.List) and issubclass(ChatPlane, membership.Add)
    assert not issubclass(ChatPlane, membership.Remove)
    assert isinstance(ChatPlane.executor, executors.web.LazyList)
    assert isinstance(DocPlane.executor, executors.Supervise)


def test_a_source_carries_view_settings_given_at_install():
    src = DocPlane.source(width="board")
    assert src.endswith('out = DocPlane.build(width="board")\n')
    scope: dict = {}
    exec(src, scope)  # noqa: S102
    assert isinstance(scope["out"], nu.Nu)


def test_a_plane_of_ones_own_gets_a_shim_by_its_path():
    class Mine(Plane, arrangement.Layout):
        width = "full"

    assert Mine.NAME == f"{__name__}.{Mine.__qualname__}"
    assert "Plane" not in Plane.SOURCE


def test_two_arrangements_fail_at_build():
    class Both(Plane, arrangement.List, arrangement.Layout): ...

    with pytest.raises(TypeError, match="one arrangement"):
        Both.build()


@pytest.mark.parametrize("mixin", [membership.Add, membership.Remove])
def test_membership_without_an_arrangement_fails_at_build(mixin):
    class Loose(Plane, mixin): ...

    with pytest.raises(TypeError, match="need an arrangement"):
        Loose.build()


def test_an_executor_missing_its_mixins_fails_at_build():
    class NoList(Plane, arrangement.Layout, viewport.Scroll):
        executor = executors.web.lazy_list()

    with pytest.raises(TypeError, match="needs List"):
        NoList.build()
    with pytest.raises(TypeError, match="needs List"):
        DocPlane.build(executor=executors.web.lazy_list())


def test_a_plane_with_no_mixins_builds():
    assert isinstance(Plane.build(), nu.Nu)


async def test_a_presets_own_reactions_run_beside_its_mixins_on_a_tab(store, p):
    heard: list = []

    @nu.host(base=nu.lang.ScalarAction, mutates=frozenset({0}))
    def kept(e):
        heard.append(e)

    class Own(Plane, arrangement.List, viewport.Scroll):
        @classmethod
        def reactions(cls, ref):
            return [nu.ReactEvery(ref.viewport.on_scrolled(), lambda e: kept(e))]

    class Below(Own):
        """Adds nothing: Own's reactions still run, once."""

    tab = Tab()
    async with running(store, p, Below.build(), tab):
        await until(lambda: tab.ids() == ["a", "b"])
        await tab.heard("viewport.scrolled")
        tab.event("left", "viewport.scrolled", top=40, height=100, max=300)
        await until(lambda: len(heard) == 1)
        await asyncio.sleep(0.2)
    assert len(heard) == 1
    assert heard[0]["top"] == 40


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
    class Still(Plane, arrangement.List, membership.Add, viewport.Screen):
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
        running(store, await started(store), DocPlane.build(), right, "right"),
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
    assert vars(membership.Add)["reactions"].__get__(None, ListPlane)(ref) == []
    assert len(vars(membership.Add)["reactions"].__get__(None, DocPlane)(ref)) == 1


# --- List and lazy_list ---------------------------------------------------------------------


async def test_a_list_plane_paints_core_order_and_follows_a_move(store, p):
    tab = Tab()
    async with running(store, p, ListPlane.build(), tab):
        await until(lambda: tab.ids() == ["a", "b"])
        assert tab.ops()[0] == ("clear", {})
        await do(store, nuspace.cell.move(nuspace.Cell.from_id("a"), after="b"))
        await until(lambda: tab.ids() == ["b", "a"])
    assert "arrangement.rows" not in tab.props()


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


async def test_an_install_writes_its_first_rows_with_the_ids_its_cells_got(store, p):
    from nuspace.specs import PlaneSpec
    from nuverse import installs

    rows_named = [strip(["one"], ["two"]), cell("three")]
    cells = (("one", SRC), ("two", SRC), ("three", SRC))
    spec = PlaneSpec(
        "rowed", "Rowed", install=installs.plane(DocPlane, cells=cells, rows=rows_named)
    )
    await store.run(spec.install(spec, parent="p", id_into=MADE))
    made = await store.read(MADE)
    ids = await store.read(Space.indexes.by_name[made].ids.extract())
    want = [strip([ids["one"]], [ids["two"]]), cell(ids["three"])]
    assert await store.read(nuspace.Cell.from_id(made).state(LayoutState).layout) == want


async def test_reflow_lays_the_rows_out_by_the_width_the_browser_reports(store, p):
    class Board(Plane, arrangement.Layout, viewport.Screen):
        @classmethod
        def reactions(cls, ref):
            return [arrangement.reflow(ref, ((0, 1), (720, 2)))]

    await do(store, fixed.cell("p", SRC, id="c"))
    tab = Tab()
    async with running(store, p, Board.build(), tab):
        await until(
            lambda: tab.props().get("arrangement.rows") == [cell("a"), cell("b"), cell("c")]
        )
        await tab.heard("viewport.resized")
        tab.event("left", "viewport.resized", w=1000, h=600)
        await until(lambda: tab.props().get("arrangement.rows") == [strip(["a"], ["b"]), cell("c")])
        # A new cell joins the grid at the same width; narrow, one to a row.
        await do(store, fixed.cell("p", SRC, id="d"))
        await until(
            lambda: (
                tab.props().get("arrangement.rows") == [strip(["a"], ["b"]), strip(["c"], ["d"])]
            )
        )
        tab.event("left", "viewport.resized", w=500, h=600)
        await until(lambda: tab.props().get("arrangement.rows") == [cell(c) for c in "abcd"])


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
