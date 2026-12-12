"""The home indexer: the creation logs page in add order, and the pass counts planes and cells added by day.

The pass runs here as the indexer cell's run would, straight against the
store. The reaction wiring with a real kernel is at the end.
"""

from __future__ import annotations

import asyncio
import contextlib
import datetime
import itertools
import socket
import time
from pathlib import Path

import pytest
from _support import fixed
from _support.kept import NOTHING, kept_props
from _support.kernel import opened
from _support.made import MADE
from _support.system import as_indexer, catch_up, install, install_indexer, named

import nu
import nuspace
import nustd.kv
from nu.lang import UNSET
from nuspace.kernel import init
from nuspace.kernel.init import plane_named
from nuspace.shapes import ROOT, Space, stores
from nuspace.shapes.node import CELL, PLANE
from nuspace.space import local
from nuspace.space.blocks.meta import DATA_DIR
from nuspace.space.local.layout import STORES as PLACES
from nuspace.utils.tree import parent_of
from nuspace.web import CONN_STORE, WEB_STORE
from nuverse.progs.parallel import once
from nuverse.system_planes import reactions
from nuverse.system_planes.indexer import plane as indexer


#: The prog the system pass planes run on.
ASYNC = once.async_.SOURCE


STORES = ("memory", "sqlite")

STATE = indexer.index()

#: A deadline for waits a loaded machine stretches. Met early, it costs nothing.
SLOW = 60.0


async def do(store, term):
    return await store.run(nuspace.atomic(term))


#: A plane's prog: it runs no cell.
PROG = "def out():\n    return nu.Noop()\n"


def ensure() -> nu.Nu:
    """The reactions plane, then every install tree of web's planes: what a local init runs."""
    return _reactions() >> install()


def _reactions() -> nu.Nu:
    """The reactions plane's install tree."""
    spec = reactions.PLANE
    return spec.install(spec, parent=UNSET, name=UNSET, id_into=UNSET, name_into=UNSET)


async def plane(store, **kwargs) -> str:
    return await store.made(nuspace.atomic(nuspace.plane.add(ROOT, PROG, id_into=MADE, **kwargs)))


async def cell(store, p: str) -> str:
    return await store.made(nuspace.atomic(nuspace.cell.add(p, "x = 1", id_into=MADE, fabrics=[])))


async def totals(store) -> dict:
    return await store.read(STATE.totals.extract())


async def calendar(store) -> dict:
    got = await store.read(STATE.calendar.extract()) or {}
    return {day: {k: v for k, v in counts.items() if v} for day, counts in got.items()}


def day_of(stamp: float) -> str:
    return datetime.date.fromtimestamp(stamp).isoformat()


async def brute(store) -> tuple[int, int]:
    """Planes not system (root aside), and cells not on a system plane, counted by walking every node."""
    ids = await store.read(nu.list(Space.nodes.keys()))
    planes = 0
    on_system = 0
    cells = 0
    for n in ids:
        row = await store.read(Space.nodes[n].extract())
        if n == ROOT:
            continue
        if row["kind"] == PLANE:
            planes += not row.get("system", False)
        elif row["kind"] == CELL:
            cells += 1
            p = await store.read(parent_of(n))
            on_system += bool(await store.read(Space.nodes[p].system.fallback(False)))
    return planes, cells - on_system


# --- The ordering contract ------------------------------------------------------------------


async def test_creation_logs_page_in_add_order_forward_and_newest_first_back(store):
    planes = [await plane(store, name=f"n{i}") for i in range(6)]
    cells = [await cell(store, planes[0]) for _ in range(6)]
    runs = [
        await store.made(
            nuspace.atomic(nuspace.run.add(nuspace.Cell.from_id(planes[0]), into=MADE))
        )
        for _ in range(6)
    ]
    for rows, made in (
        (Space.indexes.planes, planes),
        (Space.indexes.cells, cells),
        (Space.runs, runs),
    ):
        first = await store.read(_first(rows))
        forward = await store.read(rows.keys(after=first, limit=100))
        assert [k for k in [first, *forward] if k in made] == made
        # Paged from a cursor, a page at a time.
        assert await store.read(rows.keys(after=made[1], limit=2)) == made[2:4]
        back = await store.read(rows.reversed_keys(before=made[-1], limit=3))
        assert back == made[-2:-5:-1]
        newest = await store.read(rows.reversed_keys(limit=100))
        assert [k for k in newest if k in made] == made[::-1]


