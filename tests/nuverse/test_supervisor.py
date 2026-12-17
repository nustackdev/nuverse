"""The supervisor, moved here from nuspace: its spec and install tree, its ops, its driver.

The store tests run its ops on a bare store and read back what they wrote.
The driver tests run one space for the module, opened the way a host opens
one: the kernel up, ``/.init`` seeded, the supervisor installed through its
spec's install tree, ``opened_at`` stamped, then init's run asked for. init
brings the supervisor up; every test makes its own planes and polls the
store until the driver has acted.
"""

from __future__ import annotations

import asyncio
import time

import pytest
import pytest_asyncio
from _support.kernel import RAISES, SET_42, Kernel, cell_of, ended, live, opened, prog
from _support.made import MADE

import nu
import nuspace
import nuverse
from nuspace.errors import Exists, Missing, Refused, Removed
from nuspace.kernel import init
from nuspace.shapes import EXIT_FAILED, EXIT_INTERRUPTED, EXIT_KILLED, EXIT_OK, ROOT, Space
from nuverse.progs import parallel
from nuverse.system_planes import supervisor


STORES = ("memory", "sqlite")

PROG = "def out():\n    return nu.Noop()\n"

#: A deadline for waits a loaded machine stretches. Met early, it costs nothing.
SLOW = 20.0

#: Fails, but only after long enough for the supervisor to have seen it live.
FAILS_LATE = prog('return nu.Delay(0.6) >> nu.Raise(nu.Str("boom"))')

#: What a space's init runs for the supervisor: ``/.init`` seeded, then its spec's install tree.
INSTALLED = init.ensure() >> supervisor.PLANE.install(supervisor.PLANE)

module_loop = pytest.mark.asyncio(loop_scope="module")


def version(v: str) -> str:
    """Writes ``v`` to its state, then runs until stopped."""
    set_v = f'nuspace.atomic(nuspace.Cell.from_entry(nuspace.Here.cell).state(Tick).s.set("{v}"))'
    return prog(f"return {set_v} >> nu.ForeverDo(nu.Delay(0.05))")


async def made_plane(store, **kwargs) -> str:
    return await store.made(nuspace.atomic(nuspace.plane.add(ROOT, PROG, id_into=MADE, **kwargs)))


async def installed(store) -> None:
    await store.run(INSTALLED)


# --- the spec and its install tree ----------------------------------------------------------


def test_the_supervisor_is_a_dot_named_autoseed_spec_of_nuverse():
    ext = nuverse.extension()
    assert supervisor.PLANE in ext.planes
    assert ext.planes[0].name == "empty"
    assert supervisor.PLANE.name == supervisor.NAME == ".supervisor"
    assert supervisor.PLANE.autoseed is True


async def test_its_install_tree_adds_it_once_under_root_and_boots_it(store):
    await installed(store)
    pid = await store.read(init.plane_named(supervisor.NAME))
    assert await store.read(Space.nodes[pid].kind) == "plane"
    node = await store.read(Space.nodes[pid].extract())
    assert (node["system"], node["prog"], node["spec"]) == (
        True,
        parallel.serve.async_.SOURCE,
        "nuverse..supervisor",
    )
    (main,) = await store.read(nuspace.plane.children(pid))
    assert await store.read(Space.nodes[main].prog) == supervisor.CELL
    assert await store.read(nu.list(init.boot_list().keys())) == [pid]
    assert await store.read(supervisor.supervised().extract()) == {}
    assert await store.read(supervisor.plane_id()) == pid
    # Safe to run again, and a placement asked of it changes nothing: one per space, under root.
    await installed(store)
    await store.run(supervisor.PLANE.install(supervisor.PLANE, parent=ROOT, name="elsewhere"))
    assert await store.read(init.plane_named(supervisor.NAME)) == pid
    assert await store.read(nuspace.plane.children(pid)) == [main]
    # A system plane: not removable.
    with pytest.raises(Refused):
        await store.run(nuspace.atomic(nuspace.cell.remove(nuspace.Cell.from_id(pid))))


# --- ops ------------------------------------------------------------------------------------


