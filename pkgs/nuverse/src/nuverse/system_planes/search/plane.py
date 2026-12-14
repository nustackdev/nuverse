"""Search: an Entity search is a plane that runs once, and a web plane that asks and shows them.

Search is by kind, never by CellSpec or by who made a cell. Three parts,
all planes and cells:

- **a search**: a plane under the service plane :data:`SEARCHES`, made by
  :func:`search`. Not on the web. What it asks is plain data, per kind name
  the ``match`` keywords given, kept in its plane state (:class:`Search`),
  and its one cell, named :data:`CELL`, looks: per kind it scans every
  item of it with the kind's ``match`` (``nuspace.entity.search``, removed
  nodes skipped), a page of nodes at a time, and appends each page's hits
  in a commit, so a reader sees them land. A hit is the item's address, ``{kind, node, key}``
  (:class:`Hit`). It stamps ``finished_at`` once it is through, then ends,
  and its run with it. The plane stays: it is the record.
- **what is searched**: every item of the kinds asked, wherever it lives.
  A keyword left out stays ``UNSET``, so ``match`` checks only what was
  asked, and a kind asked nothing lists all its items.
- **the viewer**: the plane the ``search`` role names, a system web
  plane like home. Its ``form`` cell asks: a query bar of the installed
  kinds with a ``match`` and a ``search_form``, the picked kind's search
  form, and a Search button. The kind draws its filters
  (:class:`~nuspace.entity.SupportsSearchForm`), in a form whose values
  are its ``match`` keywords (:func:`keywords`); the viewer never reads a
  signature. Its ``pick`` cell heads the results
  with the searches, newest first, and its ``results`` cell draws the
  picked one's hits, live, a table row each: its kind's ``str`` (else its
  ``repr`` as text), the kind, where the item lives. The kinds are read from the installed
  specs where the cell is built (:func:`kinds`), never from the store.

A search's cell runs on a worker, where the host's registry is not. Its
prog names the request, and each kind is found there by its registered
name, through its installed spec (:func:`~nuspace.specs.entity_spec`).
Like a system plane's prog, it is a thin shim over this module.

An Entity search reads every item of a kind: there is no index for it yet.

Workers import this module: nothing here may pull in a server.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

import nu
import nuspace
import nustd.kv
import nustd.time
from nu.lang import UNSET, Unset
from nuspace.entity import SupportsMatch, SupportsSearchForm
from nuspace.entity import search as entities
from nuspace.kernel.init import install as installed
from nuspace.kernel.init import plane_named
from nuspace.ops.brackets import atomic
from nuspace.ops.node import free_name
from nuspace.shapes.node import NOOP
from nuspace.specs import (
    EntitySpec,
    PlaneSpec,
    entity_spec,
    entity_specs,
    registered_name,
    short_name,
)
from nuverse.progs import parallel

from .. import roles


if TYPE_CHECKING:
    from collections.abc import Mapping


__all__ = [
    "BY",
    "CELL",
    "CELLS",
    "FORM",
    "ICON",
    "NAME",
    "PICK",
    "PLANE",
    "RESULTS",
    "ROLE",
    "SEARCHES",
    "Describe",
    "Hit",
    "Keywords",
    "Search",
    "Source",
    "describe",
    "folder",
    "install",
    "install_searches",
    "keywords",
    "kinds",
    "run",
    "search",
    "source",
]


#: The name of the service plane every search hangs under, under root. Dot-named: the sidebar hides it.
SEARCHES = ".searches"


def folder() -> nu.Str:
    """The searches plane's id, ``""`` when there is none: one point read under root."""
    return plane_named(SEARCHES)


#: What the viewer is called.
NAME = "Search"

#: Its icon.
ICON = "emoji:🔍"

#: A search plane's one cell, its name. Its id is minted with the plane.
CELL = "search"

#: The ``by`` a search's run is asked with.
BY = "search"


class Hit(nu.Shape):
    """One hit: the item's address. ``node`` holds it, ``key`` is the item's key in its collection."""

    kind = nustd.kv.StrRef.slot()
    node = nustd.kv.StrRef.slot()
    key = nustd.kv.StrRef.slot()


