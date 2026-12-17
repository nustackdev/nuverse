"""nudemos.headless: jobs made, kept under the supervisor, stopped and restarted, on a real store.

No kernel runs here: the records are what is checked, and the test plays the
kernel's and the supervisor's side where a run has to exist.
"""

from __future__ import annotations

import pytest
from _support.made import MADE

import nu
import nuspace
import nuspace.kernel
import nustd.kv
from nu.lang import UNSET
from nudemos import headless
from nuspace import Space
from nuverse.progs import parallel
from nuverse.system_planes import supervisor


async def _job(store) -> str:
    """A job under root, ``/.init`` and the supervisor installed first, as a space has them. Its id."""
    cells = [("run", "def out(cell):\n    return None\n")]
    sup = supervisor.PLANE
    await store.run(
        nuspace.kernel.init.ensure()
        >> sup.install(sup, parent=UNSET, name=UNSET, id_into=UNSET, name_into=UNSET)
    )
    made = headless.make(parent="root", name="job", spec="demo_job", cells=cells, id_into=MADE)
    return await store.made(made)


async def _policy(store, pid: str) -> object:
    return await store.read(supervisor.supervised()[pid].policy)


async def test_a_job_is_a_plane_with_its_cells_and_no_web_row(store):
    j = await _job(store)
    row = await store.read(Space.nodes[j].extract())
    assert (row["kind"], row["prog"], row["spec"], row["fabrics"]) == (
        "plane",
        parallel.once.multiproc.SOURCE,
        "demo_job",
        [],
    )
    assert await store.read(Space.entries["root"].children[j].name) == "job"
    # The cell's id is minted, and found by its name in the plane.
    run = await store.read(headless.cell_of(j, "run"))
    assert await store.read(nuspace.plane.children(j)) == [run]
    cell = await store.read(Space.nodes[run].extract())
    assert (cell["kind"], cell["fabrics"]) == ("cell", [])
    assert await store.read(nuspace.cell.title(nuspace.Cell.from_id(run))) == "run"
    from nu.lang import is_null

    assert is_null(await store.read(headless.cell_of(j, "nope")))


def test_a_job_refuses_two_cells_under_one_name():
    cells = [("run", "a"), ("run", "b")]
    with pytest.raises(ValueError, match="repeat"):
        headless.make(parent="root", name="job", spec="demo_job", cells=cells)


async def test_a_job_takes_a_free_name_and_the_prog_it_is_given(store):
    await _job(store)
    k = await store.made(
        headless.make(
            parent="root",
            name="job",
            spec="demo_job",
            cells=[],
            prog=parallel.serve.async_.SOURCE,
            id_into=MADE,
        )
    )
    # "job" is taken in root: the second is named by its id.
    assert await store.read(nuspace.cell.title(nuspace.Cell.from_id(k))) == k
    assert await store.read(Space.nodes[k].prog) == parallel.serve.async_.SOURCE


class Held(nu.Shape):
    """Where :func:`headless.kept` keeps the id, in root's state."""

    job = nustd.kv.StrRef.slot()


async def test_kept_makes_a_plane_only_while_its_slot_holds_no_id(store):
    held = nuspace.Cell.from_id("root").state(Held).job

    def make(into):
        return headless.make(parent="root", name="job", spec="demo_job", cells=[], id_into=into)

    made = headless.kept(held, make)
    await store.run(made)
    j = await store.read(held)
    assert await store.read(Space.nodes[j].spec) == "demo_job"
    await store.run(made)
    assert await store.read(Space.indexes.by_spec["demo_job"].ids.extract()) == {j: True}
    await store.do(nuspace.cell.remove(nuspace.Cell.from_id(j)))
    # Removed stays removed: the slot still holds its id.
    await store.run(made)
    assert await store.read(held) == j
    assert await store.read(Space.indexes.by_spec["demo_job"].ids.extract()) == {j: True}


async def test_supervise_is_make_sure_and_takes_the_new_policy(store):
    j = await _job(store)
    await store.run(headless.supervise(j))
    await store.run(headless.supervise(j))
    assert await _policy(store, j) == supervisor.ON_FAILURE
    await store.run(headless.supervise(j, supervisor.ALWAYS, 5.0))
    assert await _policy(store, j) == supervisor.ALWAYS
    assert await store.read(supervisor.supervised()[j].delay) == 5.0


async def test_unsupervise_stops_the_run_the_supervisor_started(store):
    j = await _job(store)
    await store.run(headless.supervise(j))
    run = await store.made(
        nuspace.atomic(nuspace.run.add(nuspace.Cell.from_id(j), by=supervisor.BY, into=MADE))
    )
    # Running, as the kernel would have it: a stop of a pending run revokes it at once instead.
    await store.made(nuspace.atomic(nuspace.run.begin(run, version=1, ran="", into=MADE)))
    await store.do(supervisor.supervised()[j].run.set(run))
    assert await store.read(headless.live(j)) is True
    await store.run(headless.unsupervise(j))
    assert await store.read(supervisor.supervised().contains(j)) is False
    row = Space.runs[run]
    assert await store.read(row.stopped_at.exists()) is True
    assert await store.read(row.kill_at.exists()) is True
    # Not supervised is fine.
    await store.run(headless.unsupervise(j))


async def test_restart_is_a_new_attempt_of_the_same_run(store):
    j = await _job(store)
    await store.run(headless.supervise(j))
    run = await store.made(
        nuspace.atomic(nuspace.run.add(nuspace.Cell.from_id(j), by=supervisor.BY, into=MADE))
    )
    await store.do(supervisor.supervised()[j].run.set(run))
    # The kernel's side: an attempt running under the token it was asked with.
    await store.made(nuspace.atomic(nuspace.run.begin(run, version=1, ran="", into=MADE)))
    await store.run(headless.restart(j, supervisor.ALWAYS, 1.0))
    # The token moved, so the kernel cancels the attempt and begins a new one on this Run.
    row = Space.runs[run]
    assert await store.read(row.token) != ""
    assert await store.read(supervisor.supervised()[j].run) == run
    assert await store.read(Space.run_indexes.history[j].ids.keys().to_list()) == [run]
    assert await _policy(store, j) == supervisor.ALWAYS


async def test_restart_brings_an_ended_run_back(store):
    j = await _job(store)
    await store.run(headless.supervise(j))
    run = await store.made(
        nuspace.atomic(nuspace.run.add(nuspace.Cell.from_id(j), by=supervisor.BY, into=MADE))
    )
    await store.do(supervisor.supervised()[j].run.set(run))
    await store.do(nuspace.run.stop(run))
    assert await store.read(headless.live(j)) is False
    await store.run(headless.restart(j))
    assert await store.read(Space.runs[run].state) == "pending"
    assert await store.read(headless.live(j)) is True
    assert await store.read(supervisor.supervised()[j].run) == run


async def test_live_is_false_for_a_plane_not_there(store):
    assert await store.read(headless.live("nowhere")) is False
    j = await _job(store)
    assert await store.read(headless.live(j)) is False
