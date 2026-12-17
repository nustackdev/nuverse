"""nuverse's Planes: what making ``jobs``, ``runs``, ``workers`` and ``planes`` seeds, and their cells.

A cell's prog is run here the way a program is: its module built, then its
``draw`` (or a handler) evaluated against the store with a recording
session bound, inside ``Here`` for the plane and cell it would run as.
"""

from __future__ import annotations

import asyncio
import re
import zlib

import pytest
from _support import fixed
from _support.made import MADE

import nu
import nuspace
import nuverse
from nuspace.kernel import init
from nuspace.kernel.here import here_id, inside
from nuspace.kernel.init import ensure, plane_named
from nuspace.shapes import ROOT, Space, State
from nuspace.web import url
from nuspace.web.refs.shell import Shell
from nuspace.web.tab.rooting import CellRoot
from nustd.ui import Session
from nustd.ui.core.session import WsSession
from nuverse.plane import DocPlane
from nuverse.planes import empty, jobs, planes, runs, workers
from nuverse.progs import parallel
from nuverse.system_planes import home, supervisor
from nuverse.system_planes.search import plane as search
from nuverse.system_planes.settings import plane as settings


LIVE = [jobs, runs, workers, planes]
CELLS = {
    "jobs": [("jobs", jobs.TABLE), ("new", jobs.NEW), ("job", jobs.DETAIL)],
    "runs": [("counts", runs.COUNTS), ("live", runs.LIVE), ("cells", runs.CELLS)],
    "workers": [("counts", workers.COUNTS), ("workers", workers.TABLE)],
    "planes": [("by_spec", planes.BY_SPEC), ("planes", planes.TABLE)],
}


class _Recording:
    """A session that keeps the frames it is sent instead of sending them."""

    def __init__(self) -> None:
        self.frames: list = []

    async def send(self, frame: object) -> None:
        self.frames.append(frame)


class _Wired(WsSession):
    """A session with no socket that keeps its frames: one a cell's clicks can subscribe on."""

    def __init__(self) -> None:
        super().__init__(ws=None)
        self.frames: list = []

    async def send(self, frame: object) -> None:
        self.frames.append(frame)


class _Answering(_Recording):
    """A recording session that also answers reads, by the ref's own name."""

    def __init__(self, values: dict) -> None:
        super().__init__()
        self.values = values

    async def aread(self, path: tuple, field: str | None = None) -> object:
        return self.values[path[-1]]


async def _cells_of(store, plane: str) -> list[tuple[str, str]]:
    """A plane's live cells in order, as ``(name, prog)``."""
    ids = await store.read(nuspace.plane.children(plane))
    cells = [c for c in ids if await store.read(Space.nodes[c].kind) == "cell"]
    return [
        (
            await store.read(nuspace.cell.title(nuspace.Cell.from_id(c))),
            await store.read(Space.nodes[c].prog),
        )
        for c in cells
    ]


def _add(spec, **kw) -> nu.Nu:
    """A plane made from ``spec``, under root unless ``parent=`` says otherwise."""
    return spec.install(spec, parent=kw.pop("parent", ROOT), **kw)


async def test_the_empty_plane_shows_a_document_in_the_picker_and_makes_a_plane_without_one(store):
    """Its icon is the picker's only: the plane it makes has none, so it draws its own gricon."""
    assert empty.PLANE.icon == "file-text"
    p = await store.made(_add(empty.PLANE, id_into=MADE))
    assert await store.read(Space.nodes[p].icon) == ""


@pytest.mark.parametrize("module", LIVE, ids=lambda m: m.PLANE.name)
async def test_each_plane_is_made_on_the_web_with_its_cells(store, module):
    spec = module.PLANE
    p = await store.made(_add(spec, name="Live", id_into=MADE))
    row = await store.read(Space.nodes[p].extract())
    assert (row["kind"], row["spec"], row["prog"], row["system"]) == (
        "plane",
        f"nuverse.{spec.name}",
        DocPlane.SOURCE,
        False,
    )
    assert (row["icon"], row["meta"]) == (f"lucide:{spec.icon}", {})
    assert await store.read(Space.entries[ROOT].children[p].name) == "Live"
    assert await _cells_of(store, p) == CELLS[spec.name]
    # Drawn with DocPlane's own width and lock: the install writes no kept prop.
    # Each cell found by its name in the plane.
    ids = await store.read(Space.indexes.by_name[p].ids.extract())
    assert sorted(ids) == sorted(name for name, _ in CELLS[spec.name])