class Search(nu.Shape):
    """A search plane's state: what it asked, what it found, when it was done.

    Written by :func:`search` when it is made (``request``, ``started_at``)
    and by its cell as it runs (``hits``, one commit per page, then
    ``finished_at``). Read from anywhere through
    ``nuspace.Cell.from_id(p).state(Search)``.
    """

    request = nustd.kv.PrimitiveDictRef.slot()
    started_at = nustd.kv.FloatRef.slot()
    finished_at = nustd.kv.FloatRef.slot()
    hits = nustd.kv.ListRef.slot(Hit)


# --- Asking a kind ----------------------------------------------------------------------


def keywords(values: object) -> dict[str, Any]:
    """A search form's values as ``match``'s keywords: text stripped, a filter left blank dropped.

    Blank is empty text, no value (an empty number) or a switch off, so
    ``match`` is asked only what was filled in. A switch asks when on.
    """
    if not isinstance(values, dict):
        return {}
    asked: dict[str, Any] = {}
    for key, value in values.items():
        given = value.strip() if isinstance(value, str) else value
        if given is None or given is False or given == "":
            continue
        asked[str(key)] = given
    return asked


#: :func:`keywords` of a form's values read at run time.
Keywords = nu.host(keywords, name="SearchKeywords")


# --- The search's own cell --------------------------------------------------------------


def _found() -> Search:
    """The running search's own state: its plane's, read through :class:`Search`."""
    return nuspace.Cell.from_entry(nuspace.Here.cell).parent().state(Search)


def _hits(hits: nu.ObjectRef) -> nu.Nu:
    """One page's hits appended, in one commit, when there are any."""
    held = nu.List(hits)
    appended = atomic(nu.ForEachDo(held, lambda hit: _found().hits.append(hit)))
    return nu.IfDo(held.len() > 0, appended)


def _scan(kind: type, keywords: Mapping[str, Any]) -> nu.Nu:
    """One kind scanned a page at a time, each page's hits appended as it is read.

    Each page (``nuspace.entity.search``) is read in a snapshot of its own
    and its hits land in one commit, until the cursor runs out.
    """

    def walk(after: nu.ObjectRef, going: nu.ObjectRef) -> nu.Nu:
        def landed(page: nu.ObjectRef) -> nu.Nu:
            got = nu.Dict(page)
            on = nu.Str(got["after"])
            return _hits(got["hits"]) >> after.set(on) >> going.set(on != "")

        read = atomic(entities(kind, after=nu.Str(after), **keywords))
        return nu.WhileDo(nu.Bool(going), nu.let(landed, page=read))

    return nu.let(walk, after="", going=True)


def run(request: Mapping[str, Mapping[str, Any]]) -> nu.Nu:
    """A search's cell: each kind asked, its hits appended a page at a time, then ``finished_at``.

    Each kind is scanned a page of nodes at a time (``nuspace.entity.search``),
    each page in a snapshot of its own and its hits one commit, so a reader
    sees them land as the scan goes. ``finished_at`` is stamped however the
    scan ends, a failure or an interrupt included.

    Args:
        request: Per kind name, the ``match`` keywords given, passed as
            they are; a keyword left out stays ``UNSET``. A name no
            installed kind registers under, or a kind with no ``match``, is
            not searched.
    """
    kinds: list[nu.Nu] = []
    for name, keywords in request.items():
        try:
            kind = entity_spec(name).kind
        except LookupError:
            continue
        if not isinstance(kind, SupportsMatch):
            continue
        kinds.append(_scan(kind, keywords))
    walked = nu.Sequential(*kinds) if kinds else nu.Noop()
    return nu.tree.strip_forms(
        nu.TryCatch(walked, finally_=atomic(_found().finished_at.set(nustd.time.time())))
    )


_SOURCE = """\
from nuverse.system_planes.search import plane as search

#: What this search asks, as it was made: per kind name, the match keywords.
REQUEST = {request!r}


def out():
    return search.run(REQUEST)
"""


