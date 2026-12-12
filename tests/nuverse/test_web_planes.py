"""The web planes the device ships with: home, settings, search, their cells, and the search op.

A cell's prog is run here the way a program is: its module built, then its
``draw`` (or ``out``) evaluated against the store with a recording session
bound, so what it would draw is read off the frames it sends.
"""

from __future__ import annotations

import asyncio

import pytest
from _support import fixed
from _support.entities import Note, Plain, registered, write
from _support.kept import NOTHING, kept_props
from _support.made import MADE
from _support.system import install_favorites, install_roles, install_searches

import nu
import nuspace
import nuspace.web as web
import nustd.kv
import nuverse
from nuspace.kernel.here import inside
from nuspace.shapes import ROOT, Space
from nuspace.shapes.node import NOOP
from nuspace.utils.tree import entry, parent_of
from nustd.ui import Session
from nuverse.plane import DocPlane
from nuverse.progs import parallel
from nuverse.system_planes import home
from nuverse.system_planes.search import plane as search
from nuverse.system_planes.settings import plane as settings


NOTE = "testing.Note"
PLAIN = "testing.Plain"


async def do(store, term):
    return await store.run(nuspace.atomic(term))


#: A plane's prog: it runs no cell.
PROG = "def out():\n    return nu.Noop()\n"


@pytest.fixture(autouse=True)
def testing_kinds(monkeypatch):
    """The test kinds registered as ``testing.Note`` and ``testing.Plain``, as nuspace's test extension did."""
    registered(monkeypatch)


def plane(pid: str, parent: str = ROOT, **kw):
    """``nuspace.plane.add`` of plane ``pid`` under ``parent``, named after its id unless told otherwise."""
    kw.setdefault("name", pid)
    return fixed.plane(parent, PROG, id=pid, **kw)


def ensure() -> nu.Nu:
    """The install trees these planes need: the role planes, the searches folder, Favorites."""
    return install_roles() >> install_searches() >> install_favorites()


class _Notify:
    """A browser notify nobody fires: the subscription a cell's arm opens."""

    def __init__(self) -> None:
        self.callbacks: list = []

    def bind(self, cb) -> None:
        self.callbacks.append(cb)

    def unbind(self, cb) -> None:
        self.callbacks = [c for c in self.callbacks if c is not cb]

    def close(self) -> None:
        self.callbacks = []


class _Recording:
    """A session that keeps the frames it is sent, answers reads off ``values`` and subscribes."""

    def __init__(self, values: dict | None = None) -> None:
        self.frames: list = []
        self.values = values or {}
        self.notifies: dict = {}

    async def send(self, frame: object) -> None:
        self.frames.append(frame)

    async def aread(self, path: tuple[str, ...], field: str | None = None) -> object:
        return self.values.get(tuple(path), nu.lang.NULL)

    def subscribe(self, path: tuple[str, ...], event: str | None = None) -> _Notify:
        return self.notifies.setdefault(tuple(path), _Notify())

    def last(self, ref: tuple) -> object:
        """The last payload sent to ``ref``, None when none or an erase."""
        for frame in reversed(self.frames):
            if frame.ref == ref:
                return None if frame.op == "remove" else frame.payload
        return None


def _built(source: str) -> dict:
    namespace: dict = {}
    exec(compile(source, "cell", "exec"), namespace)  # noqa: S102
    return namespace


async def _framed(store, term: nu.Nu, values: dict | None = None) -> list[tuple]:
    """One draw, in order: ``(ref path, payload)``, ``None`` for an erase."""
    session = _Recording(values)
    await nu.arun(term, store.ctx.bind(Session, session))
    return [(f.ref, None if f.op == "remove" else f.payload) for f in session.frames]


async def _frames(store, term: nu.Nu, values: dict | None = None) -> dict:
    """One draw: ``{ref path: payload}``, the last write to a path winning."""
    return dict(await _framed(store, term, values))


async def _live(store, term: nu.Nu) -> tuple[_Recording, asyncio.Task]:
    """``term`` running against the store, drawing into a recording session."""
    session = _Recording()
    task = asyncio.create_task(nu.arun(term, store.ctx.bind(Session, session)))
    await asyncio.sleep(0)
    return session, task