async def test_a_plane_made_with_no_name_takes_a_generated_one(store):
    p = await store.made(_add(runs.PLANE, id_into=MADE))
    assert len((await store.read(nuspace.cell.title(nuspace.Cell.from_id(p)))).split("-")) == 3
    assert len(await _cells_of(store, p)) == 3


@pytest.mark.parametrize(
    "source",
    [s for cells in CELLS.values() for _, s in cells],
    ids=lambda s: f"{zlib.crc32(s.encode()):08x}",
)
async def test_each_cell_loads_through_the_kernel_rewrites(store, source):
    await store.do(fixed.plane(ROOT, parallel.serve.async_.SOURCE, id="p"))
    await store.do(fixed.cell("p", source, id="c", fabrics=["ui"]))
    rewrite = CellRoot(Shell.shell, "slot", "r", here_id())
    load = Space.nodes["c"].prog.construct(scope={"plane": "p", "cell": "c"}).transform(rewrite)
    term = await store.read(load)
    assert isinstance(term, nu.Nu)
    nu.validate(nu.compile(inside(term, cell=nuspace.Cell.from_entry([ROOT, "p", "c"]))))


async def _frames(store, term: nu.Nu, *, plane: str = "", cell: str = "") -> list:
    """The frames one run of ``term`` sends, inside ``Here`` for ``plane``'s cell named ``cell``, else root's."""
    session = _Recording()
    here = nuspace.Cell.from_entry(ROOT, plane) / cell if plane else nuspace.Cell.from_path("/")
    await nu.arun(
        inside(term, cell=here),
        store.ctx.bind(Session, session),
    )
    return session.frames


def _tiles(frames: list) -> dict:
    """A counts grid's tiles, ``{tile key: value}``: each Stat sits in a Card at the tile's key."""
    return {f.ref[-2]: f.payload["value"] for f in frames}


def _rows(frames: list) -> list:
    """The rows the one table write carried."""
    (rows,) = [f.payload["rows"] for f in frames if "rows" in f.payload]
    return rows


#: The titles of the system planes every space is opened with.
_OPENED_WITH = {home.NAME, search.NAME, settings.NAME}


def _made_here(rows: list) -> list:
    """The listing's rows less the system planes the space was opened with."""
    return [r for r in rows if not (r["system"] and r["name"]["title"] in _OPENED_WITH)]


def _started(rows: list) -> list:
    """The rows with ``started`` taken out, each checked to be epoch ms or blank."""
    for r in rows:
        started = r.pop("started")
        assert started == "" or (isinstance(started, int) and started > 1_000_000_000_000)
    return rows


def _page(pid: str, title: str, icon: str = "") -> dict:
    """A plane link cell's value, as ``web.page`` reads it: a bare icon is lucide, none the gricon of its id's tail."""
    if not icon:
        shown = "gricon:" + re.split(r"[-_]", pid)[-1]
    else:
        shown = icon if ":" in icon else f"lucide:{icon}"
    return {"id": pid, "title": title, "icon": shown, "href": url(pid)}


def _columns(table: nu.Nu) -> list[str]:
    """A table's declared column keys."""
    return [c["key"] for c in table._props["columns"]]


# --- runs and workers --------------------------------------------------------------------