def source(request: Mapping[str, Mapping[str, Any]]) -> str:
    """A search cell's prog, asking ``request``."""
    return _SOURCE.format(request={str(k): dict(v) for k, v in request.items()})


def describe(request: Mapping[str, Mapping[str, Any]]) -> str:
    """What a search is called, a name: each kind, short, and what was asked of it.

    ``{"nuverse.File": {"text": "tomato"}}`` reads ``File-tomato``: the
    kind's label, off its spec (the name's last part for a kind not
    installed), a number or another value as ``min-10``, a switch on as its
    keyword, and a kind asked nothing as ``all``. Every run of characters a
    name cannot hold is one ``-``.
    """

    def said(key: str, value: object) -> str:
        if value is True:
            return key
        return str(value) if isinstance(value, str) else f"{key} {value}"

    parts = []
    for name, keywords in request.items():
        try:
            short = entity_spec(name).label
        except LookupError:
            short = short_name(name)
        asked = ", ".join(said(k, v) for k, v in keywords.items()) or "all"
        parts.append(f"{short}: {asked}")
    said_all = "; ".join(parts) or "Nothing asked"
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", said_all).strip("-.") or "search"


def kinds() -> dict[str, EntitySpec]:
    """Every installed kind the viewer offers, by name: its spec, for a kind with ``match`` and ``search_form``.

    Read in whatever process asks, from the installed specs
    (:func:`~nuspace.specs.entity_specs`). A kind with ``match`` alone is
    still searched when asked (:func:`run`), only not offered.
    """
    return {
        name: spec
        for name, spec in entity_specs().items()
        if isinstance(spec.kind, SupportsMatch) and isinstance(spec.kind, SupportsSearchForm)
    }


#: :func:`source` of a request known only at run time.
Source = nu.host(source, name="SearchSource")

#: :func:`describe` of a request known only at run time.
Describe = nu.host(describe, name="SearchDescribe")


# --- The op ------------------------------------------------------------------------------


def search(
    request: Mapping[str, Mapping[str, Any]] | nu.Nu,
    *,
    name: nu.StrArg | Unset = UNSET,
    into: nu.Ref | Unset = UNSET,
) -> nu.Nu:
    """Search the space: a new search plane under :data:`SEARCHES`, its state set, its run asked for.

    A wrapper that brackets itself, run it on its own: three commits in a
    row, the plane with its cell (Space), then its state (State), then its
    run (Space). The run does the searching. The new search is the newest
    child of :data:`SEARCHES`, where the viewer finds it. Its prog is
    ``parallel.once.multiproc`` (its walk is sync work); its name is ``name`` when free
    among the searches, else its id.

    Args:
        request: Per kind name, the ``match`` keywords given, plain data: a
            mapping, or a term yielding one (eg read off a form).
        name: What the search plane is called. :func:`describe` of the
            request when unset.
        into: A ref set to the search plane's id, once its plane landed.

    Raises:
        Missing: No searches plane: web's init makes it.
    """
    called: nu.StrArg = Describe(request) if name is UNSET else name

    def made(text: nu.ObjectRef) -> nu.Nu:
        pid = nu.Str(_Made.id)
        holder = folder()
        plane = nuspace.plane.add(
            holder,
            parallel.once.multiproc.SOURCE,
            name=free_name(holder, called),
            id_into=_Made.id,
            skip_validation=True,
        )
        made_cell = nuspace.cell.add(
            pid, nu.Str(text), name=CELL, classes=[], fabrics=[], skip_validation=True
        )
        state = nuspace.Cell.from_id(pid).state(Search)
        steps = (
            atomic(plane >> made_cell)
            >> atomic(state.request.set(request) >> state.started_at.set(nustd.time.time()))
            >> atomic(nuspace.run.add(nuspace.Cell.from_id(pid), by=BY))
        )
        if into is not UNSET:
            steps = steps >> atomic(into.set(pid))
        return nu.let(_Made, steps, id="")

    return nu.let(made, text=Source(request))


class _Made(nu.Shape):
    """The id a search plane's add hands back, for its cell, its state and its run."""

    id = nu.ObjectRef.slot()