async def test_supervise_and_unsupervise(store):
    await installed(store)
    p = await made_plane(store)
    row = supervisor.supervised()[p]
    await store.run(nuspace.atomic(supervisor.supervise(p, policy=supervisor.ON_FAILURE)))
    assert await store.read(row.extract()) == {"policy": supervisor.ON_FAILURE}
    with pytest.raises(Exists):
        await store.run(nuspace.atomic(supervisor.supervise(p, policy=supervisor.ALWAYS)))
    await store.run(
        nuspace.atomic(supervisor.supervise(p, policy=supervisor.ALWAYS, delay=2.5, exists_ok=True))
    )
    assert await store.read(row.extract()) == {"policy": supervisor.ALWAYS, "delay": 2.5}
    # Back to the backoff: the delay goes.
    await store.run(
        nuspace.atomic(supervisor.supervise(p, policy=supervisor.ON_FAILURE, exists_ok=True))
    )
    assert await store.read(row.extract()) == {"policy": supervisor.ON_FAILURE}
    await store.run(nuspace.atomic(supervisor.unsupervise(p)))
    assert await store.read(row.exists()) is False
    with pytest.raises(Missing):
        await store.run(nuspace.atomic(supervisor.unsupervise(p)))
    await store.run(nuspace.atomic(supervisor.unsupervise(p, missing_ok=True)))


async def test_a_supervised_plane_is_held_at_init_and_released_after(store):
    """init leaves a supervised plane to the supervisor: held, its boot list entry left as it is."""
    await installed(store)
    p = await made_plane(store)
    await store.run(nuspace.atomic(init.boot(p)))
    await store.run(nuspace.atomic(supervisor.supervise(p, policy=supervisor.ALWAYS)))
    assert await store.read(init.held_list().extract()) == {p: True}
    assert await store.read(init.boot_list()[p]) is True
    await store.run(nuspace.atomic(supervisor.unsupervise(p)))
    assert await store.read(init.held_list().extract()) == {}
    assert await store.read(init.boot_list()[p]) is True
    await store.run(nuspace.atomic(supervisor.supervise(p, policy=supervisor.ALWAYS)))
    await store.run(nuspace.atomic(supervisor.unsupervise(p, missing_ok=True)))
    assert await store.read(init.held_list().extract()) == {}


async def test_supervise_forgets_a_run_that_is_over(store):
    """A plane its policy left down comes up again: supervising it asks for it to run."""
    await installed(store)
    p = await made_plane(store)
    run = await store.made(nuspace.atomic(nuspace.run.add(nuspace.Cell.from_id(p), into=MADE)))
    row = supervisor.supervised()[p]
    await store.run(
        nuspace.atomic(supervisor.supervise(p, policy=supervisor.ON_FAILURE) >> row.run.set(run))
    )
    await store.run(
        nuspace.atomic(supervisor.supervise(p, policy=supervisor.ON_FAILURE, exists_ok=True))
    )
    assert await store.read(row.run) == run
    await store.run(nuspace.atomic(nuspace.run.stop(run)))
    await store.run(
        nuspace.atomic(supervisor.supervise(p, policy=supervisor.ON_FAILURE, exists_ok=True))
    )
    assert await store.read(row.run.exists()) is False


async def test_supervise_refuses(store):
    await installed(store)
    with pytest.raises(Missing):
        await store.run(nuspace.atomic(supervisor.supervise("nope", policy=supervisor.ON_FAILURE)))
    p = await made_plane(store)
    with pytest.raises(Refused):
        await store.run(nuspace.atomic(supervisor.supervise(p, policy="sometimes")))
    with pytest.raises(Refused):
        await store.run(
            nuspace.atomic(supervisor.supervise(p, policy=supervisor.ON_FAILURE, delay=-1.0))
        )
    with pytest.raises(Refused):
        await store.run(nuspace.atomic(supervisor.supervise(p, policy=nu.Str("sometimes"))))
    await store.run(nuspace.atomic(nuspace.cell.remove(nuspace.Cell.from_id(p))))
    with pytest.raises(Removed):
        await store.run(nuspace.atomic(supervisor.supervise(p, policy=supervisor.ON_FAILURE)))


# --- the driver, with real carriers ---------------------------------------------------------