async def _seed(store) -> dict:
    """One live Run on a carrier with two live children, one live Run still pending, and an ended Run.

    Made the way the kernel and the prog make them, through the ops. The ids, by name.
    """
    do, made = store.do, store.made
    await do(fixed.plane(ROOT, parallel.serve.async_.SOURCE, id="p", name="P"))
    await do(fixed.cell("p", "x", id="c", name="C", fabrics=[]))
    await do(fixed.cell("p", "x", id="d", name="D", fabrics=[]))
    r = await made(nuspace.atomic(nuspace.run.add(nuspace.Cell.from_id("p"), by="nav", into=MADE)))
    await do(nuspace.run.start(r, carrier={"kind": "mp", "pid": 7}))
    await made(nuspace.atomic(nuspace.run.begin(r, version=1, ran="", into=MADE)))
    kids = {}
    for cell in ("c", "d"):
        kids[cell] = await made(nuspace.atomic(nuspace.run.ensure_child(r, cell, into=MADE)))
        begun = nuspace.run.begin(kids[cell], version=1, ran="", into=MADE)
        await made(nuspace.atomic(begun))
    gone = await made(nuspace.atomic(nuspace.run.add(nuspace.Cell.from_id("p"), into=MADE)))
    attempt = await made(nuspace.atomic(nuspace.run.begin(gone, version=1, ran="", into=MADE)))
    await do(nuspace.run.end(gone, attempt, "failed"))
    pending = await made(
        nuspace.atomic(nuspace.run.add(nuspace.Cell.from_id("p"), by="test", into=MADE))
    )
    return {"run": r, "pending": pending, "kids": kids}


def test_system_cells_are_shims():
    assert tuple((c.name, c.source) for c in workers.PLANE.install.cells) == (
        (
            "counts",
            "from nuverse.planes import workers\n\n\ndef out(plane):\n    return workers.counts(plane)\n",
        ),
        (
            "workers",
            "from nuverse.planes import workers\n\n\ndef out(plane):\n    return workers.listing(plane)\n",
        ),
    )
    for module in LIVE:
        for prog in (c.source for c in module.PLANE.install.cells):
            name, fn = prog.split("return ")[1].split("(")[0].split(".")
            assert name == module.PLANE.name
            assert callable(getattr(module, fn))


async def test_runs_draws_counts_and_tables(store):
    seeded = await _seed(store)
    r = seeded["run"]
    assert _tiles(await _frames(store, runs.draw_counts())) == {
        "runs": "2",
        "cells": "2",
        "carriers": "1",
    }
    assert _columns(runs.RUNS_TABLE) == ["plane", "pool", "by", "cells", "started", "run"]
    live = _rows(await _frames(store, runs.draw_live()))
    assert [row.pop("started") == "" for row in live] == [False, True]
    plane = _page("p", "P")
    assert live == [
        {"plane": plane, "pool": "mp", "by": "nav", "cells": 2, "run": r},
        {"plane": plane, "pool": "", "by": "test", "cells": 0, "run": seeded["pending"]},
    ]
    assert _columns(runs.CELLS_TABLE) == [
        "plane",
        "cell",
        "state",
        "by",
        "version",
        "started",
        "run",
        "id",
    ]
    rows = _started(_rows(await _frames(store, runs.draw_cells())))
    running = {"label": "running", "tone": "ok"}
    assert rows == [
        {
            "plane": plane,
            "cell": name,
            "state": running,
            "by": "nav",
            "version": 1,
            "run": r,
            "id": seeded["kids"][cell],
        }
        for cell, name in (("c", "C"), ("d", "D"))
    ]