# --- The viewer ---------------------------------------------------------------------------


FORM = """\
import nu
import nustd.kv
import nustd.ui as ui
import nuspace
from nuspace.web.tab.rooting import rooted
from nuverse.system_planes.search import plane as search

# Every kind offered, read off the registry as the cell is built: name to spec.
KINDS = search.kinds()


class Asked(nu.Shape):
    # The kind picked last, kept across runs.
    kind = nustd.kv.StrRef.slot()


ASKED = nuspace.Cell.from_entry(nuspace.Here.cell).state(Asked)


class View(nu.Shape):
    ask = ui.CardRef.slot(size="sm")


# The query bar: the kind, its search form, the button. Each kind's form is
# drawn once and shown while it is the kind picked, so what was typed for one
# stays when it comes back.
BAR = View.ask[0].to(ui.RowRef.slot(gap=2, grow={1: 1}, basis={0: 160, 1: 200}, align="start"))
KIND = BAR[0].to(ui.SelectRef)
FORMS = BAR[1].to(ui.ColumnRef.slot(gap=0))
GO = BAR[2].to(ui.ButtonRef.slot(label="Search", icon="search"))
NONE = View.ask[1].to(
    ui.EmptyStateRef.slot(
        label="No searchable kinds installed",
        description="Search finds the items of the kinds extensions register. Install one to search it.",
        icon="search-x",
        size="sm",
    )
)


def form(i):
    # A kind's form: the filters its search_form draws, its values the kind's match keywords.
    return FORMS[i].to(ui.FormRef.slot(gap=2))


def draw_kind(i, spec):
    return nu.shape.reroot(spec.kind.search_form(), form(i), rooted=rooted)


def show(kind):
    # The picked kind's form shown, every other kind's hidden.
    each = [
        nu.IfDo(kind == name, form(i).display(), form(i).hide())
        for i, name in enumerate(KINDS)
    ]
    return nu.Sequential(*each) if each else nu.Noop()


def draw():
    if not KINDS:
        return BAR.hide() >> NONE.init()
    options = [{"value": name, "label": spec.label} for name, spec in KINDS.items()]
    names = nu.List(nu.Literal(list(KINDS)))
    kept = nuspace.atomic(ASKED.kind.fallback(""))
    kind = nu.If(names.contains(kept), kept, next(iter(KINDS)))
    kinds = nu.Sequential(*[draw_kind(i, spec) for i, spec in enumerate(KINDS.values())])

    def picked(k):
        # Hidden before drawn, so another kind's form never flashes.
        shown = show(nu.Str(k)) >> kinds
        return shown >> KIND.set_options(options) >> KIND.set(k) >> GO.init()

    return nu.let(picked, k=kind)


def pick():
    kind = nu.Str(KIND)
    return nuspace.atomic(ASKED.kind.set(kind)) >> show(kind)


class Building(nu.Shape):
    # The request as it is read off the form.
    request = nu.DictRef.slot(object)


def asked(kind):
    # The picked kind's form read, its values the kind's keywords.
    chosen = nu.Noop()
    for i, name in reversed(list(enumerate(KINDS))):
        read = Building.request[name].set(search.Keywords(form(i).values()))
        chosen = nu.IfDo(kind == name, read, chosen)
    return chosen


def go():
    kind = nu.Str(KIND)
    made = asked(kind) >> search.search(Building.request.extract())
    building = nu.let(Building, made, request=nu.Dict.of())
    return nu.IfDo(kind != "", building)


def asks():
    # Search, or Enter in any kind's form.
    return nu.OnAny(GO.on_click(), *[form(i).on_submit() for i in range(len(KINDS))])


def out():
    if not KINDS:
        return draw()
    return draw() >> nu.ParallelAsync(
        nu.ReactEvery(KIND.on_change(), pick()),
        nu.ReactEvery(asks(), go()),
    )
"""


