"""The parallel progs with real carriers, headless: ``parallel.once.*`` and ``parallel.serve.*``.

One kernel for the module, on a throwaway space, with two spares: every
test makes its own plane on one of nuverse's parallel progs, writes what it
wants through ops, and polls the store until the dispatcher and the prog
have made it true. ``once`` runs each cell once and is over when all are;
``serve`` follows the cells and never ends on its own. The composition lives here (nuspace keeps only the
kernel contract), so the scenarios that need it are tested here: cells
run, one failing cell does not stop its siblings, a prog edit reloads one
cell, a cell added, restarted, stopped, removed or moved mid run, the env
reaching every child and a parent's override, a crash isolated to its
cell, interrupt and kill reaching a leaf in its own process, a child plane
left to its own run, and a kernel gone without a close leaving its started
runs ``lost`` to the next reap.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import time
from pathlib import Path

import pytest
import pytest_asyncio
from _support.kernel import (
    BLOCKS,
    CRASHES,
    FOREVER,
    PID,
    RAISES,
    READS_TAG,
    SET_42,
    Kernel,
    Tick,
    cell_of,
    ended,
    live,
    only_cell,
    opened,
    prog,
    texts,
)
from _support.kernel_selectors import Tagged
from _support.made import MADE

import nu
import nuspace
import nuspace.kernel
from nu.lang import is_null, wire
from nuspace.kernel import LEFT_OVER
from nuspace.selector import ordered
from nuspace.shapes import (
    EXIT_FAILED,
    EXIT_INTERRUPTED,
    EXIT_KILLED,
    EXIT_LOST,
    EXIT_OK,
    Space,
    State,
)
from nuverse import progs
from nuverse.progs import blocks
from nuverse.progs.parallel import once, serve


module_loop = pytest.mark.asyncio(loop_scope="module")

#: A deadline for waits a loaded machine stretches. Met early, it costs nothing.
SLOW = 20.0


def tick(cell: str) -> object:
    return nuspace.Cell.from_id(cell).state(Tick)


#: The module kernel's selectors: ``.tagged`` reads the run's env (``env["tag"]``).
SELECTORS = ordered([{".tagged": Tagged()}])


@pytest_asyncio.fixture(loop_scope="module", scope="module")
async def space():
    k = await opened("nuverse-progs", spares=2, selectors=SELECTORS)
    yield k
    await k.close()


async def live_cell(k: Kernel, r: str, cell: str) -> dict:
    return await k.run_row(r, lambda x: live(cell_of(x, cell)), SLOW)


async def all_live(k: Kernel, r: str, *cells: str) -> dict:
    return await k.run_row(r, lambda x: all(live(cell_of(x, c)) for c in cells), SLOW)


async def blocking(k: Kernel, cell: str) -> None:
    """Wait until a :data:`BLOCKS` cell wrote its state: from there its loop is held."""
    state = State.nodes[cell].extract()
    await k.until(lambda: k.read(state), lambda s: not is_null(s) and s.get("n") == 1, SLOW)


async def pid_of(k: Kernel, cell: str) -> int:
    """The process a :data:`PID` cell runs in, once it wrote it."""
    return await k.until(lambda: k.read(tick(cell).n.fallback(0)), bool, SLOW)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    with contextlib.suppress(OSError):
        return Path(f"/proc/{pid}/stat").read_text().split()[2] != "Z"
    return True


async def _all_gone(pids: list[int]) -> None:
    deadline = time.monotonic() + SLOW
    while any(_alive(pid) for pid in pids):
        assert time.monotonic() < deadline, f"still up: {[p for p in pids if _alive(p)]}"
        await asyncio.sleep(0.05)


def test_each_named_prog_names_itself_and_shims_its_module():
    assert progs.PROGS == {
        "parallel.once.async": once.async_.SOURCE,
        "parallel.once.multiproc": once.multiproc.SOURCE,
        "parallel.serve.async": serve.async_.SOURCE,
        "parallel.serve.multiproc": serve.multiproc.SOURCE,
    }
    for name, src in progs.PROGS.items():
        assert src.splitlines()[0] == f"# {name}"
        assert "from nuverse.progs.parallel import" in src
        assert ".prog()" in src
    # The composition is nuverse's: nuspace keeps the kernel contract only.
    assert not hasattr(nuspace, "supervise") and not hasattr(nuspace.kernel, "own_process")


def test_composition_terms_go_over_the_wire_to_a_carrier():
    terms = (blocks.supervise(), blocks.supervise(blocks.own_process), blocks.dispatch())
    named = (once.async_, once.multiproc, serve.async_, serve.multiproc)
    for term in (*terms, *(p.prog() for p in named)):
        assert isinstance(wire.loads(wire.dumps(term)), nu.Nu)


@pytest.mark.parametrize("kind", ["async", "mp"])
@module_loop
async def test_cells_run_and_the_run_ends_when_they_are_done(space, kind):
    p, (a, b) = await space.plane(SET_42, SET_42, kind=kind)
    r = await space.start(p, by="test")
    row = await space.run_row(r, ended, SLOW)
    assert (row["exit"], row["error"], row["by"]) == (EXIT_OK, "", "test")
    assert [c["key"] for c in row["cells"]] == sorted([a, b])
    assert all(c["exit"] == EXIT_OK for c in row["cells"])
    for cell in (a, b):
        assert await space.read(tick(cell).n) == 42


@pytest.mark.parametrize("kind", ["async", "mp"])
@module_loop
async def test_one_failing_cell_does_not_stop_its_siblings(space, kind):
    p, (steady, bad, ok) = await space.plane(FOREVER, RAISES, SET_42, kind=kind)
    r = await space.start(p)
    row = await space.run_row(
        r,
        lambda x: ended(cell_of(x, bad)) and ended(cell_of(x, ok)) and live(cell_of(x, steady)),
        SLOW,
    )
    assert (cell_of(row, bad)["exit"], cell_of(row, ok)["exit"]) == (EXIT_FAILED, EXIT_OK)
    assert "boom" in cell_of(row, bad)["error"]
    assert not ended(row)
    await space.do(nuspace.run.interrupt(r))
    row = await space.run_row(r, ended, SLOW)
    assert cell_of(row, steady)["exit"] == EXIT_INTERRUPTED
    # The Run's exit is its own prog's: the failed child is the parent's failed set.
    assert (row["exit"], row["failed_children"]) == (EXIT_INTERRUPTED, {bad: True})


@pytest.mark.parametrize("kind", ["serve", "serve_mp"])
@module_loop
async def test_a_prog_edit_reloads_only_that_cell(space, kind):
    p, (c, other) = await space.plane(FOREVER, FOREVER, kind=kind)
    r = await space.start(p)
    row = await all_live(space, r, c, other)
    first, sibling = cell_of(row, c), cell_of(row, other)
    await space.do(nuspace.cell.set_prog(c, FOREVER.replace("tick", "tock")))
    row = await space.run_row(r, lambda x: "tock" in texts(cell_of(x, c)), SLOW)
    second = cell_of(row, c)
    assert (second["version"], live(second)) == (first["version"] + 1, True)
    assert second["attempt"] != first["attempt"]
    assert cell_of(row, other)["attempt"] == sibling["attempt"]
    await space.do(nuspace.run.kill(r))
    row = await space.run_row(r, ended, SLOW)
    assert (row["exit"], cell_of(row, c)["exit"]) == (EXIT_KILLED, EXIT_KILLED)


@pytest.mark.parametrize("kind", ["async", "mp"])
@module_loop
async def test_a_kill_tears_the_run_and_its_processes_down(space, kind):
    p, (a, b) = await space.plane(PID, PID, kind=kind)
    r = await space.start(p)
    row = await all_live(space, r, a, b)
    pids = [row["carrier"]["pid"], await pid_of(space, a), await pid_of(space, b)]
    if kind == "mp":
        # parallel.once.multiproc: each cell in a process of its own, below the run's carrier.
        assert len(set(pids)) == 3
    else:
        # parallel.once.async: every cell in the run's one process.
        assert len(set(pids)) == 1
    await space.do(nuspace.run.kill(r))
    row = await space.run_row(r, ended, SLOW)
    assert row["exit"] == EXIT_KILLED
    assert [c["exit"] for c in row["cells"]] == [EXIT_KILLED, EXIT_KILLED]
    await _all_gone(pids)


@module_loop
async def test_interrupt_reaches_a_leaf_in_a_process_of_its_own(space):
    p, (leaf,) = await space.plane(PID, kind="mp")
    r = await space.start(p)
    await live_cell(space, r, leaf)
    mine = cell_of(await space.row(r), leaf)
    assert (mine["parent"], mine["node"], mine["parent_run"], mine["root"]) == (p, leaf, r, r)
    pid = await pid_of(space, leaf)
    assert pid not in (os.getpid(), (await space.row(r))["carrier"]["pid"])
    # Its own process records its carrier on the child Run, by the placement.
    assert cell_of(await space.row(r), leaf)["carrier"]["pid"] == pid
    await space.do(nuspace.run.interrupt(r))
    row = await space.run_row(r, ended, SLOW)
    assert (row["exit"], cell_of(row, leaf)["exit"]) == (EXIT_INTERRUPTED,) * 2
    await _all_gone([pid])


@module_loop
async def test_kill_reaches_a_leaf_and_a_blocked_sibling_in_processes_of_their_own(space):
    p, (stuck, leaf) = await space.plane(BLOCKS, PID, kind="mp")
    r = await space.start(p)
    await live_cell(space, r, leaf)
    await blocking(space, stuck)
    pid = await pid_of(space, leaf)
    await space.do(nuspace.run.kill(r))
    row = await space.run_row(r, ended, SLOW)
    assert row["exit"] == EXIT_KILLED
    assert (cell_of(row, leaf)["exit"], cell_of(row, stuck)["exit"]) == (EXIT_KILLED,) * 2
    await _all_gone([pid, row["carrier"]["pid"]])


async def test_a_restart_sweeps_started_runs_lost(tmp_path):
    """A kernel gone without a close: the next one reaps its started run lost, and runs go on."""
    data = str(tmp_path / "space")
    k = await opened("nuverse-crash", data=data, spares=0)
    p, (c,) = await k.plane(FOREVER, kind="mp")
    r = await k.start(p)
    await live_cell(k, r, c)
    q, _ = await k.plane(SET_42)
    await k.close()
    k = await opened("nuverse-crash", data=data, spares=0)
    try:
        row = await k.row(r)
        assert (row["exit"], row["error"]) == (EXIT_LOST, LEFT_OVER)
        assert only_cell(row)["exit"] in (EXIT_LOST, EXIT_INTERRUPTED)
    finally:
        await k.close()
    # A run asked for after the reopen starts on the plane made before it.
    k = await opened("nuverse-crash", data=data, spares=0)
    try:
        asked = await k.start(q, by="nav")
        row = await k.run_row(asked, ended, SLOW)
        assert (row["exit"], only_cell(row)["exit"], row["by"]) == (EXIT_OK, EXIT_OK, "nav")
    finally:
        await k.close()


# --- Moved from nuspace's kernel and system plane tests: what the composition does ------------


@pytest.mark.parametrize("kind", ["async", "mp"])
@module_loop
async def test_once_a_plane_with_no_cells_ends_at_once(space, kind):
    p, _ = await space.plane(kind=kind)
    r = await space.start(p)
    row = await space.run_row(r, ended, SLOW)
    assert (row["exit"], row["cells"]) == (EXIT_OK, [])


@pytest.mark.parametrize("kind", ["async", "mp"])
@module_loop
async def test_once_runs_the_cells_there_at_start_only(space, kind):
    """A cell added mid run is not followed: it waits for the next run."""
    p, (keep,) = await space.plane(FOREVER, kind=kind)
    r = await space.start(p)
    await live_cell(space, r, keep)
    added = await space.made(nuspace.cell.add(p, SET_42, id_into=MADE))
    await asyncio.sleep(0.5)
    assert added not in [c["key"] for c in (await space.row(r))["cells"]]
    await space.do(nuspace.run.kill(r))
    await space.run_row(r, ended, SLOW)


@pytest.mark.parametrize("kind", ["async", "mp"])
@module_loop
async def test_a_plane_runs_only_its_own_cells_not_its_child_planes(space, kind):
    """A child plane runs when it is opened or booted, not as part of its parent's run."""
    p, (own,) = await space.plane(SET_42, kind=kind)
    _, (inner,) = await space.plane(SET_42, parent=p, kind=kind)
    r = await space.start(p)
    row = await space.run_row(r, ended, SLOW)
    assert row["exit"] == EXIT_OK
    assert [c["key"] for c in row["cells"]] == [own]
    assert await space.read(tick(own).n) == 42
    assert is_null(await space.read(tick(inner).n))


