"""What wakes ``supervise``: the plane's children followed one at a time (or the wake it is given) and each child's own, by key.

Each watch is counted where it is built, with ``Here`` bound as an attempt
of a Run of plane ``p``: a ``ReactEvery`` over it adding to a counter, or a
``follow_children`` whose body counts its starts. On sqlite, as the
production stores: a commit notifies each key once.
"""

from __future__ import annotations

import asyncio

import pytest
from _support import fixed
from _support.made import MADE

import nu
import nuspace
import nustd.kv
from nuspace.kernel.here import inside
from nuspace.shapes import ROOT, Space
from nuspace.utils.watch import follow_children
from nuverse.progs import blocks
from nuverse.progs.blocks.children import child_change
from nuverse.progs.parallel import serve


STORES = ("sqlite",)

SRC = "def out():\n    return nu.Noop()\n"


async def do(store, term):
    return await store.run(nuspace.atomic(term))


@pytest.fixture
async def run(store):
    """Plane ``p`` (cells ``a``, ``b``, child plane ``k``), plane ``q``, and a Run of ``p``, begun."""
    await do(store, fixed.plane(ROOT, serve.async_.SOURCE, id="p", name="p"))
    await do(store, fixed.plane(ROOT, SRC, id="q", name="q"))
    await do(store, fixed.cell("p", SRC, id="a") >> fixed.cell("p", SRC, id="b"))
    await do(store, fixed.plane("p", SRC, id="k", name="k"))
    r = await store.made(nuspace.atomic(nuspace.run.add(nuspace.Cell.from_id("p"), into=MADE)))
    await do(store, nuspace.run.start(r))
    await store.made(nuspace.atomic(nuspace.run.begin(r, version=1, ran="", into=MADE)))
    return r


async def _child(store, run: str, cell: str) -> str:
    """The child Run of ``cell`` under ``run``, made when there is none."""
    return await store.made(nuspace.atomic(nuspace.run.ensure_child(run, cell, into=MADE)))


def _begun(child: str) -> nu.Nu:
    return nuspace.run.begin(child, version=1, ran="", into=MADE)


async def _heard(store, run: str, change: nu.Nu, writes: list[nu.Nu]) -> int:
    """How many times ``change``, built inside a run of ``p``, fires while ``writes`` land."""
    heard = [0]

    @nu.host(base=nu.lang.ScalarAction, mutates=frozenset({0}))
    def count(k):
        heard[0] += 1

    watch = nu.ReactEvery(nuspace.atomic(change), lambda k: count(k))
    held = inside(watch, cell=nuspace.Cell.from_id("p"), run=run)
    task = asyncio.create_task(store.run(held))
    await asyncio.sleep(0.2)
    for w in writes:
        await do(store, w)
    await asyncio.sleep(0.3)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    return heard[0]


def _a(name: str = "a") -> nuspace.Cell:
    return nuspace.Cell.from_entry(["root", "p", name])


async def test_a_childs_edit_and_restart_wake_its_arm_once_each(store, run):
    a = await _child(store, run, "a")
    assert await _heard(store, run, child_change("a", a), [nuspace.cell.set_prog("a", SRC)]) == 1
    assert await _heard(store, run, child_change("a", a), [nuspace.run.restart(a)]) == 1


async def test_nothing_else_wakes_a_childs_arm(store, run):
    a, b = await _child(store, run, "a"), await _child(store, run, "b")
    others = [
        nuspace.cell.set_prog("b", SRC),
        nuspace.cell.set_meta("a", {"x": 1}),
        nuspace.cell.set_icon("a", "emoji:🌱"),
        nuspace.cell.rename(_a(), "a2"),
        _begun(a),
        Space.runs[a].out.extend([[0.0, "stdout", "x"]]),
        _begun(b),
        nuspace.run.stop(b),
        Space.runs[run].out.extend([[0.0, "stdout", "x"]]),
    ]
    assert await _heard(store, run, child_change("a", a), others) == 0