PICK = """\
import nu
import nustd.kv
import nustd.ui as ui
import nuspace
from nuverse.system_planes.search import plane as search

#: How many searches the picker lists, newest first.
LISTED = 50


class Chosen(nu.Shape):
    # In the search plane's own state, shared by its cells: the search picked
    # by hand, and the newest one when it was. A newer search since takes
    # over, so the one just made is the one shown. What the results cell shows.
    picked = nustd.kv.StrRef.slot()
    newest = nustd.kv.StrRef.slot()
    shown = nustd.kv.StrRef.slot()


CHOSEN = nuspace.Cell.from_entry(nuspace.Here.cell).parent().state(Chosen)


class View(nu.Shape):
    # The results' head: what they are, and which search they are of.
    head = ui.RowRef.slot(gap=3, align="center", grow={0: 1}, basis={1: 300})


TITLE = View.head[0].to(ui.HeadingRef.slot(label="Results", level=2))
SEARCH = View.head[1].to(ui.SelectRef.slot(placeholder="No searches yet"))


def newest_first():
    # The newest searches, one page off the folder's children.
    kids = nuspace.Space.entries[search.folder()].children
    return kids.reversed_keys(limit=LISTED).iter().filter(lambda s: nuspace.cell.exists(nuspace.Cell.from_id(s))).to_list()


def first_of(ids):
    return nu.str(nu.First(nu.Iter(ids), ""))


def draw():
    return TITLE.init() >> nu.let(draw_ids, ids=nuspace.atomic(newest_first()))


def draw_ids(ids):
    options = nu.Collect(
        nu.Map(nu.Iter(ids), lambda s: nu.Dict.of(value=s, label=nuspace.cell.title(nuspace.Cell.from_id(s))))
    )
    newest = first_of(ids)
    picked = CHOSEN.picked.fallback("")
    held = nu.And(
        picked != "", CHOSEN.newest.fallback("") == newest, nu.List(ids).contains(picked)
    )

    def show(shown):
        write = nu.IfDo(CHOSEN.shown.fallback("") != shown, CHOSEN.shown.set(shown))
        return (
            SEARCH.set_options(nuspace.atomic(options))
            >> SEARCH.set(shown)
            >> nuspace.atomic(write)
        )

    return nu.let(show, shown=nuspace.atomic(nu.If(held, picked, newest)))


def pick():
    value = nu.Str(SEARCH)
    newest = nuspace.atomic(first_of(newest_first()))
    keep = nu.let(lambda n: nuspace.atomic(CHOSEN.picked.set(value) >> CHOSEN.newest.set(nu.Str(n))), n=newest)
    return keep >> draw()


def out():
    # Searches are made anywhere: redraw when the list of them may have changed.
    made = nuspace.Space.entries[search.folder()].children.on_change()
    return nu.ParallelAsync(
        nu.ReactEvery(SEARCH.on_change(), pick()),
        nu.Reconcile(nuspace.atomic(made), draw()),
    )
"""


