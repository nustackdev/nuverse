"""The reactions, moved here from nuspace: their spec and install tree, their ops, their driver.

The store tests run the ops on a bare store and read back what they wrote.
The driver tests run one space for the module, opened the way a host opens
one: the kernel up, ``/.init`` seeded, the reactions installed through
their spec's install tree, ``opened_at`` stamped, then init's run asked
for. init brings the reactions plane up; every test makes its own planes
and polls the store until a reaction has acted.
"""

from __future__ import annotations

import asyncio
import itertools
import tempfile
import time

import pytest
import pytest_asyncio
from _support import fixed
from _support.kernel import SET_42, Kernel, cell_of, ended, live, opened, prog
from _support.made import MADE

import nu
import nuspace
import nuverse
from nu.meta import ConstructionError
from nuspace.errors import Missing, Refused, Removed
from nuspace.kernel import init
from nuspace.shapes import EXIT_OK, ROOT, Space, State
from nuspace.utils.tree import parent_of, stamped
from nuverse.progs import parallel
from nuverse.system_planes import reactions


STORES = ("memory", "sqlite")

PROG = "def out():\n    return nu.Noop()\n"

#: A deadline for waits a loaded machine stretches. Met early, it costs nothing.
SLOW = 20.0

#: What a space's init makes of them: ``/.init``, then the reactions' install tree.
INSTALLED = init.ensure() >> reactions.PLANE.install(reactions.PLANE)

IMPORTS = ("from _support.contents import Note as Box",)

CHANGE = 'nuspace.Cell.from_id("watched").state(Box).body.on_change()'

module_loop = pytest.mark.asyncio(loop_scope="module")


async def made_plane(store, **kwargs) -> str:
    return await store.made(nuspace.atomic(nuspace.plane.add(ROOT, PROG, id_into=MADE, **kwargs)))


async def named(store, name: str) -> str:
    """The id of root's child named ``name``."""
    return await store.read(init.plane_named(name))


async def cells_of(store, name: str) -> list[str]:
    """The cell ids of root's child named ``name``, in order."""
    return await store.read(nuspace.plane.children(init.plane_named(name)))


async def installed(store) -> None:
    await store.run(INSTALLED)


async def park(store) -> str:
    """The reactions plane's park cell: its first."""
    return (await cells_of(store, reactions.NAME))[0]


async def removed(store, cell: str) -> bool:
    return await store.read(stamped(parent_of(cell), cell))


# --- the spec and its install tree ---------------------------------------------------------------


def test_the_spec_is_dot_named_autoseed_and_runs_core_inproc_async():
    spec = reactions.PLANE
    assert (spec.name, spec.autoseed) == (".reactions", True)
    names = [p.name for p in nuverse.extension().planes]
    # Before the indexer and the pruner, whose install trees add a reaction each.
    assert names.index(".reactions") < names.index(".home-indexer") < names.index(".desk-pruner")


async def test_the_install_tree_adds_the_plane_once_boots_it_and_records_its_spec(store):
    await installed(store)
    pid = await named(store, reactions.NAME)
    node = await store.read(Space.nodes[pid].extract())
    assert (node["system"], node["prog"], node["spec"]) == (
        True,
        parallel.serve.async_.SOURCE,
        "nuverse..reactions",
    )
    assert await store.read(Space.nodes[await park(store)].prog) == reactions.PARK_PROG
    assert await store.read(nu.list(init.boot_list().keys())) == [pid]
    assert await store.read(reactions.registry().by_plane.extract()) == {}
    # Safe to run again, a placement ignored.
    await store.run(reactions.PLANE.install(reactions.PLANE, parent=ROOT, name="elsewhere"))
    assert await named(store, reactions.NAME) == pid
    assert await cells_of(store, reactions.NAME) == [await park(store)]
    assert await named(store, "elsewhere") == ""


async def test_the_reactions_plane_cannot_be_removed(store):
    await installed(store)
    pid = await named(store, reactions.NAME)
    with pytest.raises(Refused):
        await store.run(nuspace.atomic(nuspace.cell.remove(nuspace.Cell.from_id(pid))))


# --- ops, on a bare store ------------------------------------------------------------------


