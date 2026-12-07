"""Search: the web plane the ``search`` role names, text search over the space's State.

A system web plane like home, one cell, :data:`CELL`. Its prog is a shim
over :func:`out` here: a query box, then the ranked hits for what is typed
in it, a table row each, best first.

- **what is searched**: every string a spec marks searchable
  (``nuspace.IndexedStrRef``) and a cell wrote, kept in the space's text
  index (``nuspace.Search``). Each word typed is matched as a prefix, all
  of them required. Nothing else: a plain string, a cell's name or title.
- **the query**: ``nuspace.search.found``, one page of :data:`PAGE` hits,
  each checked against State before it is drawn. Typing searches again
  once the typing stops for :data:`SETTLE` seconds; Enter and clearing the
  box search at once. A newer query cancels the one still drawing.
- **a hit**: drawn from what it is of (``nuspace.search.where``). An
  entity's leaf heads with its kind's ``str``, else its ``repr`` as text,
  badged with its kind's label; a cell's own state heads with the cell's
  path, badged ``Cell``. Under the head, the snippet the index matched.
  Where it lives: a link to the plane holding it (``Space`` for root's),
  and under it the field it was found in.
- **more**: past the first page, a More button draws the next one under
  it, from the page's cursor.

Core only: the cell imports ``nu``, ``nustd`` and ``nuspace``, never an
extension, so search works with none installed. Workers import this
module: nothing here may pull in a server.
"""

from __future__ import annotations

import nu
import nuspace
import nustd.ui
from nuspace.ops.brackets import atomic
from nuspace.search import ENTITY
from nuspace.shapes import ROOT, Space
from nuspace.specs import PlaneSpec, entity_specs, registered_name
from nuspace.utils.tree import parent_of
from nuspace.web import ops as web

from .. import roles


__all__ = [
    "ASK",
    "CELL",
    "CELLS",
    "EMPTY",
    "HITS",
    "ICON",
    "MORE",
    "NAME",
    "PAGE",
    "PLANE",
    "ROLE",
    "SAID",
    "SETTLE",
    "View",
    "ask",
    "hit",
    "install",
    "out",
    "page",
    "plane_of",
]


#: What the viewer is called.
NAME = "Search"

#: Its icon.
ICON = "emoji:🔍"

#: The role that finds it.
ROLE = "search"

#: Its one cell's name.
CELL = "search"

#: Hits on a page: the first drawn, and each More after it.
PAGE = 20

#: Seconds of no typing before the box searches again.
SETTLE = 0.2


class View(nu.Shape):
    """The search cell's root: the box, a line on what was found, the hits, More."""

    search = nustd.ui.ColumnRef.slot(gap=3)


#: The query box. Each word typed is matched as a prefix.
ASK = View.search[0].to(
    nustd.ui.InputRef.slot(type="search", placeholder="Search the space", autofocus=True)
)

#: How many hits are drawn, and whether there are more.
SAID = View.search[1].to(nustd.ui.TextRef.slot(size="sm", tone="muted"))

#: Nothing asked yet, or nothing found.
EMPTY = View.search[2].to(nustd.ui.EmptyStateRef.slot(icon="search", size="sm"))

#: The hits, a row each: the head and its snippet, the kind, where it lives.
HITS = View.search[3].to(
    nustd.ui.TableRef.slot(
        columns=[{"label": "Hit"}, {"label": "Kind"}, {"label": "Where"}], label="Hits"
    )
)

#: The next page, drawn under the hits; there only while the index has one.
MORE = View.search[4].to(nustd.ui.ButtonRef.slot(label="More", variant="secondary"))


# --- A hit ----------------------------------------------------------------------------------


def plane_of(node: nu.StrArg) -> nu.Str:
    """The plane a hit on ``node`` opens: a cell's plane, a plane itself, ``""`` for root. A bare read."""
    at = nu.Str(node)
    shape = nu.Str(Space.nodes[at].kind.fallback("cell"))
    return nu.Str(nu.If(at == ROOT, "", nu.If(shape == "cell", parent_of(at), at)))


def _snippet(pieces: nu.Nu) -> nu.Str:
    """The snippet's pieces as one line of text, the matched words and the rest alike."""
    return nu.Str("").join(nu.List(pieces).iter().map(lambda p: nu.List(p)[0]).to_list())