@pytest.mark.parametrize("kind", ["serve", "serve_mp"])
@module_loop
async def test_serve_stays_live_with_no_cells_and_runs_one_added_later(space, kind):
    """An empty plane's run waits for its first cell; the cell's end is not the run's."""
    p, _ = await space.plane(kind=kind)
    r = await space.start(p)
    await space.run_row(r, lambda x: x.get("started_at") is not None, SLOW)
    await asyncio.sleep(0.5)
    assert not ended(await space.row(r))
    c = await space.made(nuspace.cell.add(p, SET_42, id_into=MADE))
    row = await space.run_row(r, lambda x: ended(cell_of(x, c)), SLOW)
    assert cell_of(row, c)["exit"] == EXIT_OK
    assert await space.read(tick(c).n) == 42
    await asyncio.sleep(0.5)
    assert not ended(await space.row(r))
    await space.do(nuspace.run.interrupt(r))
    row = await space.run_row(r, ended, SLOW)
    assert row["exit"] == EXIT_INTERRUPTED


@module_loop
async def test_a_cell_added_to_a_live_run_starts_in_it(space):
    p, (keep,) = await space.plane(FOREVER, kind="serve")
    r = await space.start(p)
    await live_cell(space, r, keep)
    c = await space.made(nuspace.cell.add(p, SET_42, id_into=MADE))
    row = await space.run_row(r, lambda x: ended(cell_of(x, c)), SLOW)
    assert cell_of(row, c)["exit"] == EXIT_OK
    assert await space.read(tick(c).n) == 42
    await space.do(nuspace.run.kill(r))
    await space.run_row(r, ended, SLOW)