async def test_add_writes_a_reaction_cell_and_where_it_is_kept(store):
    await installed(store)
    p = await made_plane(store)
    r = await store.made(reactions.add(CHANGE, p, imports=IMPORTS, into=MADE))
    cell = await store.read(Space.nodes[r].extract())
    assert (await store.read(parent_of(r)), cell["fabrics"]) == (
        await named(store, reactions.NAME),
        [],
    )
    assert await store.read(nuspace.cell.title(nuspace.Cell.from_id(r))) == r
    assert f"react(\n        {CHANGE},\n        PLANE,\n        REACTION,\n    )" in cell["prog"]
    assert "nuspace.utils" not in cell["prog"]
    assert f"PLANE = {p!r}" in cell["prog"]
    assert "REACTION = here_id()" in cell["prog"]
    assert IMPORTS[0] in cell["prog"]
    assert await cells_of(store, reactions.NAME) == [await park(store), r]
    assert await store.read(State.nodes[r].extract()) == {"plane": p}
    assert await store.read(reactions.registry().by_plane[p].ids.extract()) == {r: True}
    # Additive: the same pair twice is two reactions.
    again = await store.made(reactions.add(CHANGE, p, imports=IMPORTS, into=MADE))
    assert again != r
    assert set(await store.read(reactions.registry().by_plane[p].ids.extract())) == {r, again}


@pytest.mark.parametrize(
    ("change", "imports"),
    [("not python (", ()), (CHANGE, ()), (CHANGE, ("from nowhere import Box",))],
)
async def test_add_refuses_source_that_does_not_load_and_writes_nothing(store, change, imports):
    await installed(store)
    p = await made_plane(store)
    with pytest.raises(ConstructionError):
        await store.run(reactions.add(change, p, imports=imports))
    assert await cells_of(store, reactions.NAME) == [await park(store)]
    assert await store.read(reactions.registry().by_plane[p].exists()) is False


async def test_add_refuses_a_missing_or_removed_plane(store):
    await installed(store)
    with pytest.raises(Missing):
        await store.run(reactions.add(CHANGE, "nope", imports=IMPORTS))
    p = await made_plane(store)
    await store.run(nuspace.atomic(nuspace.cell.remove(nuspace.Cell.from_id(p))))
    with pytest.raises(Removed):
        await store.run(reactions.add(CHANGE, p, imports=IMPORTS))
    assert await cells_of(store, reactions.NAME) == [await park(store)]


async def test_remove_takes_the_cell_and_its_entry(store):
    await installed(store)
    p = await made_plane(store)
    r = await store.made(reactions.add(CHANGE, p, imports=IMPORTS, into=MADE))
    await store.run(reactions.remove(r))
    assert await removed(store, r) is True
    assert await store.read(reactions.registry().by_plane[p].ids.extract()) == {}
    with pytest.raises(Missing):
        await store.run(reactions.remove(r))
    with pytest.raises(Missing):
        await store.run(reactions.remove("nope"))
    with pytest.raises(Missing):
        await store.run(reactions.remove(await park(store)))


async def test_clear_removes_every_reaction_of_a_plane(store):
    await installed(store)
    p, other = await made_plane(store), await made_plane(store)
    mine = [await store.made(reactions.add(CHANGE, p, imports=IMPORTS, into=MADE)) for _ in "ab"]
    kept = await store.made(reactions.add(CHANGE, other, imports=IMPORTS, into=MADE))
    # An entry naming no live reaction, as a crash between commits leaves: dropped.
    await store.run(nuspace.atomic(reactions.registry().by_plane[p].ids.set_item("gone", True)))
    await store.run(reactions.clear(p))
    assert all([await removed(store, r) for r in mine])
    assert await store.read(reactions.registry().by_plane[p].ids.extract()) == {}
    assert await removed(store, kept) is False
    # None is fine.
    await store.run(reactions.clear(p))
    await store.run(reactions.clear("never"))


# --- the driver, with real carriers ------------------------------------------------------------


@pytest_asyncio.fixture(loop_scope="module", scope="module")
async def space():
    k = await opened("nuverse-reactions", spares=2)
    await k.run(INSTALLED)
    await k.do(Space.info.opened_at.set(time.time()))
    await k.run(init.start())
    # init brings the reactions plane up: its park cell never ends.
    await until_runs(k, of(reactions.NAME), lambda rs: rs and live(first_cell(rs[0])))
    yield k
    await k.close()


async def open_space(name: str, *, data: str | None = None) -> Kernel:
    """A kernel open the way a host opens one: system planes made, ``opened_at`` stamped, init asked for."""
    k = await opened(name, data=data, spares=2)
    await k.run(INSTALLED)
    await k.do(Space.info.opened_at.set(time.time()))
    await k.run(init.start())
    return k


async def runs_of(k: Kernel, plane: str) -> list[dict]:
    """Every run of a plane, oldest first, as :meth:`Kernel.row` reads it. Test only."""
    ids = Space.run_indexes.history[plane].ids
    listed = await k.read(nu.If(ids.exists(), nu.list(ids.keys()), nu.Literal([])))
    return [await k.row(r) for r in listed]


