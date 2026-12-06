"""Search: an entity search is a plane that runs once, and a web plane that asks and shows them.

Search is by kind, never by CellSpec or by who made a cell. Three parts,
all planes and cells:

- **a search**: a plane under the service plane :data:`SEARCHES`, made by
  :func:`search`. Not on the web. What it asks is plain data, per kind name
  the ``match`` keywords given, kept in its plane state (:class:`Search`),
  and its one cell, named :data:`CELL`, looks: per kind it walks the
  nodes holding items of it, cells, planes and the root plane (the
  space's own) (:func:`walk`), skipping removed ones, checks each item
  with the kind's ``match`` and appends the hits, a commit per node, so a
  reader sees them land. A hit is the item's address, ``{kind, node,
  key}`` (:class:`Hit`). It stamps ``finished_at`` once it is through, then ends,
  and its run with it. The plane stays: it is the record.
- **what is searched**: every item of the kinds asked, wherever it lives.
  A keyword left out stays ``UNSET``, so ``match`` checks only what was
  asked, and a kind asked nothing lists all its items.
- **the viewer**: the plane the ``search`` role names, a system web
  plane like home. Its ``form`` cell asks: a query bar of the installed
  kinds, the picked kind's first text keyword and a Search button, its
  other keywords on a line under it. Its ``pick`` cell heads the results
  with the searches, newest first, and its ``results`` cell draws the
  picked one's hits, live, a table row each: its kind's ``render_hit``,
  the kind, the plane it opens and the path of the node holding it. The
  kinds are read from the installed specs where the cell is built
  (:func:`kinds`), never from the store.

A search's cell runs on a worker, where the host's registry is not. Its
prog names the request, and each kind is found there by its registered
name, through its installed spec (:func:`~nuspace.specs.entity_spec`).
Like a system plane's prog, it is a thin shim over this module.

Entity search reads every item of a kind: there is no index for it yet.

Workers import this module: nothing here may pull in a server.
"""

from __future__ import annotations

import inspect
import re
from dataclasses import asdict
from typing import TYPE_CHECKING, Any

import nu
import nuspace
import nustd.kv
import nustd.time
from nu.lang import UNSET, Unset
from nuspace.entity import Entity, address, holders, matched
from nuspace.kernel.init import install as installed
from nuspace.kernel.init import plane_named
from nuspace.ops.brackets import atomic
from nuspace.ops.node import free_name
from nuspace.shapes.node import NOOP
from nuspace.specs import PlaneSpec, entity_spec, entity_specs, registered_name, short_name
from nuverse.progs import parallel

from .. import roles


if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from nuspace.specs import EntitySpec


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
    "Search",
    "Source",
    "describe",
    "folder",
    "install",
    "install_searches",
    "kinds",
    "run",
    "search",
    "searchable",
    "source",
    "walk",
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
    """One hit: the item's address. ``node`` holds it, ``key`` is the item's key there."""

    kind = nustd.kv.StrRef.slot()
    node = nustd.kv.StrRef.slot()
    key = nustd.kv.StrRef.slot()


class Search(nu.Shape):
    """A search plane's state: what it asked, what it found, when it was done.

    Written by :func:`search` when it is made (``request``, ``started_at``)
    and by its cell as it runs (``hits``, one commit per place, then
    ``finished_at``). Read from anywhere through
    ``nuspace.Cell.from_id(p).state(Search)``.
    """

    request = nustd.kv.PrimitiveDictRef.slot()
    started_at = nustd.kv.FloatRef.slot()
    finished_at = nustd.kv.FloatRef.slot()
    hits = nustd.kv.ListRef.slot(Hit)


# --- Walking a kind ---------------------------------------------------------------------


def _asked(kind: type[Entity], keywords: Mapping[str, Any]) -> dict[str, Any]:
    """The keywords ``kind``'s ``match`` takes, the rest dropped: a form older than the kind asks no more."""
    params = inspect.signature(kind.match).parameters
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return dict(keywords)
    return {k: v for k, v in keywords.items() if k in params}