@module_loop
async def test_a_restart_runs_one_cell_again(space):
    """A failed cell restarted and ok: the failure replaced, the run interrupted ends so."""
    p, (keep, c) = await space.plane(FOREVER, RAISES, kind="serve")
    r = await space.start(p)
    await space.run_row(r, lambda x: cell_of(x, c).get("exit") == EXIT_FAILED, SLOW)
    assert await space.read(Space.runs[r].failed_children.extract()) == {c: True}
    kept = cell_of(await live_cell(space, r, keep), keep)["attempt"]
    await space.do(nuspace.cell.set_prog(c, SET_42))
    await space.run_row(r, lambda x: cell_of(x, c).get("exit") == EXIT_OK, SLOW)
    assert await space.read(Space.runs[r].failed_children.extract()) == {}
    # A restart token alone runs it again, on the same prog and the same Run.
    held = cell_of(await space.row(r), c)
    before = held["attempt"]
    await space.do(nuspace.run.restart(held["id"]))
    row = await space.run_row(
        r, lambda x: cell_of(x, c)["attempt"] != before and ended(cell_of(x, c)), SLOW
    )
    assert (cell_of(row, c)["exit"], cell_of(row, c)["id"]) == (EXIT_OK, held["id"])
    # One ring entry per attempt: failed, ok after the edit, ok after the restart.
    assert [e[3] for e in cell_of(row, c)["attempts"]] == [EXIT_FAILED, EXIT_OK, EXIT_OK]
    assert cell_of(row, keep)["attempt"] == kept
    await space.do(nuspace.run.interrupt(r))
    row = await space.run_row(r, ended, SLOW)
    assert row["exit"] == EXIT_INTERRUPTED