def _first(rows) -> nu.Nu:
    """The oldest key of ``rows``: a log's own first, else the first page of one."""
    if isinstance(rows, nustd.kv.LogDictRef):
        return rows.first()
    return nu.List(rows.keys(limit=1))[0]


# --- The pass -------------------------------------------------------------------------------


async def test_a_space_never_indexed_reads_counting(store):
    await store.run(install_indexer())
    assert await store.read(STATE.cursor.cell.fallback("")) == ""
    await catch_up(store)
    assert await totals(store) == {"planes": 0, "cells": 0, "specs": 0}


async def test_the_first_run_on_an_existing_space_matches_a_brute_count(store):
    await store.run(init.ensure() >> ensure())
    made = [await plane(store) for _ in range(5)]
    for p in made[:3]:
        for _ in range(4):
            await cell(store, p)
    await do(store, nuspace.cell.remove(nuspace.Cell.from_id(made[4])))
    await catch_up(store, specs=7)
    got = await totals(store)
    assert (got["planes"], got["cells"]) == await brute(store) == (5, 12)
    assert got["specs"] == 7
    assert await calendar(store) == {day_of(time.time()): {"planes": 5, "cells": 12}}


async def test_fixed_ids_count_as_any(store):
    await store.run(install_indexer())  # its own plane first, so the cursor ends on the test's
    await do(store, fixed.plane(ROOT, PROG, id="fixed", name="fixed"))
    await do(store, fixed.cell("fixed", "x = 1", id="kept", fabrics=[]))
    made = await plane(store)
    await catch_up(store)
    got = await totals(store)
    assert (got["planes"], got["cells"]) == (2, 1)
    assert await store.read(STATE.cursor.plane) == made
    assert await store.read(STATE.cursor.cell) == "kept"


async def test_incremental_adds_count_only_what_is_new(store):
    p = await plane(store)
    await cell(store, p)
    await catch_up(store)
    first = await totals(store)
    assert (first["planes"], first["cells"]) == (1, 1)
    q = await plane(store)
    await cell(store, q)
    await cell(store, q)
    await catch_up(store)
    got = await totals(store)
    assert (got["planes"], got["cells"]) == (2, 3)
    # A run with nothing new changes nothing.
    await catch_up(store)
    assert await totals(store) == got


async def test_paged_counts_are_exact(store):
    await store.run(install_indexer())  # its own plane first, so the cursor ends on the test's
    made = [await plane(store) for _ in range(7)]
    for p in made:
        await cell(store, p)
    await catch_up(store, limit=3)
    got = await totals(store)
    assert (got["planes"], got["cells"]) == (7, 7)
    assert await store.read(STATE.cursor.plane) == made[-1]


async def test_days_bucket_by_local_created_date_across_midnight(store):
    midnight = datetime.datetime.combine(datetime.date(2026, 3, 9), datetime.time()).timestamp()
    stamps = [midnight - 86400 * 2, midnight - 1, midnight + 1, midnight + 2]
    made = [await plane(store) for _ in stamps]
    for p, stamp in zip(made, stamps, strict=True):
        await do(store, Space.nodes[p].created_at.set(stamp))
    c = await cell(store, made[0])
    await do(store, Space.nodes[c].created_at.set(midnight - 1))
    await catch_up(store)
    assert await calendar(store) == {
        "2026-03-07": {"planes": 1},
        "2026-03-08": {"planes": 1, "cells": 1},
        "2026-03-09": {"planes": 2},
    }
    got = await totals(store)
    assert (got["planes"], got["cells"]) == (4, 1)


async def test_planes_from_specs_are_counted(store):
    made = [await plane(store) for _ in range(3)]
    await do(store, Space.nodes[made[0]].spec.set("testing.thing"))
    await catch_up(store)
    later = await plane(store)
    await do(store, Space.nodes[later].spec.set("testing.thing"))
    await catch_up(store)
    assert (await totals(store))["from_specs"] == 2


