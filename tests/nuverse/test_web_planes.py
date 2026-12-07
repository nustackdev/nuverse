"""The web planes the device ships with: home, settings, search, and their cells.

A cell's prog is run here the way a program is: its module built, then its
``draw`` (or ``out``) evaluated against the store with a recording session
bound, so what it would draw is read off the frames it sends.
"""

from __future__ import annotations

import asyncio

import pytest
from _support import fixed
from _support.system import install_favorites, install_roles

import nu
import nuspace
import nuspace.web as web
import nustd.kv
import nuverse
from nuspace.kernel.here import inside
from nuspace.kernel.init import plane_named
from nuspace.shapes import ROOT, Space
from nuspace.shapes.node import NOOP
from nuspace.utils.tree import entry
from nustd.ui import Session
from nuverse.cells._editing import Text
from nuverse.entities.file import File
from nuverse.progs import parallel
from nuverse.system_planes import home
from nuverse.system_planes.search import plane as search
from nuverse.system_planes.settings import plane as settings


async def do(store, term):
    return await store.run(nuspace.atomic(term))


#: A plane's prog: it runs no cell.
PROG = "def out():\n    return nu.Noop()\n"


def plane(pid: str, parent: str = ROOT, **kw):
    """``nuspace.plane.add`` of plane ``pid`` under ``parent``, named after its id unless told otherwise."""
    kw.setdefault("name", pid)
    return fixed.plane(parent, PROG, id=pid, **kw)


def ensure() -> nu.Nu:
    """The install trees these planes need: the role planes, Favorites."""
    return install_roles() >> install_favorites()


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

    def ops(self, ref: tuple) -> list[str]:
        """What was sent to ``ref``, in order: each frame's op."""
        return [f.op for f in self.frames if f.ref == ref]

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


async def _drawn(store, term: nu.Nu) -> _Recording:
    """One draw, the session it was sent to."""
    session = _Recording()
    await nu.arun(term, store.ctx.bind(Session, session))
    return session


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
    assert await store.read(web.view(home_plane)) == {"editable": True, "width": "doc"}
    with pytest.raises(nuspace.errors.Refused):
        await do(store, nuspace.cell.remove(nuspace.Cell.from_id(home_plane)))
    # No name is a reserved id: a user plane may take one.
    await do(store, plane("home"))
    await do(store, plane("search"))


# --- Search ---------------------------------------------------------------------------


#: Where the search cell draws, as the browser is sent it.
ASK = ("search", "0")
SAID = ("search", "1")
EMPTY = ("search", "2")
HITS = ("search", "3")
MORE = ("search", "4")


def _kept(term: nu.Nu) -> nu.Nu:
    """``term`` in one commit, its marked strings kept in the index, as a cell's prog writes them."""
    return nuspace.search.indexed(nuspace.atomic(term))


async def _texts(store) -> None:
    """Texts in two cells of a plane and at root, a file named in a third cell, and a plain string."""
    await do(store, plane("p1"))
    for c in ("c1", "c2", "c3"):
        await do(store, fixed.cell("p1", "x = 1", id=c, fabrics=[]))
    item = nuspace.Cell.from_id("c3").entity(File, "value")
    await store.run(
        _kept(nuspace.Cell.from_id("c1").state(Text).text.set("Basil likes the sun"))
        >> _kept(nuspace.Cell.from_id("c2").state(Text).text.set("Water the tomatoes"))
        >> _kept(nuspace.Cell.from_id(ROOT).state(Text).text.set("Space wide tomato plan"))
        >> _kept(item.set({"blob": "b1", "mime": "image/png", "size": 2048}))
        >> _kept(item.name.set("basil.png"))
        >> _kept(nuspace.Cell.from_id("c1").state(_Plain).plain.set("basil, unmarked"))
    )


class _Plain(nu.Shape):
    """A cell's plain string: never indexed."""

    plain = nustd.kv.StrRef.slot()