@pytest_asyncio.fixture(loop_scope="module", scope="module")
async def space():
    k = await opened("nuverse-supervisor", spares=2)
    await k.run(INSTALLED)
    await k.do(Space.info.opened_at.set(time.time()))
    await k.run(init.start())
    yield k
    await k.close()


async def runs_of(k: Kernel, plane: str) -> list[dict]:
    """Every run of a plane, oldest first."""
    ids = Space.run_indexes.history[plane].ids
    listed = await k.read(nu.If(ids.exists(), nu.list(ids.keys()), nu.Literal([])))
    return [await k.row(r) for r in listed]


async def until_runs(k: Kernel, plane: str, pred, timeout: float = SLOW) -> list[dict]:
    return await k.until(lambda: runs_of(k, plane), pred, timeout)


def first_cell(row: dict) -> dict:
    return row["cells"][0] if row.get("cells") else {}


def gaps(row: dict) -> list[float]:
    """The waits between one attempt of a Run ending and the next starting, from its ring."""
    ring = row.get("attempts") or []
    return [ring[i + 1][1] - ring[i][2] for i in range(len(ring) - 1)]


def exits(row: dict) -> list[str]:
    """Each past attempt's exit, oldest first."""
    return [e[3] for e in row.get("attempts") or []]


@module_loop
async def test_init_boots_the_supervisor(space):
    plane = init.plane_named(supervisor.NAME)
    (row,) = await until_runs(space, plane, lambda rs: rs and live(first_cell(rs[0])))
    assert row["by"] == init.BY


@module_loop
async def test_a_plane_booted_and_supervised_gets_one_run(space):
    """init leaves a supervised plane to the supervisor: one run in the open, not two."""
    p, _ = await space.plane(version("x"))
    await space.do(supervisor.supervise(p, policy=supervisor.ALWAYS) >> init.boot(p))
    (row,) = await until_runs(space, p, lambda rs: len(rs) == 1 and live(first_cell(rs[0])))
    assert row["by"] == supervisor.BY
    await asyncio.sleep(0.8)
    assert len(await runs_of(space, p)) == 1
    await space.do(supervisor.unsupervise(p) >> init.unboot(p))
    await space.do(nuspace.run.kill(row["id"]))


@module_loop
async def test_supervisor_restarts_a_failed_plane_in_place_with_backoff(space):
    """Each restart is a new attempt on the one Run: no new record, one ring entry per attempt."""
    p, _ = await space.plane(FAILS_LATE)
    await space.do(supervisor.supervise(p, policy=supervisor.ON_FAILURE))
    (row,) = await until_runs(space, p, lambda rs: len(rs) == 1 and len(exits(rs[0])) >= 3)
    await space.do(supervisor.unsupervise(p))
    assert row["by"] == supervisor.BY
    # The plane's own prog returns ok each time; its cell failing is its failed set, which on-failure reads.
    assert exits(row)[:3] == [EXIT_OK] * 3
    assert exits(first_cell(row))[:3] == [EXIT_FAILED] * 3
    # Lower bounds only: load stretches a wait but never shortens one.
    first, second = gaps(row)[:2]
    assert first >= supervisor.BACKOFF_START
    assert second >= 2 * supervisor.BACKOFF_START
    # Unsupervised: an attempt going is left alone, nothing starts after it.
    (row,) = await until_runs(space, p, lambda rs: all(ended(r) for r in rs))
    await asyncio.sleep(1.0)
    (again,) = await runs_of(space, p)
    assert len(exits(again)) == len(exits(row))


@module_loop
async def test_supervisor_on_failure_leaves_an_ok_plane_down(space):
    p, _ = await space.plane(SET_42)
    await space.do(supervisor.supervise(p, policy=supervisor.ON_FAILURE))
    (row,) = await until_runs(space, p, lambda rs: len(rs) == 1 and ended(rs[0]))
    assert row["exit"] == EXIT_OK
    await asyncio.sleep(0.8)
    assert [len(exits(r)) for r in await runs_of(space, p)] == [1]
    # Supervised again, a new ask: then always restarts it after ok, in place, with the delay.
    await space.do(supervisor.supervise(p, policy=supervisor.ALWAYS, delay=0.4, exists_ok=True))
    rows = await until_runs(space, p, lambda rs: len(rs) == 2 and len(exits(rs[1])) >= 3)
    await space.do(supervisor.unsupervise(p))
    assert exits(rows[1])[:3] == [EXIT_OK] * 3
    assert all(g >= 0.4 for g in gaps(rows[1])[:2])