async def test_runs_counts_redraw_on_a_change_and_never_while_idle(store):
    session = _Recording()
    task = asyncio.create_task(nu.arun(runs.counts("x"), store.ctx.bind(Session, session)))
    try:
        # Drawn once, on binding: no re-checks, so idle after that.
        await asyncio.sleep(0.5)
        idle = len(session.frames)
        assert _tiles(session.frames) == {"runs": "0", "cells": "0", "carriers": "0"}
        await asyncio.sleep(0.5)
        assert len(session.frames) == idle
        await _seed(store)
        seeded = {"runs": "2", "cells": "2", "carriers": "1"}
        await _polled(lambda: _tiles(session.frames[idle:]) == seeded)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def test_runs_cells_draw_a_burst_at_most_once_a_gap(store):
    seeded = await _seed(store)
    session = _Recording()
    task = asyncio.create_task(nu.arun(runs.cells("x"), store.ctx.bind(Session, session)))

    def tables() -> list:
        return [f.payload["rows"] for f in session.frames if "rows" in f.payload]

    try:
        await _polled(lambda: tables())
        drawn = len(tables())
        burst = asyncio.get_running_loop().time()
        r = seeded["run"]
        for i in range(20):
            await store.do(fixed.cell("p", "x", id=f"b{i}", fabrics=[]))
            kid = await store.made(nuspace.atomic(nuspace.run.ensure_child(r, f"b{i}", into=MADE)))
            begun = nuspace.run.begin(kid, version=1, ran="", into=MADE)
            await store.made(nuspace.atomic(begun))
        took = asyncio.get_running_loop().time() - burst
        await _polled(lambda: len(tables()[-1]) == 22)
        draws = len(tables()) - drawn
        assert 1 <= draws <= 2 + took / runs.GAP, (draws, took)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def test_workers_draws_counts_and_a_table_of_carriers(store):
    seeded = await _seed(store)
    assert _tiles(await _frames(store, workers.draw_counts())) == {"up": "1", "mp": "1"}
    assert _columns(workers.TABLE_REF) == ["plane", "pool", "cells", "pid", "started", "run"]
    rows = _started(_rows(await _frames(store, workers.draw_listing())))
    assert rows == [
        {"plane": _page("p", "P"), "pool": "mp", "cells": 2, "pid": 7, "run": seeded["run"]}
    ]


# --- planes ------------------------------------------------------------------------------


def _top(
    name: str, spec: str, system: str, cells: str, planes_: str, pid: str, icon: str = "activity"
) -> dict:
    """A top planes row: its name links to its page (a runs plane wears its spec icon)."""
    return {
        "name": _page(pid, name, "activity" if spec else ""),
        "spec": spec,
        "system": system,
        "cells": cells,
        "planes": planes_,
        "id": pid,
    }


async def test_planes_draws_specs_and_the_top_planes(store):
    r = await store.made(_add(runs.PLANE, name="R", id_into=MADE))
    await store.run(_add(runs.PLANE, name="R2"))
    await store.run(_add(workers.PLANE, name="W", parent=r))
    await store.do(fixed.plane(ROOT, parallel.serve.async_.SOURCE, id="s", name="S", system=True))
    assert _columns(planes.SPEC_TABLE) == ["spec", "planes", "newest"]
    by_spec = _rows(await _frames(store, planes.draw_by_spec()))
    newest = {row["spec"]: row.pop("newest")["title"] for row in by_spec}
    assert newest == {"nuverse.runs": "R2", "nuverse.workers": "W"}
    assert sorted(by_spec, key=lambda row: row["spec"]) == [
        {"spec": "nuverse.runs", "planes": "2"},
        {"spec": "nuverse.workers", "planes": "1"},
    ]
    assert _columns(planes.TABLE_REF) == ["name", "spec", "system", "cells", "planes", "id"]
    top = _made_here(_rows(await _frames(store, planes.draw_listing())))
    r2 = top[1]["id"]
    assert top == [
        _top("R", "nuverse.runs", "", "3", "1", r),
        _top("R2", "nuverse.runs", "", "3", "0", r2),
        _top("S", "", "system", "0", "0", "s"),
    ]


async def test_a_removed_plane_leaves_its_spec_row(store):
    r = await store.made(_add(runs.PLANE, name="R", id_into=MADE))
    await store.run(_add(runs.PLANE, name="R2"))
    newest = await store.read(Space.indexes.by_spec["nuverse.runs"].ids.last())
    await store.do(nuspace.cell.remove(nuspace.Cell.from_id(newest)))
    by_spec = _rows(await _frames(store, planes.draw_by_spec()))
    assert by_spec == [{"spec": "nuverse.runs", "planes": "1", "newest": _page(r, "R", "activity")}]
    await store.do(nuspace.cell.remove(nuspace.Cell.from_id(r)))
    by_spec = _rows(await _frames(store, planes.draw_by_spec()))
    assert by_spec == [{"spec": "nuverse.runs", "planes": "0", "newest": ""}]