@module_loop
async def test_a_stopped_cell_ends_and_stays_down_until_restarted(space):
    p, (a, b) = await space.plane(FOREVER, FOREVER, kind="serve")
    r = await space.start(p)
    row = await all_live(space, r, a, b)
    ra, rb = cell_of(row, a)["id"], cell_of(row, b)["id"]
    await space.do(nuspace.run.stop(ra))
    row = await space.run_row(r, lambda x: ended(cell_of(x, a)), SLOW)
    assert cell_of(row, a)["exit"] == EXIT_INTERRUPTED
    assert live(cell_of(row, b))
    await asyncio.sleep(0.5)
    assert ended(cell_of(await space.row(r), a))
    await space.do(nuspace.run.restart(ra))
    await live_cell(space, r, a)
    # Stopped and over, every cell: the run serves on, waiting.
    await space.do(nuspace.run.stop(ra) >> nuspace.run.stop(rb))
    await space.run_row(r, lambda x: ended(cell_of(x, a)) and ended(cell_of(x, b)), SLOW)
    await asyncio.sleep(0.5)
    assert not ended(await space.row(r))
    await space.do(nuspace.run.kill(r))
    await space.run_row(r, ended, SLOW)


@module_loop
async def test_a_removed_cell_gets_its_attempt_interrupted(space):
    p, (a, b) = await space.plane(FOREVER, FOREVER, kind="serve")
    r = await space.start(p)
    await all_live(space, r, a, b)
    await space.do(nuspace.cell.remove(nuspace.Cell.from_id(a)))
    row = await space.run_row(r, lambda x: ended(cell_of(x, a)), SLOW)
    assert cell_of(row, a)["exit"] == EXIT_INTERRUPTED
    assert live(cell_of(row, b))
    assert not ended(row)
    await space.do(nuspace.run.kill(r))
    await space.run_row(r, ended, SLOW)