def walk(
    kind: type[Entity],
    keywords: Mapping[str, Any],
    found: Callable[[nu.StrArg, nu.ObjectRef], nu.Nu],
) -> nu.Nu:
    """Every item of one kind searched: node by node, each node holding items of it.

    Only the kind's holders are read (:func:`~nuspace.entity.holders`),
    in id order: cells, then planes, then root (the space's own). A removed
    node is skipped. Per node its matches are read in a snapshot of their
    own (:func:`~nuspace.entity.matched`), then handed to ``found``
    with the node, so nothing is held open across the walk. The keywords
    are filtered to what ``match`` takes (:func:`_asked`).

    Args:
        kind: The kind.
        keywords: ``match``'s keywords; one left out stays ``UNSET``.
        found: ``(node, keys)`` to what is done with one node's hits, its
            keys a list, possibly empty. Its writes are its own to bracket.
    """
    question = _asked(kind, keywords)

    def one(node: nu.StrArg) -> nu.Nu:
        hits = atomic(matched(kind, node, question).to_list())
        return nu.let(lambda keys: found(node, keys), keys=hits)

    there = lambda at: nuspace.cell.exists(nuspace.Cell.from_id(at))  # noqa: E731
    held = atomic(holders(kind).iter().filter(there).to_list())
    return nu.ForEachDo(held, lambda at: one(nu.Str(at)))


# --- The search's own cell --------------------------------------------------------------


def _found() -> Search:
    """The running search's own state: its plane's, read through :class:`Search`."""
    return nuspace.Cell.from_entry(nuspace.Here.cell).parent().state(Search)


def _hits(kind: type[Entity], node: nu.StrArg, keys: nu.ObjectRef) -> nu.Nu:
    """One node's hits appended, in one commit, when there are any."""

    def one(item: nu.Nu) -> nu.Nu:
        return _found().hits.append(address(kind, node, nu.Str(item)))

    hits = atomic(nu.ForEachDo(nu.List(keys), one))
    return nu.IfDo(nu.List(keys).len() > 0, hits)


def run(request: Mapping[str, Mapping[str, Any]]) -> nu.Nu:
    """A search's cell: each kind asked, its hits appended as they turn up, then ``finished_at``.

    Each node's read is a snapshot of its own and its hits one commit, so
    nothing is held open across the walk and a reader sees hits land one
    node at a time. ``finished_at`` is stamped however the walk ends, a
    failure or an interrupt included.

    Args:
        request: Per kind name, the ``match`` keywords given; a keyword left
            out stays ``UNSET``. A name no installed kind registers under
            is not searched.
    """
    kinds: list[nu.Nu] = []
    for name, keywords in request.items():
        try:
            kind = entity_spec(name).kind
        except LookupError:
            continue
        if not issubclass(kind, Entity):
            continue
        kinds.append(walk(kind, keywords, lambda node, ids, kind=kind: _hits(kind, node, ids)))
    walked = nu.Sequential(*kinds) if kinds else nu.Noop()
    return nu.TryCatch(walked, finally_=atomic(_found().finished_at.set(nustd.time.time())))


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

    ``{"nuverse.Text": {"text": "tomato"}}`` reads ``Text-tomato``: the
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


def kinds() -> dict[str, dict[str, Any]]:
    """Every installed kind by name, as the viewer offers it: ``{label, fields}``, plain data.

    ``label`` is its spec's, ``fields`` its search form, ``{name, input,
    label}`` per ``match`` keyword it asks, in order, as the kind writes them
    (:meth:`~nuspace.Entity.search_fields`). Built in whatever process asks,
    from the installed specs of the kinds it can ask (:func:`searchable`).
    """
    return {
        name: {"label": spec.label, "fields": [asdict(f) for f in spec.kind.search_fields()]}
        for name, spec in searchable().items()
    }


def searchable() -> dict[str, EntitySpec]:
    """The installed specs of the kinds a search asks, by name: every :class:`~nuspace.Entity`.

    A bare :class:`~nuspace.BaseEntity` is read and drawn, never searched.
    """
    return {n: spec for n, spec in entity_specs().items() if issubclass(spec.kind, Entity)}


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
from nuverse.system_planes.search import plane as search

# Every installed kind, read off the registry as the cell is built: name to {label, fields}.
KINDS = search.kinds()


class Asked(nu.Shape):
    # The kind picked last, kept across runs.
    kind = nustd.kv.StrRef.slot()


ASKED = nuspace.Cell.from_entry(nuspace.Here.cell).state(Asked)


class View(nu.Shape):
    ask = ui.CardRef.slot(size="sm")