async def test_a_count_reads_every_direct_child_past_a_page(store):
    await store.do(fixed.plane(ROOT, parallel.serve.async_.SOURCE, id="big", name="Big"))
    for i in range(planes.PAGE + 1):
        await store.do(fixed.plane("big", parallel.serve.async_.SOURCE, id=f"k{i:03d}"))
    await store.do(fixed.cell("big", "x", id="c1", fabrics=[]))
    top = _made_here(_rows(await _frames(store, planes.draw_listing())))
    assert top == [_top("Big", "", "", "1", f"{planes.PAGE + 1}", "big")]


async def test_planes_redraws_a_shown_row_alone_and_ignores_planes_not_shown(store):
    await store.do(fixed.plane(ROOT, parallel.serve.async_.SOURCE, id="a", name="A"))
    await store.do(fixed.plane("a", parallel.serve.async_.SOURCE, id="deep", name="Deep"))
    session = _Recording()
    task = asyncio.create_task(nu.arun(planes.listing("x"), store.ctx.bind(Session, session)))
    try:
        await asyncio.sleep(0.5)
        idle = len(session.frames)
        # A cell on a plane the table does not show: no frame.
        await store.do(fixed.cell("deep", "x", id="c1", fabrics=[]))
        await asyncio.sleep(0.3)
        assert len(session.frames) == idle
        # A cell on a shown plane: its row alone, in place.
        await store.do(fixed.cell("a", "x", id="c2", fabrics=[]))
        await _polled(lambda: len(session.frames) > idle)
        later = [f.payload for f in session.frames[idle:]]
        assert all("rows" not in p for p in later)
        assert later[-1]["key"] == "a"
        assert later[-1]["row"] == _top("A", "", "", "1", "1", "a")
        # A cell's prog edited on a shown plane: no frame.
        drawn = len(session.frames)
        await store.do(nuspace.cell.set_prog("c2", "y"))
        await asyncio.sleep(0.3)
        assert len(session.frames) == drawn
        # The shown plane's icon: its row alone.
        await store.do(nuspace.cell.set_icon("a", "emoji:🌿"))
        await _polled(lambda: len(session.frames) > drawn)
        later = [f.payload for f in session.frames[drawn:]]
        assert all("rows" not in p for p in later)
        assert later[-1]["key"] == "a"
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def _polled(check, timeout: float = 5.0) -> None:
    """Wait until ``check()`` holds, or fail."""
    deadline = asyncio.get_running_loop().time() + timeout
    while not check():
        assert asyncio.get_running_loop().time() < deadline, "timed out"
        await asyncio.sleep(0.02)


# --- jobs --------------------------------------------------------------------------------


#: The Jobs plane the tests make: its name under root.
JP = "jp"

JOBS = nuspace.Cell.from_path("/" + JP).state(jobs.Jobs)
SELECTED = JOBS.selected


async def _jp(store) -> str:
    """The Jobs plane's id, found by its name under root."""
    return await store.read(plane_named(JP))


def _as(cell: str, term: nu.Nu, plane: str) -> nu.Nu:
    """``term`` as the Jobs plane's cell named ``cell`` would run it, inside its Here."""
    return inside(term, cell=nuspace.Cell.from_entry(ROOT, plane) / cell)


async def _job(store, name: str = "Nightly", *, system: bool = False) -> str:
    """The Jobs plane named ``jp``, and a job made by its ``new`` cell. ``system``: the system planes first."""
    if await _jp(store) == "":
        if system:
            await store.run(ensure() >> supervisor.PLANE.install(supervisor.PLANE))
        await store.installed(jobs.PLANE, name=JP)
    jp = await _jp(store)
    await store.run(_as("new", jobs.create(jp, nu.Str(name)), jp))
    return await store.read(SELECTED)


def _main(job: str) -> nu.Nu:
    return Space.indexes.by_name[job].ids["main"]


