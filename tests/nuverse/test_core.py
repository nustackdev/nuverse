"""The core progs with real carriers, headless: S3's e2e scenarios on ``core.inproc-async`` and ``core.mp``.

One kernel for the module, on a throwaway space, with two spares: every
test makes its own plane on one of nuverse's core progs, writes what it
wants through ops, and polls the store until the dispatcher and the prog
have made it true. The same scenarios nuspace's kernel tests run on its
test copies: cells run, one failing cell does not stop its siblings, a prog
edit reloads one cell, interrupt and kill reach a leaf two processes down,
and a kernel gone without a close leaves its started runs ``lost`` to the
next one's reap.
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
    FOREVER,
    MP,
    PID,
    RAISES,
    SET_42,
    Kernel,
    Tick,
    cell_of,
    ended,
    live,
    only_cell,
    opened,
    texts,
)

import nuspace
from nu.lang import is_null
from nuspace.kernel import LEFT_OVER
from nuspace.shapes import (
    EXIT_FAILED,
    EXIT_INTERRUPTED,
    EXIT_KILLED,
    EXIT_LOST,
    EXIT_OK,
    ROOT,
    State,
)
from nuverse.system import core


module_loop = pytest.mark.asyncio(loop_scope="module")

#: A deadline for waits a loaded machine stretches. Met early, it costs nothing.
SLOW = 20.0


def tick(cell: str) -> object:
    return nuspace.at.id(cell).state(Tick)


@pytest_asyncio.fixture(loop_scope="module", scope="module")
async def space():
    k = await opened("nuverse-core", spares=2)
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


def test_each_core_prog_names_itself_and_builds_on_nuspaces_blocks():
    assert core.PROGS == {"core.inproc-async": core.INPROC_ASYNC, "core.mp": core.MP}
    for name, src in core.PROGS.items():
        assert src.splitlines()[0] == f"# {name}"
        assert "nuspace.supervise(" in src and "nuspace.until_no_live_runs()" in src
    assert "own_process" in core.MP and "own_process" not in core.INPROC_ASYNC


@pytest.mark.parametrize("backend", ["async", "mp"])
@module_loop
async def test_cells_run_and_the_run_ends_when_they_are_done(space, backend):
    p, (a, b) = await space.plane(SET_42, SET_42, backend=backend)
    r = await space.start(p, by="test")
    row = await space.run_row(r, ended, SLOW)
    assert (row["exit"], row["error"], row["by"]) == (EXIT_OK, "", "test")
    assert [c["key"] for c in row["cells"]] == sorted([a, b])
    assert all(c["exit"] == EXIT_OK for c in row["cells"])
    for cell in (a, b):
        assert await space.read(tick(cell).n) == 42


@pytest.mark.parametrize("backend", ["async", "mp"])
@module_loop
async def test_one_failing_cell_does_not_stop_its_siblings(space, backend):
    p, (steady, bad, ok) = await space.plane(FOREVER, RAISES, SET_42, backend=backend)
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
    assert row["exit"] == EXIT_FAILED


@pytest.mark.parametrize("backend", ["async", "mp"])
@module_loop
async def test_a_prog_edit_reloads_only_that_cell(space, backend):
    p, (c, other) = await space.plane(FOREVER, FOREVER, backend=backend)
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


@pytest.mark.parametrize("backend", ["async", "mp"])
@module_loop
async def test_a_kill_tears_the_run_and_its_processes_down(space, backend):
    p, (a, b) = await space.plane(PID, PID, backend=backend)
    r = await space.start(p)
    row = await all_live(space, r, a, b)
    pids = [row["carrier"]["pid"], await pid_of(space, a), await pid_of(space, b)]
    if backend == "mp":
        # core.mp: each cell in a process of its own, below the run's carrier.
        assert len(set(pids)) == 3
    else:
        # core.inproc-async: every cell in the run's one process.
        assert len(set(pids)) == 1
    await space.do(nuspace.run.kill(r))
    row = await space.run_row(r, ended, SLOW)
    assert row["exit"] == EXIT_KILLED
    assert [c["exit"] for c in row["cells"]] == [EXIT_KILLED, EXIT_KILLED]
    await _all_gone(pids)


@module_loop
async def test_interrupt_reaches_a_leaf_two_processes_down(space):
    p, _ = await space.plane(backend="mp")
    q, (leaf,) = await space.plane(PID, parent=p, prog=MP)
    r = await space.start(p)
    key = f"{q}/{leaf}"
    await space.run_row(r, lambda x: live(cell_of(x, key)) and live(cell_of(x, q)), SLOW)
    assert cell_of(await space.row(r), key)["cell"] == [ROOT, p, q, leaf]
    pid = await pid_of(space, leaf)
    assert pid not in (os.getpid(), (await space.row(r))["carrier"]["pid"])
    await space.do(nuspace.run.interrupt(r))
    row = await space.run_row(r, ended, SLOW)
    assert row["exit"] == EXIT_INTERRUPTED
    assert (cell_of(row, q)["exit"], cell_of(row, key)["exit"]) == (EXIT_INTERRUPTED,) * 2
    await _all_gone([pid])


@module_loop
async def test_kill_reaches_a_leaf_two_processes_down(space):
    p, _ = await space.plane(backend="mp")
    q, (stuck, leaf) = await space.plane(BLOCKS, PID, parent=p, prog=MP)
    r = await space.start(p)
    key = f"{q}/{leaf}"
    await space.run_row(r, lambda x: live(cell_of(x, key)), SLOW)
    await blocking(space, stuck)
    pid = await pid_of(space, leaf)
    await space.do(nuspace.run.kill(r))
    row = await space.run_row(r, ended, SLOW)
    assert row["exit"] == EXIT_KILLED
    assert (cell_of(row, key)["exit"], cell_of(row, f"{q}/{stuck}")["exit"]) == (EXIT_KILLED,) * 2
    await _all_gone([pid, row["carrier"]["pid"]])


async def test_a_restart_sweeps_started_runs_lost(tmp_path):
    """A kernel gone without a close: the next one reaps its started run lost, and runs go on."""
    data = str(tmp_path / "space")
    k = await opened("nuverse-crash", data=data, spares=0)
    p, (c,) = await k.plane(FOREVER, backend="mp")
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