def _searching(term: nu.Nu) -> nu.Nu:
    """``term`` run as the search cell of a viewer plane, placed first where missing."""
    viewer = fixed.plane(ROOT, NOOP, id="s", name="s") >> fixed.cell(
        "s", NOOP, id="s_x", name=search.CELL
    )
    placed = nuspace.atomic(nu.IfDo(Space.nodes.contains("s_x").not_(), viewer))
    return placed >> inside(term, cell=nuspace.Cell.from_entry(ROOT, "s") / search.CELL)


def _asked(*steps) -> nu.Nu:
    """``steps`` (``search.ask`` or ``search.page`` with their query) run on one cursor and count, as the cell holds them."""

    def run(cursor, drawn):
        return nu.Sequential(*(step(q, cursor, drawn) for step, q in steps))

    return _searching(nu.let(run, cursor=None, drawn=0))


def _row(got: dict, i: int) -> dict:
    """Row ``i`` of the hits as drawn: its head, snippet, kind, where and field."""
    row = (*HITS, str(i))
    return {
        "head": got.get((*row, "0", "0")),
        "snippet": got.get((*row, "0", "1")),
        "kind": got.get((*row, "1")),
        "where": got.get((*row, "2", "0")),
        "field": got.get((*row, "2", "1")),
    }


async def test_a_blank_query_asks_for_words_and_draws_no_hit(store):
    got = await _frames(store, _asked((search.ask, "   ")))
    assert got[EMPTY]["label"] == "Search the space"
    assert got[HITS] is None and got[MORE] is None and got[SAID] is None


async def test_a_cells_text_is_found_and_drawn_with_its_path_snippet_and_plane(store):
    await _texts(store)
    got = await _frames(store, _asked((search.ask, "likes")))
    assert got[SAID] == {"value": "1 hit"}
    assert got[EMPTY] is None and got[MORE] is None
    row = _row(got, 0)
    assert row["head"] == {"value": "/p1/c1"}
    assert row["snippet"] == {"value": "Basil likes the sun"}
    assert row["kind"] == {"label": "Cell"}
    assert row["where"]["href"] == "/c/@p1" and row["where"]["title"] == "p1"
    assert row["field"] == {"value": "text"}


async def test_a_files_name_is_found_and_drawn_with_its_kinds_str(store):
    await _texts(store)
    got = await _frames(store, _asked((search.ask, "basil.png")))
    row = _row(got, 0)
    assert row["head"] == {"value": "basil.png · 2.0 KB"}
    assert row["kind"] == {"label": "File"}
    assert row["field"] == {"value": "name"}
    assert got[SAID] == {"value": "1 hit"}


async def test_every_word_is_a_prefix_and_a_plain_string_is_never_found(store):
    await _texts(store)
    got = await _frames(store, _asked((search.ask, "bas")))
    heads = {_row(got, i)["head"]["value"] for i in range(2)}
    assert heads == {"/p1/c1", "basil.png · 2.0 KB"}
    assert got[SAID] == {"value": "2 hits"}
    none = await _frames(store, _asked((search.ask, "unmarked")))
    assert none[EMPTY]["label"] == "Nothing found"
    assert none[SAID] is None


async def test_a_hit_on_roots_state_is_the_spaces(store):
    await _texts(store)
    got = await _frames(store, _asked((search.ask, "plan")))
    row = _row(got, 0)
    assert row["head"] == {"value": "/"}
    assert row["where"] == {"value": "Space"}


async def test_more_draws_the_next_page_under_the_first(store, monkeypatch):
    monkeypatch.setattr(search, "PAGE", 1)
    await _texts(store)
    first = await _drawn(store, _asked((search.ask, "tomat")))
    assert first.last(SAID) == {"value": "1 hit, more below"}
    # Erased with the hits before it, then drawn as declared: there is a next page.
    assert first.ops(MORE) == ["remove", "init"]
    drawn = await _drawn(store, _asked((search.ask, "tomat"), (search.page, "tomat")))
    assert drawn.last(SAID) == {"value": "2 hits"}
    assert drawn.ops(MORE) == ["remove", "init", "remove"]
    both = await _frames(store, _asked((search.ask, "tomat"), (search.page, "tomat")))
    heads = {_row(both, i)["head"]["value"] for i in range(2)}
    assert heads == {"/p1/c2", "/"}