def hit(i: nu.IntArg, found: nu.ObjectRef) -> nu.Nu:
    """Hit ``found`` (one of ``nuspace.search.found``'s) drawn in row ``i`` of :data:`HITS`."""
    got = nu.Dict(found)
    labels = nu.Dict(nu.Literal({name: spec.label for name, spec in entity_specs().items()}))
    entity = nu.Str(got["at"]) == ENTITY
    kind = nu.Str(got.get_item("kind", ""))
    node = nu.Str(got["node"])
    head = nu.Str(got["label"])
    body = HITS[i, 0].to(nustd.ui.ColumnRef.slot(gap=1))
    title = body[0].to(nustd.ui.TextRef.slot(weight="medium", lines=1))
    snippet = body[1].to(nustd.ui.TextRef.slot(size="sm", tone="muted", lines=2))
    badge = HITS[i, 1].to(nustd.ui.BadgeRef.slot(size="sm"))
    where = HITS[i, 2].to(nustd.ui.ColumnRef.slot(gap=0))
    field = where[1].to(nustd.ui.TextRef.slot(size="xs", tone="muted"))
    drawn = (
        title.set(nu.If(head == "", "Untitled", head))
        >> snippet.set(_snippet(got["snippet"]))
        >> badge.set(nu.If(entity, labels.get_item(kind, kind), "Cell"))
    )

    def placed(plane: nu.ObjectRef) -> nu.Nu:
        at = nu.Str(plane)
        page = where[0].to(nustd.ui.PageLinkRef.slot(variant="inline"))
        linked = atomic(web.link(page, at))
        space = where[0].to(nustd.ui.TextRef.slot(size="sm", weight="medium")).set("Space")
        return nu.IfDo(at != "", linked, space) >> field.set(
            nu.Str("/").join(nu.List(got["field"]))
        )

    return drawn >> nu.let(placed, plane=atomic(plane_of(node)))


# --- Pages ----------------------------------------------------------------------------------


def page(q: nu.StrArg, cursor: nu.ObjectRef, drawn: nu.ObjectRef) -> nu.Nu:
    """The page of hits for ``q`` after ``cursor``, drawn under the ``drawn`` rows already there.

    ``cursor`` and ``drawn`` are the cell's own (``nu.let``), moved on by
    the page: the next page's cursor (None past the last) and the rows
    drawn so far. More shows while there is a next page.
    """

    def show(got: nu.ObjectRef) -> nu.Nu:
        held = nu.Dict(got)
        hits = nu.List(held["hits"])
        n = nu.Int(drawn)
        rows = nu.ForEachDo(nu.Enumerate(nu.Iter(hits)), lambda e: hit(n + e[0], e[1]))
        more = held["cursor"].is_(None).not_()
        nothing = EMPTY.set(label="Nothing found", description="Try other words, or fewer.")

        def said(count: nu.ObjectRef) -> nu.Nu:
            total = nu.Int(count)
            hits_said = nu.str(total) + nu.If(total == 1, " hit", " hits")
            line = SAID.set(nu.Str(hits_said) + nu.If(more, ", more below", ""))
            return drawn.set(total) >> nu.IfDo(
                total == 0, SAID.erase() >> nothing, line >> EMPTY.erase()
            )

        return (
            rows
            >> nu.let(said, count=n + hits.len())
            >> cursor.set(held["cursor"])
            >> nu.IfDo(more, MORE.init(), MORE.erase())
        )

    found = atomic(nuspace.search.found(q, limit=PAGE, after=cursor))
    return nu.let(show, got=found)


def ask(q: nu.StrArg, cursor: nu.ObjectRef, drawn: nu.ObjectRef) -> nu.Nu:
    """A new query: the hits drawn before it erased, then its first page; a blank one asks nothing."""
    asked = nu.Str(q).strip()
    idle = EMPTY.set(label="Search the space", description="Type to find the text cells hold.")
    fresh = HITS.erase() >> MORE.erase() >> drawn.set(0) >> cursor.set(None)
    return fresh >> nu.IfDo(asked == "", SAID.erase() >> idle, page(asked, cursor, drawn))


def out() -> nu.Nu:
    """The cell's program: the box, and the hits for what is in it, for as long as the cell runs."""

    def live(cursor: nu.ObjectRef, drawn: nu.ObjectRef) -> nu.Nu:
        def asked(event: nu.ObjectRef) -> nu.Nu:
            # A keystroke waits for the typing to settle; Enter or the box cleared asks at once.
            typing = nu.Dict(event).get_item("event", "") == "input"
            return nu.IfDo(typing, nu.Delay(SETTLE)) >> ask(nu.Str(ASK), cursor, drawn)

        moves = nu.OnAny(ASK.on_input(), ASK.on_change(), ASK.on_submit())
        more = nu.ReactEvery(MORE.on_click(), page(nu.Str(ASK).strip(), cursor, drawn))
        first = ASK.init() >> ask("", cursor, drawn)
        return first >> nu.ParallelAsync(nu.ReactLatest(moves, asked), more)

    return nu.let(live, cursor=None, drawn=0)


#: The cells the viewer is made with, in order, as ``(name, source)``.
CELLS = ((CELL, "from nuverse.system_planes.search.plane import out\n"),)


# --- Made by its install tree -------------------------------------------------------------------


def install(spec: PlaneSpec | None = None, **placement: object) -> nu.Nu:
    """Search's install tree: the viewer where its role finds none, then its view and the role.

    Safe to run again: one per space, under root, whatever placement is
    asked (``placement`` is what a spec's install is called with, and is
    not used). Two commits when made.
    """
    del placement
    name = registered_name(PLANE if spec is None else spec)
    return roles.install(ROLE, NAME, ICON, CELLS, spec=name)


#: Search as a spec: dot-named (hidden from ``+``), installed at every space's init.
PLANE = PlaneSpec(
    ".search",
    NAME,
    icon=ICON,
    description="Find the text the space holds.",
    autoseed=True,
    install=install,
)