async def _started(store, writes: list[nu.Nu]) -> list[str]:
    """The cells of ``p`` whose run ``follow_children`` starts while ``writes`` land, after its first starts."""
    starts: list[str] = []

    @nu.host(base=nu.lang.ScalarAction, mutates=frozenset({0}))
    def started(k):
        starts.append(k)

    follow = follow_children("p", lambda c: started(c) >> nu.Park(), exclude_planes=True)
    task = asyncio.create_task(store.run(follow))
    await asyncio.sleep(0.3)
    first = len(starts)
    for w in writes:
        await do(store, w)
    await asyncio.sleep(0.3)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    return starts[first:]


@pytest.mark.parametrize(
    ("op", "starts"),
    [
        ("add", ["n"]),
        ("remove", []),
        ("restore", ["a"]),
        ("rename", []),
        ("move", []),
        ("link", ["z"]),
        ("transfer out", []),
        ("transfer in", ["z"]),
    ],
)
async def test_each_write_to_the_list_starts_only_the_child_it_brings(store, run, op, starts):
    if op == "restore":
        await do(store, nuspace.cell.remove(_a()))
    if op in ("transfer in", "link"):
        await do(store, fixed.cell("q", SRC, id="z"))
    writes = {
        "add": fixed.cell("p", SRC, id="n"),
        "remove": nuspace.cell.remove(_a()),
        "restore": nuspace.cell.restore(_a()),
        "rename": nuspace.cell.rename(_a(), "a2"),
        "move": nuspace.cell.move(_a(), after="b"),
        "link": nuspace.cell.link(nuspace.Cell.from_id("z"), "p"),
        "transfer out": nuspace.cell.transfer(_a(), "q"),
        "transfer in": nuspace.cell.transfer(nuspace.Cell.from_entry(["root", "q", "z"]), "p"),
    }
    assert await _started(store, [writes[op]]) == starts


async def test_a_childs_own_writes_and_its_runs_start_nothing(store, run):
    a = await _child(store, run, "a")
    quiet = [
        nuspace.cell.set_prog("a", SRC),
        nuspace.cell.set_meta("a", {"x": 1}),
        nuspace.cell.set_icon("a", "emoji:🌱"),
        _begun(a),
        nuspace.run.stop(a),
        fixed.cell("k", SRC, id="deep"),
    ]
    assert await _started(store, quiet) == []


# --- items and wake: a plane that keeps arms for its own source ------------------------------


class Picked(nu.Shape):
    """Which of ``p``'s cells a test's items source names, on ``p``'s State."""

    ids = nustd.kv.PrimitiveListRef.slot()


PICKED = nuspace.Cell.from_id("p").state(Picked).ids


async def _kept(store, run: str, writes: list[nu.Nu]) -> tuple[int, list[str]]:
    """``supervise`` over :data:`PICKED`, woken on it: how many passes ``writes`` cost, and which cells ran."""
    passes = [0]

    @nu.host(base=nu.lang.ScalarQuery)
    def counted(ids):
        passes[0] += 1
        return ids

    term = blocks.supervise(
        items=lambda: nu.List(counted(PICKED.fallback([]))), wake=PICKED.on_change
    )
    held = inside(term, cell=nuspace.Cell.from_id("p"), run=run)
    task = asyncio.create_task(store.run(held))
    # Its first pass, however long a loaded machine takes to reach it, then a moment to settle.
    deadline = asyncio.get_running_loop().time() + 10
    while not passes[0]:
        assert asyncio.get_running_loop().time() < deadline, "supervise never made its first pass"
        await asyncio.sleep(0.02)
    await asyncio.sleep(0.3)
    first = passes[0]
    for w in writes:
        await do(store, w)
        await asyncio.sleep(0.2)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    kids = await store.read(Space.runs[run].children.extract()) or {}
    ran = [c for c, r in kids.items() if await store.read(Space.runs[r].attempt.fallback(""))]
    return passes[0] - first, sorted(ran)


async def test_supervise_keeps_arms_for_its_items_and_wakes_on_its_wake_only(store, run):
    await do(store, PICKED.set(["a"]))
    picked = [PICKED.set(["a", "b"]), PICKED.set(["b"])]
    # Membership is not its wake: a cell added, or removed, costs no pass.
    quiet = [fixed.cell("p", SRC, id="n"), nuspace.cell.remove(_a("b"))]
    woke, ran = await _kept(store, run, [*picked, *quiet])
    assert woke == 2
    assert ran == ["a", "b"]