RESULTS = """\
import nu
import nustd.kv
import nustd.ui as ui
import nuspace
import nuspace.web as web
from nuspace.entity import SupportsRepr, SupportsStr, collection
from nuspace.shapes import ROOT
from nuspace.specs import entity_specs
from nuspace.utils.tree import parent_of
from nuverse.system_planes.search import plane as search

#: Hits drawn at most. The rest are counted.
SHOWN = 200

# Every installed kind's label, read off the registry as the cell is built.
LABELS = nu.Dict(nu.Literal({name: spec.label for name, spec in entity_specs().items()}))
# Every installed kind with a str or a repr, read off the registry as the cell is built.
KINDS = {
    name: spec.kind
    for name, spec in entity_specs().items()
    if isinstance(spec.kind, (SupportsStr, SupportsRepr))
}


class Chosen(nu.Shape):
    # The pick cell's choice, in the plane's state both cells share.
    shown = nustd.kv.StrRef.slot()


CHOSEN = nuspace.Cell.from_entry(nuspace.Here.cell).parent().state(Chosen)


class View(nu.Shape):
    results = ui.ColumnRef.slot(gap=3)


# One line over the hits: searching or done, how many, since when.
SUMMARY = View.results[0].to(ui.LineRef)
STATE = SUMMARY[0].to(ui.StatusPillRef)
COUNT = SUMMARY[1].to(ui.TextRef.slot(size="sm", weight="medium"))
SINCE = SUMMARY[2].to(ui.TextRef.slot(size="sm", tone="muted"))
WHEN = SUMMARY[3].to(ui.RelativeTimeRef)
EMPTY = View.results[1].to(ui.EmptyStateRef.slot(icon="search", size="sm"))
WAITING = View.results[2].to(ui.SkeletonRef.slot(lines=3))
# The hits, a row each: the item as text, the kind, where it lives.
HITS = View.results[3].to(
    ui.TableRef.slot(columns=[{"label": "Hit"}, {"label": "Kind"}, {"label": "Where"}], label="Hits")
)


def of(sel):
    # The shown search's own state, read from here.
    return nuspace.Cell.from_id(sel).state(search.Search)


def text(found, item):
    # The item as one line of text: its kind's str, else its repr as text, as Python's does.
    return found.str(item) if isinstance(found, SupportsStr) else nu.str(found.repr(item))


def drawing(kind, at, key, into):
    # A hit's text set into ``into``, one branch per installed kind, picked
    # by the hit's own, read in one snapshot. An unknown one raises, and the
    # hit says so.
    kinds = {
        name: into.set(nuspace.atomic(text(found, collection(found, at)[key])))
        for name, found in KINDS.items()
    }
    unknown = nu.Raise(nu.Str("No kind ") + kind + " installed that draws a hit", exc_cls=LookupError)
    return nu.SwitchDo(kind, kinds, default=unknown)


def hit(i, h):
    got = nu.Dict(h)
    at, kind = nu.str(got.get_item("node", "")), nu.str(got.get_item("kind", ""))
    key = nu.str(got.get_item("key", ""))
    body = HITS[i, 0].to(ui.ColumnRef.slot(gap=1))
    item = body[0].to(ui.ColumnRef.slot(gap=0))
    where = HITS[i, 2].to(ui.ColumnRef.slot(gap=0))
    # The plane a hit opens: its cell's, its own, none for root's (the space's).
    # What it is kept at: its node's kind, "space" for root.
    shape = nu.Str(nuspace.Space.nodes[at].kind.fallback("cell"))
    place = nuspace.atomic(
        nu.Dict.of(
            plane=nu.If(
                at == ROOT,
                "",
                nu.If(shape == "cell", parent_of(at), at),
            ),
            level=nu.If(at == ROOT, "space", shape),
            label=LABELS.get_item(kind, kind),
        )
    )

    def head(found):
        plane, label = nu.str(found["plane"]), nu.str(found["label"])
        level = nu.str(found["level"])
        page = where[0].to(ui.PageLinkRef.slot(variant="inline"))
        linked = nuspace.atomic(web.link(page, plane))
        space = where[0].to(ui.TextRef.slot(size="sm", weight="medium")).set("Space")
        # Under it, the level it is kept at and its key: "cell · t1".
        said = level + nu.Str(" \\u00b7 ") + key
        return (
            HITS[i, 1].to(ui.BadgeRef.slot(size="sm")).set(label)
            >> nu.IfDo(plane != "", linked, space)
            >> where[1].to(ui.TextRef.slot(size="xs", tone="muted")).set(said)
        )

    # What the item holds now, as text, under the hit's item.
    drawn = drawing(kind, at, key, item[0].to(ui.TextRef.slot()))
    note = body[1].to(ui.TextRef.slot(size="sm", tone="danger"))
    failed = lambda err: note.set(nu.Str("Cannot draw this hit: ") + nu.str(err))
    return nu.let(head, found=place) >> nu.TryCatch(drawn, catch=failed)


def more(sel, drawn, upto):
    # Only what landed since the last look, one point read each: hits only ever append.
    n = nu.Int(drawn)
    one = nuspace.atomic(of(sel).hits[n].extract())
    draw = nu.let(lambda h: hit(n, h), h=one) >> drawn.set(n + 1)
    return nu.WhileDo(n < upto, draw)


def status(total, done, at):
    hits = nu.str(total) + nu.If(total == 1, " hit", " hits")
    cut = nu.If(total > SHOWN, f", the first {SHOWN} shown", "")
    state = nu.IfDo(
        done,
        STATE.set("Done", tone="ok") >> SINCE.set("finished"),
        STATE.set("Searching", tone="info") >> SINCE.set("started"),
    )
    nothing = EMPTY.set(label="Nothing found", description="Ask less, or search another kind.")
    waiting = nu.IfDo(done.or_(total > 0), WAITING.erase(), WAITING.init())
    return (
        state
        >> COUNT.set(nu.Str(hits) + cut)
        >> nu.IfDo(at > 0, WHEN.set(at * 1000))
        >> waiting
        >> nu.IfDo(done.and_(total == 0), nothing)
    )


def look(sel, drawn):
    state = of(sel)
    hits = state.hits
    read = nu.Dict.of(
        total=nu.If(hits.exists(), hits.len(), 0),
        done=state.finished_at.exists(),
        at=nu.If(
            state.finished_at.exists(),
            state.finished_at.fallback(0.0),
            state.started_at.fallback(0.0),
        ),
    )

    def show(got):
        total, done = nu.int(got["total"]), nu.bool(got["done"])
        upto = nu.If(total > SHOWN, SHOWN, total)
        return more(sel, drawn, upto) >> status(total, done, nu.float(got["at"]))

    return nu.let(show, got=nuspace.atomic(read))


def landed(sel):
    # Hits appended, or the search stamped done.
    hits = of(sel).hits
    return nu.OnAny(
        hits.on_change(),
        hits.on_children_change(),
        of(sel).finished_at.on_change(),
    )


def shown(sel):
    # Hits land while it runs: look on each that lands until it is done, then once more.
    done = nuspace.atomic(of(sel).finished_at.exists())

    def watch(drawn):
        looking = nu.ReconcileWhile(nuspace.atomic(landed(sel)), nu.Not(done), look(sel, drawn))
        return looking >> look(sel, drawn)

    return HITS.erase() >> EMPTY.erase() >> nu.let(watch, drawn=0)


def none():
    return (
        SUMMARY.erase()
        >> HITS.erase()
        >> WAITING.erase()
        >> EMPTY.set(label="No searches yet", description="Pick a kind above and press Search.")
    )


def showing(sel):
    there = (nu.Str(sel) != "").and_(nuspace.atomic(nuspace.cell.exists(nuspace.Cell.from_id(sel))))
    return nu.IfDo(there, shown(sel), none())


def out():
    # "" is a search of its own: none chosen, drawn as such.
    picked = nuspace.atomic(CHOSEN.shown.fallback(""))
    return nu.ReconcileLatest(picked, nuspace.atomic(CHOSEN.shown.on_change()), showing)
"""