async def test_cells_of_system_planes_are_not_counted(store):
    await store.run(init.ensure() >> _reactions())
    p = await plane(store)
    await cell(store, p)
    await store.run(reactions.add(indexer.NODES_ADDED, p))
    await catch_up(store)
    got = await totals(store)
    assert (got["planes"], got["cells"]) == (1, 1)


async def test_a_page_whose_commit_fails_counts_nothing_and_its_retry_counts_once(store):
    p = await plane(store)
    await cell(store, p)
    crashed = nuspace.atomic(indexer.step() >> nu.Raise(nu.Str("crash before the commit")))
    with pytest.raises(Exception, match="crash before the commit"):
        await as_indexer(store, crashed)
    assert await store.read(STATE.cursor.plane.exists()) is False
    assert await calendar(store) == {}
    await catch_up(store)
    await catch_up(store)
    got = await totals(store)
    assert (got["planes"], got["cells"]) == (1, 1)
    assert await calendar(store) == {day_of(time.time()): {"planes": 1, "cells": 1}}


# --- Made at open ---------------------------------------------------------------------------


async def test_install_makes_the_indexer_with_no_view_and_one_reaction_once(store):
    await store.run(init.ensure() >> ensure())
    pid = await named(store, indexer.NAME)
    row = await store.read(Space.nodes[pid].extract())
    assert row["system"] is True and row["prog"] == ASYNC
    assert await store.read(parent_of(pid)) == ROOT
    assert await store.read(kept_props(pid)) == NOTHING
    with pytest.raises(nuspace.errors.Refused):
        await do(store, nuspace.cell.remove(nuspace.Cell.from_id(pid)))
    kept = await store.read(STATE.reactions.extract())
    assert set(kept) == {"nodes"}
    listed = reactions.registry().by_plane[pid].ids
    assert set(await store.read(nu.list(listed.keys()))) == set(kept.values())
    # A second open adds nothing.
    await store.run(ensure())
    assert await store.read(STATE.reactions.extract()) == kept
    assert len(await store.read(nu.list(listed.keys()))) == 1


async def test_install_without_a_reactions_plane_adds_no_reaction(store):
    await store.run(install())
    assert await named(store, indexer.NAME) != ""
    assert await store.read(STATE.reactions.exists()) is False


def test_the_cell_builds_and_validates():
    namespace: dict = {}
    exec(compile(indexer.PROG, "cell", "exec"), namespace)  # noqa: S102
    nu.validate(nu.compile(namespace["out"]()))


# --- The reactions, with a real kernel ------------------------------------------------------


async def test_planes_and_cells_added_wake_it_and_runs_do_not():
    k = await opened("nuspace-indexer", spares=2)
    try:
        await k.run(init.ensure())
        await k.do(Space.info.opened_at.set(time.time()))
        await k.run(init.start())
        await k.run(_reactions())
        await k.run(install_indexer())
        kept = await k.read(STATE.reactions.extract())

        def listening(rows: list) -> bool:
            return all(r in rows for r in kept.values())

        await k.until(lambda: _live_cells(k, plane_named(reactions.NAME)), listening, SLOW)
        # A reaction is live a moment before its flow listens: add until one gets through.
        deadline = time.monotonic() + SLOW
        for _ in itertools.count():
            p = await k.made(nuspace.plane.add(ROOT, ASYNC, id_into=MADE))
            try:
                await k.until(lambda: totals_of(k), lambda t: t.get("planes", 0) >= 1, 3.0)
                break
            except AssertionError:
                assert time.monotonic() < deadline
        await k.made(nuspace.cell.add(p, "def out():\n    return None\n", id_into=MADE))
        await k.until(lambda: totals_of(k), lambda t: t.get("cells", 0) >= 1, SLOW)
        await asyncio.sleep(0.5)
        runs = await _runs(k)
        # Its reaction's runs, and the one init's boot asked for at open.
        assert runs and set(runs.values()) <= {*kept.values(), init.BY}
        # A run starts and ends: no indexer run for it.
        await k.made(nuspace.run.add(nuspace.Cell.from_id(p), into=MADE))
        await asyncio.sleep(1.5)
        assert await _runs(k) == runs
    finally:
        await k.close()