async def until_runs(k: Kernel, plane: str, pred, timeout: float = SLOW) -> list[dict]:
    return await k.until(lambda: runs_of(k, plane), pred, timeout)


def version(v: str) -> str:
    """Writes ``v`` to its state, then runs until stopped."""
    set_v = f'nuspace.atomic(nuspace.Cell.from_entry(nuspace.Here.cell).state(Tick).s.set("{v}"))'
    return prog(f"return {set_v} >> nu.ForeverDo(nu.Delay(0.05))")


def first_cell(row: dict) -> dict:
    return row["cells"][0] if row.get("cells") else {}


def of(name: str) -> nu.Str:
    """The id of the system plane named ``name`` under root, as a term: one index read."""
    return init.plane_named(name)


WATCHED = "watched"

#: Runs to completion, long enough to land changes while it runs.
WORKS = prog(
    "return nu.Delay(0.6) >> nuspace.atomic(nuspace.Cell.from_entry(nuspace.Here.cell).state(Tick).n.set(1))"
)


def change_of(watched: str = WATCHED) -> str:
    """The change a reaction waits on, as source: the body of a watched plane's state."""
    return f'nuspace.Cell.from_id("{watched}").state(Box).body.on_change()'


def box(watched: str = WATCHED):
    from _support.contents import Note

    return nuspace.Cell.from_id(watched).state(Note)


async def watching(k: Kernel, watched: str = WATCHED) -> None:
    """``watched`` placed, a plane of its own, unless it is there: a state read finds a node."""
    placed = fixed.plane(ROOT, PROG, id=watched, name=watched)
    await k.do(nuspace.atomic(nu.IfDo(Space.nodes.contains(watched).not_(), placed)))


async def reacting(k: Kernel, watched: str, plane: str) -> str:
    """A reaction on ``watched`` that runs ``plane``, once its cell runs: its id."""
    await watching(k, watched)
    r = await k.made(reactions.add(change_of(watched), plane, imports=IMPORTS, into=MADE))
    rows = await until_runs(k, of(reactions.NAME), lambda rs: any(not ended(x) for x in rs))
    (host,) = [x for x in rows if not ended(x)]
    await k.run_row(host["id"], lambda x: live(cell_of(x, r)), SLOW)
    return r


async def poke(k: Kernel, watched: str, plane: str, value: str, runs: int) -> list[dict]:
    """Set ``watched``'s body until ``plane`` has ``runs`` runs: their rows.

    A reaction's cell run is live before its event flow listens, and a
    change landing in between is lost (event flows are best effort). So the
    first change after :func:`reacting` is repeated until one gets through.
    Each try waits long enough for its run to show, so a try never lands
    after the run it caused has ended.
    """
    deadline = time.monotonic() + SLOW
    for n in itertools.count():
        await k.do(box(watched).body.set(f"{value} {n}" if n else value))
        try:
            return await until_runs(k, plane, lambda rs: len(rs) >= runs, timeout=1.0)
        except AssertionError:
            if time.monotonic() > deadline:
                raise
    raise AssertionError("unreachable")


def no_overlap(rows: list[dict]) -> bool:
    """No two of the plane runs were up at once."""
    spans = sorted((r["started_at"], r["ended_at"]) for r in rows)
    return all(a[1] <= b[0] for a, b in itertools.pairwise(spans))


def all_ended(rows: list[dict]) -> bool:
    return bool(rows) and all(ended(r) for r in rows)


@module_loop
async def test_a_reaction_runs_its_plane_on_each_change_until_removed(space):
    p, _ = await space.plane(SET_42)
    await watching(space)
    r = await space.made(reactions.add(CHANGE, p, imports=IMPORTS, into=MADE))
    (host,) = [x for x in await runs_of(space, of(reactions.NAME)) if not ended(x)]
    await space.run_row(host["id"], lambda x: live(cell_of(x, r)), SLOW)
    await asyncio.sleep(0.3)
    assert await runs_of(space, p) == []
    await poke(space, WATCHED, p, "one", 1)
    (row,) = await until_runs(space, p, lambda rs: len(rs) == 1 and ended(rs[0]))
    assert (row["by"], row["exit"]) == (r, EXIT_OK)
    await space.do(box().body.set("two"))
    await until_runs(space, p, lambda rs: len(rs) == 2 and ended(rs[1]))
    await space.run(reactions.remove(r))
    await space.run_row(host["id"], lambda x: ended(cell_of(x, r)), SLOW)
    await space.do(box().body.set("three"))
    await asyncio.sleep(0.8)
    assert len(await runs_of(space, p)) == 2