async def test_a_new_query_erases_the_hits_before_it(store):
    await _texts(store)
    framed = await _framed(store, _asked((search.ask, "basil"), (search.ask, "water")))
    erased = [i for i, (ref, payload) in enumerate(framed) if ref == HITS and payload is None]
    assert len(erased) == 2
    got = dict(framed)
    assert got[SAID] == {"value": "1 hit"}
    # The second query's one row is drawn after the hits were erased.
    rows = [i for i, (ref, _) in enumerate(framed) if ref[: len(HITS) + 1] == (*HITS, "0")]
    assert rows[-1] > erased[-1]


async def test_the_cell_searches_what_is_typed_and_draws_more_on_click(store, monkeypatch):
    monkeypatch.setattr(search, "PAGE", 1)
    await _texts(store)
    session = _Recording({ASK: "tomat"})
    task = asyncio.create_task(nu.arun(_searching(search.out()), store.ctx.bind(Session, session)))
    try:
        await _until(lambda: (session.last(EMPTY) or {}).get("label") == "Search the space")
        await _until(lambda: ASK in session.notifies)
        for cb in list(session.notifies[ASK].callbacks):
            cb({"event": "submit", "value": "tomat"})
        await _until(lambda: session.last(SAID) == {"value": "1 hit, more below"})
        await _until(lambda: MORE in session.notifies)
        for cb in list(session.notifies[MORE].callbacks):
            cb({"event": "click"})
        await _until(lambda: session.last(SAID) == {"value": "2 hits"})
        assert session.last(MORE) is None
        assert not task.done()
    finally:
        await _stop(task)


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


async def test_the_role_planes_record_their_spec_and_run_the_async_core_prog(store):
    await store.run(install_roles())
    roles = await store.read(web.Web.roles.extract())
    for role, name in (("home", ".home"), ("search", ".search"), ("settings", ".settings")):
        node = await store.read(Space.nodes[roles[role]].extract())
        assert (node["spec"], node["prog"]) == (f"nuverse.{name}", parallel.serve.async_.SOURCE)


async def test_the_search_install_tree_makes_the_viewer_once_with_its_one_cell(store):
    await store.run(search.PLANE.install(search.PLANE))
    held = await store.read(web.Web.roles["search"])
    assert held != ""
    (cell,) = await store.read(nuspace.plane.children(held))
    assert await store.read(entry(held, cell).name) == search.CELL
    await store.run(search.PLANE.install(search.PLANE, parent=ROOT, name="again"))
    assert await store.read(web.Web.roles["search"]) == held
    assert await store.read(plane_named(".searches")) == ""


async def roles(store):
    return await store.read(web.Web.roles.extract())


async def name_of(store, pid: str) -> str:
    return await store.read(entry(ROOT, pid).name)


def ensure_all() -> nu.Nu:
    """What a space's init makes of these planes: the role planes, Favorites."""
    return ensure()


async def test_install_roles_without_roles_mints_a_system_plane_per_role(store):
    await store.run(install_roles())
    held = await roles(store)
    assert set(held) == set(web.ROLES)
    assert len(set(held.values())) == 3
    for pid in held.values():
        assert await store.read(Space.nodes[pid].kind) == "plane"
        assert await store.read(Space.nodes[pid].system) is True
        assert await store.read(web.view(pid)) == {"editable": True, "width": "doc"}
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
    for pid in roles.values():
        assert await store.read(Space.nodes[pid].system) is True
    assert await store.read(entry(ROOT, home).name) == "my-home"
    assert await store.read(web.Web.views.contains(home)) is True
    cells = await store.read(nuspace.plane.children(home))
    names = [await store.read(entry(home, c).name) for c in cells]
    assert names == ["space", "history", "now"]