async def test_the_jobs_plane_registers_after_the_empty_plane_and_quickstart():
    specs = nuverse.extension().planes

    assert [p.name for p in specs[:3]] == ["empty", "quickstart", "jobs"]
    assert (jobs.PLANE.label, jobs.PLANE.icon) == ("Jobs", "briefcase")
    assert jobs.JOB not in specs


async def test_creating_a_job_makes_a_headless_plane_with_a_main_cell(store):
    job = await _job(store)
    row = await store.read(Space.nodes[job].extract())
    assert (row["kind"], row["spec"], row["prog"]) == (
        "plane",
        "nuverse.job",
        parallel.once.multiproc.SOURCE,
    )
    assert await store.read(Space.entries[await _jp(store)].children[job].name) == "Nightly"
    main = await store.read(_main(job))
    assert await _cells_of(store, job) == [("main", jobs.MAIN)]
    assert await store.read(nuspace.plane.children(job)) == [main]


async def test_a_job_named_as_another_takes_a_generated_name(store):
    job = await _job(store)
    again = await _job(store)
    assert again != job
    assert await store.read(nuspace.cell.title(nuspace.Cell.from_id(again))) != "Nightly"


async def test_a_new_job_runs_its_starter(store):
    job = await _job(store)
    main = await store.read(_main(job))
    scope: dict = {}
    exec(compile(jobs.MAIN, "main", "exec"), scope)  # noqa: S102
    out = scope["out"]
    await store.run(inside(out, cell=nuspace.Cell.from_id(main)))
    assert await store.read(State.nodes[main].extract()) == {"hello": "world"}


async def test_the_jobs_table_lists_jobs_only_and_selects_on_click(store):
    job = await _job(store, system=True)
    other = await _job(store, "Hourly")
    # A page nested under the Jobs plane is no job.
    await store.do(fixed.plane(await _jp(store), parallel.serve.async_.SOURCE, id="page"))
    await store.do(init.boot(job))
    await store.do(supervisor.supervise(job, policy=supervisor.ALWAYS, delay=5.0))
    rows = _rows(await _frames(store, jobs.draw_jobs(), plane=await _jp(store), cell="jobs"))
    stopped = {"label": "stopped", "tone": "neutral"}
    assert rows == [
        {"name": "Nightly", "boot": "boot", "restart": "always, 5s", "running": stopped, "id": job},
        {"name": "Hourly", "boot": "", "restart": "off", "running": stopped, "id": other},
    ]
    # Listed from the plane's state, the order the jobs were made in.
    assert await store.read(nu.list(JOBS.made.keys())) == [job, other]
    # The row click handed to ``select`` as the table's reaction hands it over: by key.
    click = nu.ForEachDo(nu.Iter(nu.Literal([{"row_index": 0, "key": other}])), jobs.select)
    await store.run(_as("jobs", click, await _jp(store)))
    assert await store.read(SELECTED) == other


async def test_a_running_job_shows_as_running(store):
    job = await _job(store, system=True)
    await store.do(nuspace.run.add(nuspace.Cell.from_id(job)))
    (row,) = _rows(await _frames(store, jobs.draw_jobs(), plane=await _jp(store), cell="jobs"))
    assert row["running"] == {"label": "running", "tone": "ok"}