#: The cells the viewer is made with, in order, as ``(name, source)``.
CELLS = (("form", FORM), ("pick", PICK), ("results", RESULTS))


# --- Made by its install tree -------------------------------------------------------------------

#: The role that finds the viewer.
ROLE = "search"


def install_searches() -> nu.Nu:
    """The searches folder where missing, one Space commit. Its prog runs nothing: a search runs alone.

    A system service plane under root named :data:`SEARCHES`, not booted,
    its node recording no spec (it is not the spec's plane).
    """
    return installed(SEARCHES, (), boot=False, prog=NOOP)


def install(spec: PlaneSpec | None = None, **placement: object) -> nu.Nu:
    """Search's install tree: the viewer where its role finds none, its view and the role, then the searches folder.

    Safe to run again: one per space, under root, whatever placement is
    asked (``placement`` is what a spec's install is called with, and is
    not used).
    """
    del placement
    name = registered_name(PLANE if spec is None else spec)
    return roles.install(ROLE, NAME, ICON, CELLS, spec=name) >> install_searches()


#: Search as a spec: dot-named (hidden from ``+``), installed at every space's init.
PLANE = PlaneSpec(
    ".search",
    NAME,
    icon=ICON,
    description="Find entities across the space.",
    autoseed=True,
    install=install,
)