# The query bar: the kind, its main question, the button. The kind's other
# filters sit on a line under it. Each kind's parts are drawn once and shown
# while it is the kind picked, so what was typed for one stays when it comes back.
BAR = View.ask[0].to(ui.RowRef.slot(gap=2, grow={1: 1}, basis={0: 160, 1: 200}))
KIND = BAR[0].to(ui.SelectRef)
MAIN = BAR[1].to(ui.ColumnRef.slot(gap=0))
GO = BAR[2].to(ui.ButtonRef.slot(label="Search", icon="search"))
MORE = View.ask[1].to(ui.ColumnRef.slot(gap=0))
NONE = View.ask[2].to(
    ui.EmptyStateRef.slot(
        label="No entity kinds installed",
        description="Search finds the items of the kinds extensions register. Install one to search it.",
        icon="search-x",
        size="sm",
    )
)


def primary(kind):
    # The field the bar asks with: the kind's first text one, None when it has none.
    return next((f for f in kind["fields"] if f["input"] == "text"), None)


def filters(i):
    # One kind's other filters, on the line under the bar, sharing its width; stacked when narrow.
    return MORE[i].to(ui.RowRef.slot(gap=4, align="end", stack_below=320))


def control(i, kind, f):
    # A filter's input: the main one in the bar, the others labelled under it.
    if f is primary(kind):
        return MAIN[i].to(ui.InputRef.slot(placeholder="Search by " + f["label"].lower()))
    field = filters(i)[f["name"]].to(ui.FieldRef.slot(label=f["label"]))
    if f["input"] == "number":
        return field.control.to(ui.InputRef.slot(type="number", placeholder="Any"))
    if f["input"] == "switch":
        return field.control.to(ui.SwitchRef)
    return field.control.to(ui.InputRef.slot(placeholder="Anything"))


def draw_kind(i, kind):
    blank = [control(i, kind, f).init() for f in kind["fields"]]
    if primary(kind) is None:
        said = "Asks nothing: lists every item" if not kind["fields"] else "Set the filters below"
        blank.insert(0, MAIN[i].to(ui.TextRef.slot(tone="muted", size="sm")).set(said))
    return nu.Sequential(*blank)


def show(kind):
    # The picked kind's parts shown, every other kind's hidden.
    each = []
    for i, (name, k) in enumerate(KINDS.items()):
        parts = [MAIN[i]]
        if any(f is not primary(k) for f in k["fields"]):
            parts.append(filters(i))
        for part in parts:
            each.append(nu.IfDo(kind == name, part.display(), part.hide()))
    return nu.Sequential(*each) if each else nu.Noop()


def draw():
    if not KINDS:
        return BAR.hide() >> MORE.hide() >> NONE.init()
    options = [{"value": name, "label": kind["label"]} for name, kind in KINDS.items()]
    names = nu.List(nu.Literal(list(KINDS)))
    kept = nuspace.atomic(ASKED.kind.fallback(""))
    kind = nu.If(names.contains(kept), kept, next(iter(KINDS)))
    kinds = nu.Sequential(*[draw_kind(i, k) for i, k in enumerate(KINDS.values())])

    def picked(k):
        # Hidden before drawn, so another kind's parts never flash.
        shown = show(nu.Str(k)) >> kinds
        return shown >> KIND.set_options(options) >> KIND.set(k) >> GO.init()

    return nu.let(picked, k=kind)


def pick():
    kind = nu.Str(KIND)
    return nuspace.atomic(ASKED.kind.set(kind)) >> show(kind)


class Building(nu.Shape):
    # The request as it is read off the form.
    keywords = nu.DictRef.slot(object)
    request = nu.DictRef.slot(object)


def read_field(i, kind, f):
    put, given = Building.keywords[f["name"]], control(i, kind, f)
    if f["input"] == "number":
        number = nu.Str(given).fallback("").strip()
        return nu.IfDo(number != "", put.set(nu.float(number)))
    if f["input"] == "switch":
        return nu.IfDo(nu.bool(given).fallback(False), put.set(True))
    text = nu.Str(given).fallback("").strip()
    return nu.IfDo(text != "", put.set(text))