@module_loop
async def test_a_removed_then_restored_cell_starts_again_by_membership_alone(space):
    p, (a, b) = await space.plane(FOREVER, FOREVER, kind="serve")
    r = await space.start(p)
    await all_live(space, r, a, b)
    await space.do(nuspace.cell.remove(nuspace.Cell.from_id(a)))
    row = await space.run_row(r, lambda x: ended(cell_of(x, a)), SLOW)
    gone = cell_of(row, a)["attempt"]
    born = await space.read(nuspace.Space.nodes[a].prog_version)
    await space.do(nuspace.cell.restore(nuspace.Cell.from_id(a)))
    # A restore writes no node: only supervise's membership arm can start it again.
    row = await space.run_row(
        r, lambda x: live(cell_of(x, a)) and cell_of(x, a)["attempt"] != gone, SLOW
    )
    assert await space.read(nuspace.Space.nodes[a].prog_version) == born
    assert live(cell_of(row, b))
    await space.do(nuspace.run.kill(r))
    await space.run_row(r, ended, SLOW)


@module_loop
async def test_a_transferred_cell_gets_its_attempt_on_the_old_plane_interrupted(space):
    p, (a, b) = await space.plane(FOREVER, FOREVER, kind="serve")
    q, _ = await space.plane()
    r = await space.start(p)
    await all_live(space, r, a, b)
    await space.do(nuspace.cell.transfer(nuspace.Cell.from_id(a), q))
    row = await space.run_row(r, lambda x: ended(cell_of(x, a)), SLOW)
    assert cell_of(row, a)["exit"] == EXIT_INTERRUPTED
    assert live(cell_of(row, b))
    await space.do(nuspace.run.kill(r))
    await space.run_row(r, ended, SLOW)


async def classed(k: Kernel, plane: str, prog: str, *classes: str) -> str:
    """A cell of ``plane`` with ``classes``: its id."""
    return await k.made(nuspace.cell.add(plane, prog, classes=list(classes), id_into=MADE))


@pytest.mark.parametrize("kind", ["async", "mp"])
@module_loop
async def test_the_runs_env_reaches_every_child_wherever_it_runs(space, kind):
    p, _ = await space.plane(kind=kind)
    a = await classed(space, p, READS_TAG, "tagged")
    b = await classed(space, p, READS_TAG, "tagged")
    r = await space.start(p, env={"tag": "inner"})
    row = await space.run_row(r, ended, SLOW)
    assert row["exit"] == EXIT_OK, row
    assert await space.read(tick(a).s) == "inner"
    assert await space.read(tick(b).s) == "inner"


@module_loop
async def test_a_parent_overrides_part_of_the_env_for_its_children(space):
    prog = "\n".join(
        [
            "import nu",
            "from nuverse.progs.blocks import dispatch",
            "out = dispatch(env={'tag': 'over'})",
        ]
    )
    p, _ = await space.plane(prog=prog)
    c = await classed(space, p, READS_TAG, "tagged")
    r = await space.start(p, env={"tag": "inner", "other": {"x": 1}})
    assert (await space.run_row(r, ended, SLOW))["exit"] == EXIT_OK
    assert await space.read(tick(c).s) == "over"


@module_loop
async def test_mp_a_crash_ends_only_that_attempt(space):
    p, (steady, crash) = await space.plane(FOREVER, CRASHES, kind="mp")
    r = await space.start(p)
    row = await space.run_row(r, lambda x: ended(cell_of(x, crash)), SLOW)
    gone = cell_of(row, crash)
    assert gone["exit"] == EXIT_FAILED
    assert gone["error"].startswith("Worker exited")
    row = await live_cell(space, r, steady)
    assert not ended(row)
    await space.do(nuspace.run.kill(r))
    assert (await space.run_row(r, ended, SLOW))["exit"] == EXIT_KILLED