async def test_a_boot_counts_an_existing_space_with_no_add():
    k = await opened("nuspace-indexer-boot", spares=1)
    try:
        await k.run(init.ensure())
        made = [await k.made(nuspace.plane.add(ROOT, ASYNC, id_into=MADE)) for _ in range(3)]
        await k.made(nuspace.cell.add(made[0], "def out():\n    return None\n", id_into=MADE))
        # No reactions plane: only init's boot can run the indexer, once per open.
        await k.run(install_indexer())
        assert await totals_of(k) == {}
        await k.do(Space.info.opened_at.set(time.time()))
        await k.run(init.start())
        got = await k.until(lambda: totals_of(k), lambda t: t.get("cells", 0) >= 1, SLOW)
        assert (got["planes"], got["cells"]) == (3, 1)
        assert set((await _runs(k)).values()) == {init.BY}
    finally:
        await k.close()


# --- At open --------------------------------------------------------------------------------


EVERY_STORE = (*stores.CORE, WEB_STORE, CONN_STORE)


async def _on_disk(root, term: nu.Nu) -> object:
    data = Path(root) / DATA_DIR
    navs = [
        nustd.kv.sqlite_navigator(str(data / PLACES[s.root].file), tags=(s.root,))
        for s in EVERY_STORE
    ]
    value, _ = await nu.arun(nu.With(*navs, body=term))
    return value


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


async def test_an_open_counts_an_existing_space_with_no_indexer_state(tmp_path):
    root = tmp_path / "space"
    # Init makes the indexer and boots it through /.init; no kernel ran yet, so no state.
    await nu.arun(local.init(root))

    def plane_and_cell(made: nu.ObjectRef) -> nu.Nu:
        added = nuspace.atomic(nuspace.plane.add(ROOT, ASYNC, id_into=made))
        return added >> nuspace.atomic(nuspace.cell.add(nu.Str(made), "x = 1", fabrics=[]))

    for _ in range(2):
        await _on_disk(root, nu.let(plane_and_cell, made=""))
    assert await _on_disk(root, nuspace.atomic(plane_named(indexer.NAME))) != ""
    assert not await _on_disk(root, nuspace.atomic(STATE.totals.extract()))
    # The kernel's open runs /.init, which runs the indexer: no web needed.
    term = local.infra(root, body=local.kernel(root, spares=0))
    task = asyncio.create_task(nu.arun(term))
    try:
        deadline = time.monotonic() + SLOW
        while True:
            with contextlib.suppress(Exception):  # the host may hold the stores a moment
                got = await _on_disk(root, nuspace.atomic(STATE.totals.extract())) or {}
                if got.get("cells") == 2:
                    break
            assert time.monotonic() < deadline, "timed out waiting for the indexer"
            await asyncio.sleep(0.2)
        assert got["planes"] == 2
        cal = await _on_disk(root, nuspace.atomic(STATE.calendar.extract()))
        assert cal == {day_of(time.time()): {"planes": 2, "cells": 2}}
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.wait_for(task, 15)


async def totals_of(k) -> dict:
    return await k.read(STATE.totals.extract()) or {}


async def _live_cells(k, plane_id: nu.Nu) -> list:
    """Cells with a started exec, not ended, in a live run of the plane ``plane_id`` reads."""
    pid = await k.read(plane_id)
    runs = await k.read(_listed(Space.run_indexes.live_by_node[pid].ids))
    found = []
    for r in runs:
        execs = await k.read(_listed(Space.execs[r].live))
        for key in execs:
            rec = await k.read(Space.execs[r].cells[key].extract())
            if rec.get("started_at") is not None and rec.get("ended_at") is None:
                found.append(rec["node"])
    return found


def _listed(ids) -> nu.Nu:
    return nu.If(ids.exists(), nu.list(ids.keys()), nu.Literal([]))


async def _runs(k) -> dict:
    """The indexer's runs, each with who asked for it."""
    pid = await k.read(plane_named(indexer.NAME))
    listed = await k.read(_listed(Space.run_indexes.history[pid].ids))
    return {r: await k.read(Space.runs[r].by) for r in listed}