async def _stop(task: asyncio.Task) -> None:
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def _until(check, timeout: float = 3.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while not check():
        assert asyncio.get_running_loop().time() < deadline, "timed out"
        await asyncio.sleep(0.01)


async def _quiet(session: _Recording, seconds: float = 1.0) -> int:
    """Frames after ``seconds`` with nothing written."""
    await asyncio.sleep(seconds)
    return len(session.frames)


ALL_CELLS = [*home.CELLS, *settings.CELLS, *search.CELLS]


@pytest.mark.parametrize("cell", ALL_CELLS, ids=lambda c: c[0])
def test_each_cell_builds_and_validates(cell):
    _, source = cell
    out = _built(source)["out"]
    term = inside(out(), cell=nuspace.Cell.from_id("home_x"))
    nu.validate(nu.compile(term))


async def test_settings_draws_the_space_versions_and_nav(store):
    await store.run(ensure())
    await do(store, Space.info.path.set("/tmp/garden") >> Space.info.opened_at.set(1.0))
    drawn = list((await _frames(store, settings.draw())).values())
    assert {"value": "garden"} in drawn and {"value": "/tmp/garden"} in drawn
    assert {"value": settings.VERSIONS["nuspace"]} in drawn
    assert {"ts": 1000.0, "mode": "duration"} in drawn
    links = [p for p in drawn if isinstance(p, dict) and "href" in p]
    assert [p["title"] for p in links if "description" in p] == ["Home", "Search", "Settings"]
    assert {p["href"] for p in links} >= {settings.DOCS, settings.SOURCE}
    assert {"keys": ["mod", ","]} in drawn


async def test_settings_leaves_out_a_role_not_set(store):
    await store.run(ensure())
    await do(store, web.Web.roles.set_item("search", ""))
    frames = await _framed(store, settings.draw())
    links = [p for _, p in frames if isinstance(p, dict) and "description" in p]
    assert {p["title"] for p in links} == {"Home", "Settings"}
    assert any(p is None for _, p in frames)  # the search row erased


async def test_install_then_home_is_a_system_editable_plane(store):
    await store.run(ensure())
    home_plane = await store.read(web.Web.roles["home"])
    assert await store.read(kept_props(home_plane)) == {"editable": True, "width": None}
    with pytest.raises(nuspace.errors.Refused):
        await do(store, nuspace.cell.remove(nuspace.Cell.from_id(home_plane)))
    # The searches folder holds its name under root.
    with pytest.raises(nuspace.errors.Exists):
        await do(store, nuspace.plane.add(ROOT, PROG, name=search.SEARCHES))
    # No name is a reserved id: a user plane may take one.
    await do(store, plane("home"))
    await do(store, plane("searches"))


# --- Search ---------------------------------------------------------------------------


async def _garden(store) -> None:
    """Notes in two cells, on a plane and at root (the space's), and plain items beside them."""
    await do(store, plane("p1"))
    for c in ("c1", "c2"):
        await do(store, fixed.cell("p1", "x = 1", id=c, fabrics=[]))
    await store.run(
        write(Note, "c1", "a", body="Tomato needs sun", stars=4.0)
        >> write(Note, "c1", "b", body="Basil", stars=1.0, done=True)
        >> write(Note, "c2", "a", body="Buy TOMATO seeds", stars=2.0)
        >> write(Note, "p1", "t", body="Tomato plan", stars=5.0, done=True)
        >> write(Note, ROOT, "r", body="Read me")
        >> write(Plain, "c1", "z", body="tomato, plainly")
    )


async def _searched(store, request, **kwargs: object) -> str:
    await store.run(ensure())
    await store.run(search.search(request, into=MADE, **kwargs))
    return await store.run(MADE)


async def _hits(store, pid: str) -> list[tuple]:
    hits = nuspace.Cell.from_id(pid).state(search.Search).hits
    got = await store.read(nu.If(hits.exists(), hits.extract(), nu.Literal([])))
    return [(h["kind"], h["node"], h["key"]) for h in got]


async def _run(store, pid: str) -> None:
    """The search's own cell, run to its end on this store, as its run would."""
    (cell,) = await store.read(nuspace.plane.children(pid))
    source = await store.read(Space.nodes[cell].prog)
    out = _built(source)["out"]
    await store.run(inside(out(), cell=nuspace.Cell.from_id(cell)))


def test_describe_says_what_was_asked():
    assert search.describe({NOTE: {"text": "tomato", "min_stars": 3.0, "done": True}}) == (
        "Note-tomato-min_stars-3.0-done"
    )
    assert search.describe({NOTE: {}, PLAIN: {}}) == "Note-all-Plain-note-all"
    assert search.describe({}) == "Nothing-asked"


async def test_search_makes_a_plane_under_searches_its_state_and_its_run(store):
    request = {NOTE: {"text": "tomato"}}
    pid = await _searched(store, request)
    folder = await store.read(search.folder())
    assert await store.read(parent_of(pid)) == folder
    assert await store.read(entry(folder, pid).name) == "Note-tomato"
    assert await store.read(Space.nodes[pid].prog) == parallel.once.multiproc.SOURCE
    assert await store.read(kept_props(pid)) == NOTHING
    (cell,) = await store.read(nuspace.plane.children(pid))
    assert await store.read(Space.nodes[cell].prog) == search.source(request)
    state = nuspace.Cell.from_id(pid).state(search.Search)
    assert await store.read(state.request) == request
    assert await store.read(nuspace.run.any_live(pid)) is True


async def test_the_cell_finds_hits_in_cells_planes_and_the_space(store):
    await _garden(store)
    pid = await _searched(store, {NOTE: {"text": "tomato"}})
    await _run(store, pid)
    assert await _hits(store, pid) == [
        (NOTE, "c1", "a"),
        (NOTE, "c2", "a"),
        (NOTE, "p1", "t"),
    ]
    state = nuspace.Cell.from_id(pid).state(search.Search)
    assert await store.read(state.finished_at.exists()) is True


async def test_items_of_a_removed_cell_are_not_found(store):
    await _garden(store)
    await do(store, nuspace.cell.remove(nuspace.Cell.from_id("c2")))
    pid = await _searched(store, {NOTE: {"text": "tomato"}})
    await _run(store, pid)
    assert (NOTE, "c2", "a") not in await _hits(store, pid)


async def test_an_unknown_kind_is_passed_by_and_the_search_finishes(store):
    pid = await _searched(store, {"nobody.Kind": {"x": 1}})
    await _run(store, pid)
    assert await _hits(store, pid) == []
    state = nuspace.Cell.from_id(pid).state(search.Search)
    assert await store.read(state.finished_at.exists()) is True


async def test_keywords_left_out_stay_unset(store):
    await _garden(store)
    everything = await _searched(store, {NOTE: {}})
    await _run(store, everything)
    assert len(await _hits(store, everything)) == 5
    stars = await _searched(store, {NOTE: {"min_stars": 2.0}})
    await _run(store, stars)
    assert [h[1:] for h in await _hits(store, stars)] == [
        ("c1", "a"),
        ("c2", "a"),
        ("p1", "t"),
    ]
    both = await _searched(store, {NOTE: {"text": "tomato", "done": True}})
    await _run(store, both)
    assert [h[1:] for h in await _hits(store, both)] == [("p1", "t")]


async def test_kinds_are_searched_each_on_their_own(store):
    await _garden(store)
    pid = await _searched(store, {PLAIN: {}, NOTE: {"text": "basil"}})
    await _run(store, pid)
    assert await _hits(store, pid) == [(PLAIN, "c1", "z"), (NOTE, "c1", "b")]


# --- The search viewer's cells ------------------------------------------------------------


class _Chosen(nu.Shape):
    """The viewer plane's own state, as its pick and results cells declare it."""

    picked = nustd.kv.StrRef.slot()
    newest = nustd.kv.StrRef.slot()
    shown = nustd.kv.StrRef.slot()


#: The viewer plane these tests run its cells in: its id is minted in a space.
VIEWER = "p_search"

CHOSEN = nuspace.Cell.from_id(VIEWER).state(_Chosen)

# Where the viewer's cells draw, as the browser is sent it.
FORM_KIND = ("ask", "0", "0")
FORM_FORMS = ("ask", "0", "1")
FORM_NONE = ("ask", "1")
PICK_SELECT = ("head", "1")
RESULTS_STATE = ("results", "0", "0")
RESULTS_COUNT = ("results", "0", "1")
RESULTS_EMPTY = ("results", "1")
RESULTS_HITS = ("results", "3")


def _viewer(source: str, call: str, *args: object) -> nu.Nu:
    """A viewer cell's ``call``, built from its source and run as that cell of the viewer plane.

    The viewer is placed first, where missing: a plane under :data:`VIEWER` with its cells by name.
    """
    term = _built(source)[call](*args)
    name = next(n for n, src in search.CELLS if src == source)
    cells = [fixed.cell(VIEWER, NOOP, id=f"{VIEWER}_{n}", name=n) for n, _ in search.CELLS]
    viewer = fixed.plane(ROOT, NOOP, id=VIEWER, name=VIEWER) >> nu.Sequential(*cells)
    placed = nuspace.atomic(nu.IfDo(Space.nodes.contains(VIEWER).not_(), viewer))
    return placed >> inside(term, cell=nuspace.Cell.from_entry(ROOT, VIEWER) / name)


@pytest.fixture
def ours(monkeypatch):
    """The viewer offers the tests' kinds only, not every other installed one."""
    kept = {name: kind for name, kind in search.kinds().items() if name in (NOTE, PLAIN)}
    monkeypatch.setattr(search, "kinds", lambda: kept)


@pytest.mark.usefixtures("ours")
async def test_the_form_offers_the_kinds_with_a_search_form_and_draws_each(store):
    await store.run(ensure())
    framed = await _framed(store, _viewer(search.FORM, "draw"))
    got = dict(framed)
    options = next(p for r, p in framed if r == FORM_KIND)
    # Plain has a match but no search form: searched when asked, never offered.
    assert options == {"options": [{"value": NOTE, "label": "Note"}]}
    assert got[FORM_KIND] == NOTE
    # The note's filters, its own search form, drawn in the form named by its match keywords.
    # Each is drawn as declared (an init, no value), so what was typed stays.
    note = (*FORM_FORMS, "0")
    assert got[(*note, "text")] is None
    assert got[(*note, "min_stars", "control")] is None
    assert got[(*note, "done", "control")] is None
    # Shown (picked) before its filters are drawn, so no other kind's form flashes.
    assert framed[0] == (note, None)


async def test_the_form_says_so_when_no_kind_is_installed(store, monkeypatch):
    monkeypatch.setattr(search, "kinds", dict)
    await store.run(ensure())
    got = await _frames(store, _viewer(search.FORM, "out"))
    # The empty state is drawn as declared, and the bar never is.
    assert FORM_NONE in got
    assert FORM_KIND not in got


@pytest.mark.usefixtures("ours")
async def test_the_forms_button_makes_a_search_of_what_was_filled_in(store):
    await store.run(ensure())
    note = (*FORM_FORMS, "0")
    values = {FORM_KIND: NOTE, note: {"text": "  tomato ", "min_stars": None, "done": True}}
    await _framed(store, _viewer(search.FORM, "go"), values)
    kids = nuspace.plane.children(search.folder())
    (pid,) = await store.read(kids)
    state = nuspace.Cell.from_id(pid).state(search.Search)
    assert await store.read(state.request) == {NOTE: {"text": "tomato", "done": True}}
    assert await store.read(nuspace.cell.title(nuspace.Cell.from_id(pid))) == "Note-tomato-done"
    stars = {**values, note: {"text": "", "min_stars": 3.0, "done": True}}
    await _framed(store, _viewer(search.FORM, "go"), stars)
    newest = (await store.read(kids))[-1]
    newest_state = nuspace.Cell.from_id(newest).state(search.Search)
    assert await store.read(newest_state.request) == {NOTE: {"min_stars": 3.0, "done": True}}


def test_a_forms_values_ask_only_what_was_filled_in():
    values = {"text": " basil ", "type": "", "min": None, "done": False, "on": True, "n": 0.0}
    assert search.keywords(values) == {"text": "basil", "on": True, "n": 0.0}
    assert search.keywords(None) == {}


async def test_pick_lists_searches_newest_first_and_shows_the_newest(store):
    old = await _searched(store, {NOTE: {}}, name="old")
    new = await _searched(store, {NOTE: {}}, name="new")
    framed = await _framed(store, _viewer(search.PICK, "draw"))
    select = [payload for ref, payload in framed if ref == PICK_SELECT]
    assert select == [
        {"options": [{"value": new, "label": "new"}, {"value": old, "label": "old"}]},
        new,
    ]
    assert await store.read(CHOSEN.shown) == new


async def test_pick_lists_nothing_before_any_search(store):
    await store.run(ensure())
    framed = await _framed(store, _viewer(search.PICK, "draw"))
    select = [payload for ref, payload in framed if ref == PICK_SELECT]
    assert select == [{"options": []}, ""]


async def test_pick_follows_a_search_made_while_it_runs(store):
    old = await _searched(store, {NOTE: {}}, name="old")
    session, task = await _live(store, _viewer(search.PICK, "out"))

    def options() -> list:
        sent = [f.payload for f in session.frames if f.ref == PICK_SELECT]
        return [p["options"] for p in sent if isinstance(p, dict)]

    try:
        await _until(lambda: options() and options()[-1] == [{"value": old, "label": "old"}])
        new = await _searched(store, {NOTE: {}}, name="new")
        await _until(lambda: [o["value"] for o in options()[-1]] == [new, old])
        await _until(lambda: session.last(PICK_SELECT) == new)
        assert not task.done()
        assert await store.read(CHOSEN.shown) == new
    finally:
        await _stop(task)


async def test_results_follow_hits_as_they_land_and_end_once_done(store):
    await _garden(store)
    pid = await _searched(store, {NOTE: {"text": "tomato"}})
    session, task = await _live(store, _viewer(search.RESULTS, "shown", nu.Str(pid)))
    state = nuspace.Cell.from_id(pid).state(search.Search)
    try:
        await _until(lambda: session.last(RESULTS_COUNT) == {"value": "0 hits"})
        assert session.last(RESULTS_STATE) == {"label": "Searching", "tone": "info"}
        assert not task.done()
        await do(store, state.hits.append({"kind": NOTE, "node": "c1", "key": "a"}))
        await _until(lambda: session.last(RESULTS_COUNT) == {"value": "1 hit"})
        await do(store, state.finished_at.set(1.0))
        await asyncio.wait_for(task, 3.0)
        assert session.last(RESULTS_STATE) == {"label": "Done", "tone": "ok"}
        assert session.last(RESULTS_COUNT) == {"value": "1 hit"}
        # Row 0 of the hits table: the kind's str, its kind, where it lives.
        assert session.last((*RESULTS_HITS, "0", "0", "0", "0")) == {"value": "Tomato needs sun"}
        assert session.last((*RESULTS_HITS, "0", "1")) == {"label": "Note"}
        # The hit links to its cell's plane by permalink, titled with its name.
        link = session.last((*RESULTS_HITS, "0", "2", "0"))
        assert link["href"] == "/c/@p1" and link["title"] == "p1"
        assert session.last((*RESULTS_HITS, "0", "2", "1")) == {"value": "cell \u00b7 a"}
    finally:
        await _stop(task)


@pytest.mark.parametrize(
    ("kind", "node", "said"),
    [("testing.Gone", "c1", "No kind testing.Gone installed that draws a hit")],
)
async def test_results_say_so_when_a_hit_cannot_be_drawn(store, kind, node, said):
    await _garden(store)
    pid = await _searched(store, {NOTE: {}})
    state = nuspace.Cell.from_id(pid).state(search.Search)
    await do(
        store,
        state.hits.append({"kind": kind, "node": node, "key": "a"}) >> state.finished_at.set(1.0),
    )
    got = await _frames(store, _viewer(search.RESULTS, "shown", nu.Str(pid)))
    assert got[RESULTS_COUNT] == {"value": "1 hit"}
    assert got[(*RESULTS_HITS, "0", "0", "1")] == {"value": f"Cannot draw this hit: {said}"}


async def test_a_hit_of_a_kind_without_str_shows_its_repr_as_text(store):
    await _garden(store)
    await store.run(write(Plain, "c1", "z", body="tomato, plainly"))
    pid = await _searched(store, {NOTE: {}})
    state = nuspace.Cell.from_id(pid).state(search.Search)
    await do(
        store,
        state.hits.append({"kind": PLAIN, "node": "c1", "key": "z"}) >> state.finished_at.set(1.0),
    )
    got = await _frames(store, _viewer(search.RESULTS, "shown", nu.Str(pid)))
    assert got[(*RESULTS_HITS, "0", "0", "0", "0")] == {"value": "{'body': 'tomato, plainly'}"}


async def test_results_say_when_nothing_was_found_or_searched(store):
    pid = await _searched(store, {NOTE: {"text": "zzz"}})
    await _run(store, pid)
    got = await _frames(store, _viewer(search.RESULTS, "shown", nu.Str(pid)))
    assert got[RESULTS_COUNT] == {"value": "0 hits"}
    assert got[RESULTS_EMPTY]["label"] == "Nothing found"
    none = await _frames(store, _viewer(search.RESULTS, "none"))
    assert none[RESULTS_EMPTY]["label"] == "No searches yet"


# --- The specs and their install trees -----------------------------------------------------------


SPECS = {
    ".home": home.plane.PLANE,
    ".search": search.PLANE,
    ".settings": settings.PLANE,
}


@pytest.mark.parametrize("name", list(SPECS))
def test_each_role_plane_is_a_dot_named_autoseed_spec_on_the_async_core_prog(name):
    spec = SPECS[name]
    assert (spec.name, spec.autoseed) == (name, True)
    assert spec in nuverse.extension().planes


async def test_the_role_planes_record_their_spec_and_run_the_doc_plane(store):
    await store.run(install_roles() >> install_searches())
    roles = await store.read(web.Web.roles.extract())
    for role, name in (("home", ".home"), ("search", ".search"), ("settings", ".settings")):
        node = await store.read(Space.nodes[roles[role]].extract())
        assert (node["spec"], node["prog"]) == (f"nuverse.{name}", DocPlane.SOURCE)
    folder = await store.read(Space.nodes[await store.read(search.folder())].extract())
    assert (folder["spec"], folder["prog"]) == ("", NOOP)


async def test_the_search_install_tree_makes_the_viewer_and_the_folder_once(store):
    await store.run(search.PLANE.install(search.PLANE))
    held = await store.read(web.Web.roles["search"])
    folder = await store.read(search.folder())
    assert (held != "", folder != "") == (True, True)
    await store.run(search.PLANE.install(search.PLANE, parent=ROOT, name="again"))
    assert await store.read(web.Web.roles["search"]) == held
    assert await store.read(search.folder()) == folder


async def roles(store):
    return await store.read(web.Web.roles.extract())


async def name_of(store, pid: str) -> str:
    return await store.read(entry(ROOT, pid).name)


def ensure_all() -> nu.Nu:
    """What a space's init makes of these planes: the role planes, the searches folder, Favorites."""
    return ensure()


async def test_install_roles_without_roles_mints_a_system_plane_per_role(store):
    await store.run(install_roles())
    held = await roles(store)
    assert set(held) == set(web.ROLES)
    assert len(set(held.values())) == 3
    for pid in held.values():
        assert await store.read(Space.nodes[pid].kind) == "plane"
        assert await store.read(Space.nodes[pid].system) is True
        assert await store.read(kept_props(pid)) == {"editable": True, "width": None}
    await store.run(install_roles())
    assert await roles(store) == held


async def test_install_roles_leaves_a_role_that_is_set_alone(store):
    await do(store, plane("mine", name="Mine"))
    await do(store, web.set_role("home", "mine"))
    await store.run(install_roles())
    held = await roles(store)
    assert held["home"] == "mine"
    assert await name_of(store, "mine") == "Mine"
    assert await store.read(nuspace.plane.children("mine")) == []
    # The other two were made.
    for pid in (held["search"], held["settings"]):
        assert await store.read(Space.nodes[pid].kind) == "plane"


async def test_install_roles_remakes_a_role_whose_plane_has_no_node(store):
    await store.run(install_roles())
    await do(store, web.Web.roles.set_item("settings", "gone"))
    await store.run(install_roles())
    held = await roles(store)
    assert held["settings"] not in ("gone", "")
    assert await store.read(Space.nodes[held["settings"]].kind) == "plane"
    assert await store.read(Space.nodes[held["settings"]].system) is True
    # The first Settings plane is still there under its name: the new one takes another.
    assert await name_of(store, held["settings"]) != ""


async def test_install_roles_mints_a_role_plane_even_with_a_plane_named_like_the_role(store):
    await do(store, plane("home", name=home.NAME))
    await store.run(install_roles())
    held = (await roles(store))["home"]
    assert await store.read(Space.nodes[held].kind) == "plane"
    # The name is taken: the role plane gets another, the role finds it all the same.
    assert await name_of(store, held) != home.NAME
    assert await name_of(store, "home") == home.NAME


async def test_install_makes_the_web_planes_once(store):
    await store.run(ensure_all())
    roles = await store.read(web.Web.roles.extract())
    assert set(roles) == {"home", "search", "settings"}
    home = roles["home"]
    await do(store, nuspace.cell.rename(nuspace.Cell.from_id(home), "my-home"))
    await store.run(ensure_all())
    assert await store.read(web.Web.roles.extract()) == roles
    folder = await store.read(search.folder())
    assert folder != ""
    for pid in (*roles.values(), folder):
        assert await store.read(Space.nodes[pid].system) is True
    assert await store.read(entry(ROOT, home).name) == "my-home"
    assert await store.read(kept_props(home)) == {"editable": True, "width": None}
    assert await store.read(kept_props(folder)) == NOTHING
    cells = await store.read(nuspace.plane.children(home))
    names = [await store.read(entry(home, c).name) for c in cells]
    assert names == ["space", "history", "now"]


# --- Search by kind, its cost ------------------------------------------------------------------


async def test_a_search_walks_only_the_live_holders_of_its_kind(store, monkeypatch):
    """The search cell's walk, run in its plane: one kind's live holders, never another kind's."""
    from virtuals.container import container_ops

    import nuspace
    from nuspace.kernel.here import inside

    scanned = []
    strict, absent = container_ops._strict_child_scan, container_ops.scan_or_absent

    def counted(original):
        def scan(*args, **kwargs):
            for row in original(*args, **kwargs):
                scanned.append(row)
                yield row

        return scan

    monkeypatch.setattr(container_ops, "_strict_child_scan", counted(strict))
    monkeypatch.setattr(container_ops, "scan_or_absent", counted(absent))

    ops = fixed.plane(ROOT, "s", id="p", name="p")
    for c in ("c1", "c2", *(f"o{i}" for i in range(30))):
        ops = ops >> fixed.cell("p", "s", id=c, name=c)
    await store.run(nuspace.atomic(ops))
    await store.run(
        write(Note, "c1", "a", body="tomato in a cell")
        >> write(Note, "c2", "a", body="tomato, removed")
        >> write(Note, "p", "t", body="tomato on a plane")
        >> write(Note, ROOT, "r", body="tomato in the space")
        >> write(Plain, "o0", "z", body="tomato, plainly")
        >> nuspace.atomic(nuspace.cell.remove(nuspace.Cell.from_id("c2")))
    )

    async def searched(finder: str) -> tuple[list, int]:
        await store.run(nuspace.atomic(fixed.plane(ROOT, "s", id=finder, name=finder)))
        await store.run(nuspace.atomic(fixed.cell(finder, "s", id=f"{finder}_x", name="x")))
        scanned.clear()
        await store.run(
            inside(
                search.run({NOTE: {"text": "tomato"}}),
                cell=nuspace.Cell.from_entry(finder, f"{finder}_x"),
            )
        )
        reads = len(scanned)
        hits = nuspace.Cell.from_id(finder).state(search.Search).hits
        got = await store.read(hits.extract())
        return [(h["kind"], h["node"], h["key"]) for h in got], reads

    few, few_reads = await searched("s1")
    assert few == [(NOTE, "c1", "a"), (NOTE, "p", "t"), (NOTE, ROOT, "r")]
    # Thirty holders of another kind: the same hits, and nothing more scanned.
    for i in range(1, 30):
        await store.run(write(Plain, f"o{i}", "z", body="tomato, plainly"))
    many, many_reads = await searched("s2")
    assert many == few
    assert many_reads == few_reads > 0