@module_loop
async def test_supervisor_leaves_runs_of_others_and_asked_ends_alone(space):
    p, _ = await space.plane(version("x"))
    await space.do(supervisor.supervise(p, policy=supervisor.ALWAYS))
    (mine,) = await until_runs(space, p, lambda rs: len(rs) == 1 and live(first_cell(rs[0])))
    theirs = await space.made(nuspace.run.add(nuspace.Cell.from_id(p), by="test", into=MADE))
    await space.do(nuspace.run.kill(theirs))
    await space.run_row(theirs, ended, SLOW)
    await space.do(nuspace.run.interrupt(mine["id"]))
    assert (await space.run_row(mine["id"], ended, SLOW))["exit"] == EXIT_INTERRUPTED
    await asyncio.sleep(0.8)
    assert [r["id"] for r in await runs_of(space, p)] == [mine["id"], theirs]
    await space.do(supervisor.unsupervise(p))


@module_loop
async def test_supervisor_runs_a_plane_again_after_a_new_open(space):
    """A remembered Run ended in an earlier open (killed, say, or lost to reap) is restarted in place."""
    p, _ = await space.plane(version("x"))
    old = await space.made(nuspace.run.add(nuspace.Cell.from_id(p), by=supervisor.BY, into=MADE))
    await space.run_row(old, lambda x: live(first_cell(x)), SLOW)
    await space.do(nuspace.run.kill(old))
    assert (await space.run_row(old, ended, SLOW))["exit"] == EXIT_KILLED
    await space.do(Space.info.opened_at.set(time.time()))
    row = supervisor.supervised()[p]
    await space.do(supervisor.supervise(p, policy=supervisor.ON_FAILURE) >> row.run.set(old))
    (again,) = await until_runs(
        space, p, lambda rs: len(rs) == 1 and live(rs[0]) and live(first_cell(rs[0]))
    )
    assert (again["id"], exits(again)) == (old, [EXIT_KILLED])
    assert await space.read(row.run) == old
    await space.do(supervisor.unsupervise(p))
    await space.do(nuspace.run.kill(old))


@module_loop
async def test_supervisor_leaves_a_failed_cell_in_a_live_run(space):
    """Plane level: a cell failing while its plane's run goes on is not restarted."""
    p, (_, bad) = await space.plane(version("x"), RAISES)
    await space.do(supervisor.supervise(p, policy=supervisor.ON_FAILURE))

    def failed(rs: list[dict]) -> bool:
        return len(rs) == 1 and cell_of(rs[0], bad).get("exit") == EXIT_FAILED

    (row,) = await until_runs(space, p, failed)
    await asyncio.sleep(0.8)
    row = await space.row(row["id"])
    assert not ended(row)
    assert cell_of(row, bad)["exit"] == EXIT_FAILED
    assert len(await runs_of(space, p)) == 1
    await space.do(supervisor.unsupervise(p))
    await space.do(nuspace.run.kill(row["id"]))


@module_loop
async def test_a_supervised_plane_removed_with_its_parent_stays_down(space):
    """The arm follows its plane's chain: a removal above stops the run, and nothing restarts it."""
    outer, _ = await space.plane()
    p, _ = await space.plane(version("x"), parent=outer)
    await space.do(supervisor.supervise(p, policy=supervisor.ALWAYS))
    (mine,) = await until_runs(space, p, lambda rs: len(rs) == 1 and live(first_cell(rs[0])))
    await space.do(nuspace.cell.remove(nuspace.Cell.from_id(outer)))
    assert (await space.run_row(mine["id"], ended, SLOW))["exit"] == EXIT_INTERRUPTED
    await asyncio.sleep(0.8)
    assert [r["id"] for r in await runs_of(space, p)] == [mine["id"]]
    await space.do(supervisor.unsupervise(p))