@module_loop
async def test_a_burst_gives_one_run(space):
    """A burst of changes while idle: the first adds a run, the rest land while it is live and add nothing.

    A first poke makes sure the reaction listens (a change before it does is lost).
    """
    p, _ = await space.plane(WORKS)
    await reacting(space, "burst", p)
    await poke(space, "burst", p, "listening", 1)
    await until_runs(space, p, all_ended)
    for n in range(12):
        await space.do(box("burst").body.set(str(n)))
    landed = time.time()
    await until_runs(space, p, lambda rs: len(rs) >= 2 and all_ended(rs))
    await asyncio.sleep(1.5)
    rows = await runs_of(space, p)
    assert landed < rows[1]["ended_at"], "the burst outlasted the run: nothing to check"
    assert len(rows) == 2, rows


@module_loop
@pytest.mark.parametrize("changes", [1, 12])
async def test_changes_during_a_live_run_add_nothing(space, changes):
    """Changes landing mid run are skipped; the next change after it ends adds one, never two at once."""
    watched = f"during{changes}"
    p, _ = await space.plane(WORKS)
    r = await reacting(space, watched, p)
    await poke(space, watched, p, "first", 1)
    await until_runs(space, p, lambda rs: len(rs) == 1 and live(rs[0]))
    for n in range(changes):
        await space.do(box(watched).body.set(f"mid {n}"))
        await asyncio.sleep(0.02)
    (first,) = await until_runs(space, p, all_ended)
    await asyncio.sleep(1.0)
    assert len(await runs_of(space, p)) == 1
    await space.do(box(watched).body.set("after"))
    rows = await until_runs(space, p, lambda rs: len(rs) == 2 and all_ended(rs))
    assert rows[0]["id"] == first["id"]
    assert all(x["by"] == r for x in rows)
    assert no_overlap(rows), rows
    await asyncio.sleep(0.8)
    assert len(await runs_of(space, p)) == 2


@module_loop
async def test_never_two_runs_of_one_reaction_at_once(space):
    """Two reactions on one plane, changes landing on both: each one's runs never overlap."""
    p, _ = await space.plane(WORKS)
    one, two = await reacting(space, "one", p), await reacting(space, "two", p)
    for n in range(6):
        await space.do(box("one").body.set(str(n)) >> box("two").body.set(str(n)))
        await asyncio.sleep(0.3)
    await until_runs(space, p, lambda rs: len(rs) >= 4 and all_ended(rs))
    await asyncio.sleep(1.5)
    rows = await runs_of(space, p)
    assert all_ended(rows)
    assert {x["by"] for x in rows} == {one, two}
    for r in (one, two):
        mine = [x for x in rows if x["by"] == r]
        assert no_overlap(mine), mine
        # What it checks is the run it asked for last: one point read, no scan.
        assert await space.read(State.nodes[r].extract()) == {"plane": p, "run": mine[-1]["id"]}


@module_loop
async def test_a_run_by_someone_else_does_not_hold_a_reaction_back(space):
    p, _ = await space.plane(version("x"))
    r = await reacting(space, "theirs", p)
    theirs = await space.made(nuspace.run.add(nuspace.Cell.from_id(p), by="test", into=MADE))
    await space.run_row(theirs, lambda x: live(first_cell(x)), SLOW)
    await poke(space, "theirs", p, "go", 2)
    rows = await until_runs(space, p, lambda rs: len(rs) == 2 and live(first_cell(rs[1])))
    assert rows[1]["by"] == r
    assert not ended(await space.row(theirs))
    await space.run(reactions.remove(r))
    for x in rows:
        await space.do(nuspace.run.kill(x["id"]))


async def test_a_reaction_comes_back_at_the_next_open():
    """A reaction outlives its open: init boots the reactions plane, and the next change fires.

    A change made while the space was closed is not one: event flows are
    best effort, and no run comes of it.
    """
    data = tempfile.mkdtemp(prefix="nuspace-reopen-")
    name = "nuverse-reactions-reopen"
    k = await open_space(name, data=data)
    try:
        p, _ = await k.plane(SET_42)
        r = await reacting(k, "reopen", p)
    finally:
        await k.close()
    k = await open_space(name, data=data)
    try:
        # The reactions plane came back at boot, by init, with the reaction in it.
        host = await until_runs(k, of(reactions.NAME), lambda rs: any(live(x) for x in rs))
        (row,) = [x for x in host if live(x)]
        assert row["by"] == init.BY
        await k.run_row(row["id"], lambda x: live(cell_of(x, r)), SLOW)
        await asyncio.sleep(0.3)
        assert await runs_of(k, p) == []
        await poke(k, "reopen", p, "again", 1)
        (fired,) = await until_runs(k, p, lambda rs: len(rs) == 1 and ended(rs[0]))
        assert (fired["by"], fired["exit"]) == (r, EXIT_OK)
    finally:
        await k.close()