def asked(kind):
    # The picked kind's filters read into its request.
    chosen = nu.Noop()
    for i, (name, k) in reversed(list(enumerate(KINDS.items()))):
        reads = [read_field(i, k, f) for f in k["fields"]]
        read = nu.Sequential(*reads) if reads else nu.Noop()
        filled = read >> Building.request[name].set(Building.keywords.extract())
        chosen = nu.IfDo(kind == name, filled, chosen)
    return chosen


def go():
    kind = nu.Str(KIND)
    made = asked(kind) >> search.search(Building.request.extract())
    building = nu.let(Building, made, keywords=nu.Dict.of(), request=nu.Dict.of())
    return nu.IfDo(kind != "", building)


def asks():
    # Search, or Enter in any of the kinds' text and number filters.
    typed = [
        control(i, k, f).on_submit()
        for i, k in enumerate(KINDS.values())
        for f in k["fields"]
        if f["input"] != "switch"
    ]
    return nu.OnAny(GO.on_click(), *typed)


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
from nuspace.entity import entries
from nuspace.errors import Missing
from nuspace.shapes import ROOT
from nuspace.utils.tree import parent_of
from nuverse.system_planes.search import plane as search
from nuspace.web.utils import rooted

#: Hits drawn at most. The rest are counted.
SHOWN = 200

# Every installed kind's label, read off the registry as the cell is built.
LABELS = nu.Dict(nu.Literal({name: kind["label"] for name, kind in search.kinds().items()}))
# Every installed kind, read off the registry as the cell is built: a hit draws with one of them.
KINDS = {name: spec.kind for name, spec in search.searchable().items()}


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
# The hits, a row each: what the kind draws, the kind, where it lives.
HITS = View.results[3].to(
    ui.TableRef.slot(columns=[{"label": "Hit"}, {"label": "Kind"}, {"label": "Where"}], label="Hits")
)


def of(sel):
    # The shown search's own state, read from here.
    return nuspace.Cell.from_id(sel).state(search.Search)


def drawing(kind, at, key):
    # A hit's render_hit, one branch per installed kind, picked by the hit's
    # own. An unknown one raises, and the hit says so.
    kinds = {name: found.render_hit(entries(found, at)[key]) for name, found in KINDS.items()}
    unknown = nu.Raise(nu.Str("No entity kind ") + kind + " installed", exc_cls=LookupError)
    return nu.SwitchDo(kind, kinds, default=unknown)


def hit(i, h):
    got = nu.Dict(h)
    at, kind = nu.str(got.get_item("node", "")), nu.str(got.get_item("kind", ""))
    key = nu.str(got.get_item("key", ""))
    body = HITS[i, 0].to(ui.ColumnRef.slot(gap=1))
    item = body[0].to(ui.ColumnRef.slot(gap=0))
    where = HITS[i, 2].to(ui.ColumnRef.slot(gap=0))
    # The plane a hit opens: its cell's, its own, none for root's (the space's).
    # Where it is kept: its node's path, "/" for root, its id when it has none.
    shape = nu.Str(nuspace.Space.nodes[at].kind.fallback("cell"))
    path = nu.TryCatch(web.path(at), errors=(Missing,), catch=lambda _: at)
    place = nuspace.atomic(
        nu.Dict.of(
            plane=nu.If(
                at == ROOT,
                "",
                nu.If(shape == "cell", parent_of(at), at),
            ),
            path=path,
            label=LABELS.get_item(kind, kind),
        )
    )

    def head(found):
        plane, label = nu.str(found["plane"]), nu.str(found["label"])
        page = where[0].to(ui.PageLinkRef.slot(variant="inline"))
        linked = nuspace.atomic(web.link(page, plane))
        space = where[0].to(ui.TextRef.slot(size="sm", weight="medium")).set("Space")
        # Under it, the path of the node keeping it and its key: "/garden/notes · t1".
        said = nu.str(found["path"]) +nu.Str(" \\u00b7 ") + key
        return (
            HITS[i, 1].to(ui.BadgeRef.slot(size="sm")).set(label)
            >> nu.IfDo(plane != "", linked, space)
            >> where[1].to(ui.TextRef.slot(size="xs", tone="muted")).set(said)
        )

    # One draw of what the item holds now, in one snapshot. The kind draws
    # bare ui: placed under the hit's item here, it lands with the rest of
    # the cell's ui.
    drawn = nuspace.atomic(nu.shape.reroot(drawing(kind, at, key), item, rooted=rooted))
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