async def test_the_jobs_table_redraws_a_jobs_row_when_it_runs_and_nothing_for_other_runs(store):
    job = await _job(store, system=True)
    jp = await _jp(store)
    await store.do(fixed.plane(ROOT, parallel.serve.async_.SOURCE, id="other", name="Other"))
    session = _Wired()
    term = _as("jobs", jobs.listing(nu.Str(jp)), jp)
    task = asyncio.create_task(nu.arun(term, store.ctx.bind(Session, session)))
    try:
        await _polled(lambda: any("rows" in f.payload for f in session.frames))
        await asyncio.sleep(0.3)
        drawn = len(session.frames)
        await store.do(nuspace.run.add(nuspace.Cell.from_id("other")))
        await asyncio.sleep(0.3)
        assert len(session.frames) == drawn
        await store.do(nuspace.run.add(nuspace.Cell.from_id(job)))
        await _polled(lambda: len(session.frames) > drawn)
        later = [f.payload for f in session.frames[drawn:]]
        assert all("rows" not in p for p in later)
        assert later[-1]["key"] == job
        assert later[-1]["row"]["running"] == {"label": "running", "tone": "ok"}
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def _restart(store, job: str, policy: str, delay: float) -> None:
    """The ``job`` cell's restart handler, the select and delay reading as given."""
    session = _Answering({"control": policy, "delay": delay})
    term = _as("job", jobs.apply_restart(nu.Str(job)), await _jp(store))
    await nu.arun(term, store.ctx.bind(Session, session))


def _policy(job: str) -> nu.Nu:
    held = supervisor.supervised()[job]
    return nu.List.of(held.policy.fallback(""), held.delay.fallback(-1.0))


async def test_boot_and_restart_settings_round_trip(store):
    job = await _job(store, system=True)
    await store.do(init.boot(job))
    await _restart(store, job, supervisor.ALWAYS, 2.5)
    assert await store.read(_policy(job)) == [supervisor.ALWAYS, 2.5]
    session = _Recording()
    draw = _as("job", jobs.draw_job(nu.Str(job)), await _jp(store))
    await nu.arun(draw, store.ctx.bind(Session, session))
    shown = {frame.ref[-1]: frame.payload for frame in session.frames}
    assert (shown["boot"], shown["control"], shown["delay"]) == (True, "always", 2.5)
    assert shown["editor"] == jobs.MAIN
    # Asked again while supervised: the new policy holds. No delay backs off.
    await _restart(store, job, supervisor.ON_FAILURE, 0.0)
    assert await store.read(_policy(job)) == [supervisor.ON_FAILURE, -1.0]
    # Off takes the job off the supervisor, twice as well as once.
    await _restart(store, job, "off", 3.0)
    await _restart(store, job, "off", 3.0)
    assert await store.read(_policy(job)) == ["", -1.0]


async def test_saving_a_jobs_code_rewrites_its_main_cell(store):
    job = await _job(store)
    main = await store.read(_main(job))
    edited = jobs.MAIN.replace('"world"', '"there"')
    await store.run(_as("job", jobs.save(nu.Str(job), nu.Str(edited)), await _jp(store)))
    assert await store.read(Space.nodes[main].prog) == edited
    assert await store.read(Space.nodes[main].prog_version) == 2


async def test_deleting_a_job_cleans_boot_and_supervision(store):
    job = await _job(store, system=True)
    await store.do(init.boot(job))
    await store.do(supervisor.supervise(job, policy=supervisor.ALWAYS, delay=1.0))
    await store.run(_as("job", jobs.remove(nu.Str(job)), await _jp(store)))
    assert await store.read(nuspace.cell.exists(nuspace.Cell.from_id(job))) is False
    kids = await store.read(nuspace.plane.children(await _jp(store)))
    assert [k for k in kids if await store.read(Space.nodes[k].kind) == "plane"] == []
    assert await store.read(nu.list(JOBS.made.keys())) == []
    assert await store.read(init.boot_list().contains(job)) is False
    assert await store.read(_policy(job)) == ["", -1.0]
    assert await store.read(SELECTED) == ""


def test_every_plane_names_a_core_prog():
    """Every plane ``+`` offers runs on a parallel prog; system planes bring their own installs."""
    specs = [s for s in nuverse.extension().planes if not s.name.startswith(".")]

    assert all(
        spec.install.prog in (DocPlane.SOURCE, parallel.once.multiproc.SOURCE)
        for spec in (*specs, jobs.JOB)
    )
    assert {spec.name: spec.install.prog for spec in specs} == dict.fromkeys(
        ("empty", "quickstart", "jobs", "runs", "workers", "planes"), DocPlane.SOURCE
    )
    assert jobs.JOB.install.prog == parallel.once.multiproc.SOURCE