def version(v: str) -> str:
    """Writes ``v`` to its state, then runs until stopped."""
    set_v = f'nuspace.atomic(nuspace.Cell.from_entry(nuspace.Here.cell).state(Tick).s.set("{v}"))'
    return prog(f"return {set_v} >> nu.ForeverDo(nu.Delay(0.05))")


@module_loop
async def test_an_edit_reruns_a_rewritten_cell_and_a_new_cell_runs(space):
    """What the reload plane did, now the plane prog's reconcile: the same child Run, a new attempt."""
    p, (c,) = await space.plane(version("v1"), kind="serve")
    r = await space.start(p, by="test")
    old = only_cell(await space.run_row(r, lambda x: live(cell_of(x, c)), SLOW))
    await space.do(nuspace.cell.set_prog(c, version("v2"), fabrics=[]))
    row = await space.run_row(
        r, lambda x: cell_of(x, c).get("version") == 2 and live(cell_of(x, c)), SLOW
    )
    new = cell_of(row, c)
    assert (new["id"], new["attempt"] != old["attempt"]) == (old["id"], True)
    state = State.nodes[c].extract()
    await space.until(lambda: space.read(state), lambda s: not is_null(s) and s.get("s") == "v2")
    added = await space.made(nuspace.cell.add(p, SET_42, fabrics=[], id_into=MADE))
    row = await space.run_row(r, lambda x: ended(cell_of(x, added)), SLOW)
    assert cell_of(row, added)["exit"] == EXIT_OK
    await space.do(nuspace.run.kill(r))
    await space.run_row(r, ended, SLOW)


@module_loop
async def test_an_edit_runs_again_a_cell_whose_attempt_ended(space):
    """A cell that drew and returned, in a run kept live by another, runs again on an edit."""
    p, (keeps, single) = await space.plane(version("v1"), SET_42, kind="serve")
    r = await space.start(p, by="test")
    row = await space.run_row(
        r, lambda x: ended(cell_of(x, single)) and live(cell_of(x, keeps)), SLOW
    )
    kept = cell_of(row, keeps)["attempt"]
    seven = prog(
        "return nuspace.atomic(nuspace.Cell.from_entry(nuspace.Here.cell).state(Tick).n.set(7))"
    )
    await space.do(nuspace.cell.set_prog(single, seven, fabrics=[]))
    row = await space.run_row(
        r, lambda x: cell_of(x, single).get("version") == 2 and ended(cell_of(x, single)), SLOW
    )
    assert cell_of(row, single)["exit"] == EXIT_OK
    assert cell_of(row, keeps)["attempt"] == kept
    assert (await space.read(State.nodes[single].extract()))["n"] == 7
    await space.do(nuspace.run.kill(r))
    await space.run_row(r, ended, SLOW)


@module_loop
async def test_a_write_to_a_sibling_leaves_a_cells_attempt_alone(space):
    p, (a, b) = await space.plane(FOREVER, FOREVER, kind="serve")
    r = await space.start(p)
    row = await all_live(space, r, a, b)
    first, other = cell_of(row, a)["attempt"], cell_of(row, b)["attempt"]
    await space.do(nuspace.cell.set_meta(b, {"x": 1}))
    await space.do(nuspace.cell.set_icon(b, "emoji:🌱"))
    await space.do(nuspace.cell.set_prog(b, FOREVER.replace("tick", "tock")))
    row = await space.run_row(
        r, lambda x: cell_of(x, b)["attempt"] != other and live(cell_of(x, b)), SLOW
    )
    assert (cell_of(row, a)["attempt"], live(cell_of(row, a))) == (first, True)
    await space.do(nuspace.run.kill(r))
    await space.run_row(r, ended, SLOW)


@module_loop
async def test_a_stopped_cell_leaves_promptly(space):
    """No re-check stands behind a stop: the body hears it, or the cell runs on."""
    p, (a,) = await space.plane(FOREVER, kind="serve")
    r = await space.start(p)
    row = await live_cell(space, r, a)
    await space.do(nuspace.run.stop(cell_of(row, a)["id"]))
    row = await space.run_row(r, lambda x: ended(cell_of(x, a)), 2.0)
    assert cell_of(row, a)["exit"] == EXIT_INTERRUPTED
    await space.do(nuspace.run.kill(r))
    await space.run_row(r, ended, SLOW)
