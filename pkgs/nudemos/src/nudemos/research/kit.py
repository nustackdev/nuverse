"""What every desk cell shares: the store, where pages live, how pages and runs are made.

- :class:`Desk`: the one store, in the desk plane's state (:data:`DESK`). Sources, claims,
  the evidence linking them, models, eval runs with their answers, the
  probe's answers, the notebook. Every page reads and writes it there, so a
  piece of evidence added on a source page moves the claim, the board, the
  week's digest and the notebook at once.
- :func:`on_desk`: a cell's body over :data:`DESK`, wherever in the tree
  the cell's page sits. One desk per space: its plane is the newest made
  from :data:`SPEC`, so every cell finds it in one index read.
- Plane ids are minted. The desk keeps them (:class:`Planes`): sections by
  name, sources, claims and runs by key, each run's job, the probe. Any cell
  links any page with one read, never by building an id.
- :func:`seed`, :func:`add_source`, :func:`add_claim`, :func:`launch_run`:
  cells writing planes. A run is a page and a headless job under it, the job
  asking Claude in its own process (:mod:`.job`).

The reading of the store, scores and digests, is plain Python in :mod:`.views`.
"""

from __future__ import annotations

import hashlib
import re
import time
from typing import TYPE_CHECKING, Any

import nu
import nuspace
import nustd.kv
import nustd.time
from nuspace import Space
from nuspace.ops import node
from nuspace.specs import CellSpec, PlaneSpec, WebOptions
from nuspace.utils import MintId
from nuverse.progs.parallel import async_, multiproc

from .. import bases, headless
from . import views


if TYPE_CHECKING:
    from collections.abc import Callable


__all__ = [
    "BASE_ID",
    "DESK",
    "ROOT",
    "SPEC",
    "Desk",
    "Planes",
    "add_claim",
    "add_evidence",
    "add_source",
    "changes",
    "claim_plane",
    "launch_run",
    "merged",
    "on_desk",
    "on_page",
    "patch",
    "run_plane",
    "section_plane",
    "seed",
    "set_status",
    "source_plane",
    "specs",
    "whole",
]


#: The root Plane's name. Pages it makes are ``research_source``, ``research_claim`` and so on.
ROOT = "research"

#: ``spec`` of a run's job, and of the probe's.
RUN_JOB, PROBE_JOB = "research_run_job", "research_probe_job"

#: The name the desk's spec registers under: one desk per space, the newest
#: plane made from it. Spelled out so no module reads the registry while it loads.
SPEC = "nudemos.research"

#: The desk plane's id, one index read. NULL while the space has no desk.
BASE_ID = bases.newest(SPEC)


def specs(cells: tuple[tuple[str, str], ...]) -> tuple[CellSpec, ...]:
    """``(name, source)`` per cell as the CellSpecs a PlaneSpec nests, each named ``name``."""
    return tuple(
        CellSpec(name, name.replace("_", " ").capitalize(), src, classes=("web",))
        for name, src in cells
    )


class Planes(nu.Shape):
    """The ids of the planes the desk made: sections by name; sources, claims and runs by key; each run's job; the probe."""

    sections = nustd.kv.DictRef.slot(str)
    sources = nustd.kv.DictRef.slot(str)
    claims = nustd.kv.DictRef.slot(str)
    runs = nustd.kv.DictRef.slot(str)
    jobs = nustd.kv.DictRef.slot(str)
    probe = nustd.kv.StrRef.slot()


class Desk(nu.Shape):
    """The desk's store. Values are plain dicts (see :mod:`.data` for their fields)."""

    sources = nustd.kv.DictRef.slot(dict)
    claims = nustd.kv.DictRef.slot(dict)
    evidence = nustd.kv.DictRef.slot(dict)
    models = nustd.kv.DictRef.slot(dict)
    # A run: {key, model, style, context, status, at, done_at, answers: {qid: answer}, by}.
    runs = nustd.kv.DictRef.slot(dict)
    # The probe's answers, newest last, and what steers it.
    probes = nustd.kv.ListRef.slot(dict)
    probe = nustd.kv.ObjectRef.slot()
    paused = nustd.kv.BoolRef.slot()
    asked = nustd.kv.IntRef.slot()
    notebook = nustd.kv.ListRef.slot(dict)
    seeded = nustd.kv.BoolRef.slot()
    # The ids of the planes it made (:class:`Planes`).
    planes = nustd.kv.ShapeRef.slot(Planes)


#: The desk, in the desk plane's state: what every page reads and writes.
DESK = nuspace.at.id(BASE_ID).state(Desk)


# --- where things are -----------------------------------------------------------------------


def about(plane: nu.StrArg) -> nu.Str:
    """What a page is about, from its meta: a source's, a claim's or a run's key."""
    return nu.str(Space.nodes[plane].meta["subject"].fallback(""))


def on_desk(plane: str, build: Callable[[nu.Str], nu.Nu]) -> nu.Nu:
    """``build(base)``, the desk plane's id read once, bracketed step by step: a cell's body over :data:`DESK`."""
    del plane
    return nu.let(lambda base: nuspace.bracketed(build(nu.Str(base))), base=nuspace.atomic(BASE_ID))


def on_page(plane: str, build: Callable[[nu.Str, nu.Str], nu.Nu]) -> nu.Nu:
    """``build(base, subject)`` on an item page, as :func:`on_desk`."""
    return nu.let(
        lambda s: on_desk(plane, lambda b: build(b, nu.Str(s))), s=nuspace.atomic(about(plane))
    )


def source_plane(key: nu.StrArg) -> nu.Str:
    """A source page's plane id, NULL before it is made. Bare read."""
    return nu.Str(DESK.planes.sources[key])


def claim_plane(key: nu.StrArg) -> nu.Str:
    """A claim page's plane id, NULL before it is made. Bare read."""
    return nu.Str(DESK.planes.claims[key])


def run_plane(key: nu.StrArg) -> nu.Str:
    """A run page's plane id, NULL before it is made. Bare read."""
    return nu.Str(DESK.planes.runs[key])


def section_plane(name: str) -> nu.Str:
    """A section's plane id: ``reading``, ``claims``, ``models``, ``evals``, ``watch``, ``notebook``. Bare read."""
    return nu.Str(DESK.planes.sections[name])


# --- reading the desk ------------------------------------------------------------------------


def whole() -> nu.Dict:
    """The whole desk as one dict of plain values, for a view that reads across it."""
    return nu.Dict.of(
        sources=DESK.sources.extract(),
        claims=DESK.claims.extract(),
        evidence=DESK.evidence.extract(),
        models=DESK.models.extract(),
        runs=DESK.runs.extract(),
        probes=DESK.probes.extract(),
        probe=DESK.probe.fallback({}),
        notebook=DESK.notebook.extract(),
        planes=nu.Dict(DESK.planes.extract()).fallback({}),
    )


def changes(*names: str) -> list[nu.Nu]:
    """The subscriptions a view follows: every part of the desk, or the ``names`` given."""
    every = (
        "sources",
        "claims",
        "evidence",
        "models",
        "runs",
        "probes",
        "probe",
        "notebook",
        "planes",
    )
    return [getattr(DESK, n).on_change() for n in names or every]


@nu.host
def merged(value: dict | None, fields: dict) -> dict:
    """``value`` with ``fields`` written over it."""
    return {**(value or {}), **fields}


def patch(ref: nu.Nu, fields: nu.Nu) -> nu.Nu:
    """Write ``fields`` over the dict at ``ref``, in the commit that reads it."""
    return nuspace.atomic(ref.set(merged(ref.fallback({}), fields)))


# --- making pages ---------------------------------------------------------------------------


def _page(
    held: nu.Nu,
    parent: nu.Nu,
    name: nu.Nu,
    kind: str,
    subject: nu.Nu,
    icon: nu.StrArg,
    cells: tuple[tuple[str, str], ...],
) -> nu.Nu:
    """A page under ``parent`` with its cells, made once: a page the desk holds already is left alone.

    ``held`` is the desk's slot for the page's id (eg ``DESK.planes.sources[key]``).
    ``parent`` is read in a snapshot of its own first. Made from a spec named
    ``research_<kind>``, on the web, in a row of commits: the plane with its
    cells and web row, then its icon and subject (``subject`` in its meta),
    then its id into ``held``.
    """
    spec = PlaneSpec(
        f"{ROOT}_{kind}",
        kind.title(),
        cells=specs(cells),
        web=WebOptions(editable=True, width="board"),
        prog=async_.SOURCE,
    )

    def make(made: nu.ObjectRef, under: nu.ObjectRef) -> nu.Nu:
        pid = nu.Str(made)
        marked = nuspace.cell.set_icon(pid, icon) >> nuspace.cell.set_meta(
            pid, nu.Dict.of(subject=subject)
        )
        parent = nu.Str(under)
        return (
            nuspace.plane.add(parent, spec=spec, name=node.free_name(parent, name), into=made)
            >> nuspace.atomic(marked)
            >> nuspace.atomic(held.set(pid))
        )

    new = nu.let(
        lambda made: nu.let(lambda under: make(made, under), under=nuspace.atomic(parent)), made=""
    )
    return nu.IfDo(nu.Bool(nuspace.atomic(held.exists())).not_(), new)


def wear(held: nu.Nu, icon: nu.StrArg) -> nu.Nu:
    """The page at ``held`` (a desk slot holding its id) to wear ``icon`` when it differs, in one commit.

    A page not made yet is left alone.
    """
    pid = nu.Str(held)
    differs = nu.If(
        held.exists(),
        nuspace.cell.exists(pid).and_(Space.nodes[pid].icon.fallback("") != icon),
        False,
    )
    return nuspace.atomic(nu.IfDo(differs, nuspace.cell.set_icon(pid, icon)))


#: A source page's icon by its status, and a claim page's by its standing.
SOURCE_ICONS = {
    "queued": "lucide:bookmark",
    "reading": "lucide:book-open",
    "read": "lucide:file-text",
}
CLAIM_ICONS = {"ok": "emoji:🟢", "info": "emoji:🔵", "warn": "emoji:🟠", "danger": "emoji:🔴"}

source_icon = nu.host(
    lambda status: SOURCE_ICONS.get(status, "lucide:file-text"), name="SourceIcon"
)


def _source_page(base: nu.Str, key: nu.Nu, title: nu.Nu, status: nu.Nu) -> nu.Nu:
    from .cells import SOURCE

    held, parent = DESK.planes.sources[key], section_plane("reading")
    return _page(held, parent, title, "source", key, source_icon(status), SOURCE)


def set_status(base: nu.StrArg, key: nu.Nu, status: nu.Nu) -> nu.Nu:
    """A source's reading status, kept, and its page's icon to match. Inside :func:`on_desk`."""
    return patch(DESK.sources[key], nu.Dict.of(status=status)) >> wear(
        DESK.planes.sources[key], source_icon(status)
    )


def _claim_page(base: nu.Str, key: nu.Nu, label: nu.Nu, icon: nu.StrArg = "emoji:⚪") -> nu.Nu:
    from .cells import CLAIM

    held, parent = DESK.planes.claims[key], section_plane("claims")
    return _page(held, parent, label, "claim", key, icon, CLAIM)


def _run_page(base: nu.Str, key: nu.Nu, label: nu.Nu) -> nu.Nu:
    from .cells import RUN

    held, parent = DESK.planes.runs[key], section_plane("evals")
    return _page(held, parent, label, "run", key, "lucide:chart-column", RUN)


def _keep(base: nu.Str, term: nu.Nu) -> nu.Nu:
    """``term``, a write over :data:`DESK`, in one commit."""
    del base
    return nuspace.atomic(term)


def add_source(base: nu.Str, source: nu.Nu) -> nu.Nu:
    """``source`` (a dict, ``key`` and ``title`` at least) into the desk, and its page. Once per key."""

    def add(s: nu.ObjectRef) -> nu.Nu:
        src = nu.Dict(s)
        key = nu.Str(src["key"])
        kept = _keep(base, nu.IfDo(DESK.sources.contains(key).not_(), DESK.sources[key].set(src)))
        return kept >> _source_page(base, key, src["title"], src["status"])

    return nu.let(add, s=source)


def add_claim(base: nu.Str, claim: nu.Nu) -> nu.Nu:
    """``claim`` (a dict, ``key``, ``text`` and ``label``) into the desk, and its page. Once per key."""

    def add(c: nu.ObjectRef) -> nu.Nu:
        cl = nu.Dict(c)
        key = nu.Str(cl["key"])
        kept = _keep(base, nu.IfDo(DESK.claims.contains(key).not_(), DESK.claims[key].set(cl)))
        return kept >> _claim_page(base, key, cl["label"])

    return nu.let(add, c=claim)


def add_evidence(base: nu.Str, ev: nu.Nu) -> nu.Nu:
    """A piece of evidence (``source``, ``claim``, ``stance``, ``weight``, ``note``) into the desk."""
    return nu.let(lambda e: _keep(base, DESK.evidence[nu.Str(nu.Dict(e)["key"])].set(e)), e=ev)


opening = nu.host(views.opening, name="Opening")
run_title = nu.host(views.title_of_run, name="RunTitle")


@nu.host
def _due_pages(d: dict) -> dict[str, list]:
    """Every item the desk holds, as what its page needs: ``[key, title, status or icon]``."""
    sc = views.scores(d["claims"], d["evidence"], d["runs"], d["models"], d["probes"])
    return {
        "sources": [[k, s["title"], s.get("status", "queued")] for k, s in d["sources"].items()],
        "claims": [[k, c["label"], CLAIM_ICONS[sc[k]["tone"]]] for k, c in d["claims"].items()],
        "runs": [[k, views.title_of_run(r)] for k, r in d["runs"].items()],
    }


def seed(base: nu.Str) -> nu.Nu:
    """The desk made whole: its opening content once, then every page it should have.

    The content goes in one commit, the first time, whichever tab gets there
    first: the flag is taken in the commit that writes it. Times in
    :mod:`.data` are days ago; they are made real here, against now.

    The pages are made on every open, each only if it is missing: a first
    open cut short (its tab closed while the pages were being made) is
    finished by the next.
    """
    from . import cells

    def section(name: str, label: str, icon: str, cs: tuple[tuple[str, str], ...]) -> nu.Nu:
        return _page(DESK.planes.sections[name], base, label, "section", name, icon, cs)

    def store(o: nu.ObjectRef) -> nu.Nu:
        od = nu.Dict(o)
        return (
            DESK.sources.set(od["sources"])
            >> DESK.claims.set(od["claims"])
            >> DESK.evidence.set(od["evidence"])
            >> DESK.models.set(od["models"])
            >> DESK.runs.set(od["runs"])
            >> DESK.notebook.set(od["notebook"])
            >> DESK.probes.set(od["probes"])
            >> DESK.probe.set(od["probe"])
            >> DESK.paused.set(False)
            >> DESK.seeded.set(True)
        )

    content = _keep(
        base, nu.IfDo(DESK.seeded.is_null(), nu.let(store, o=opening(nustd.time.time())))
    )

    def pages(due: nu.ObjectRef) -> nu.Nu:
        d = nu.Dict(due)

        def src(s: nu.Nu) -> nu.Nu:
            row = nu.List(s)
            return _source_page(base, nu.Str(row[0]), row[1], row[2])

        def claim(c: nu.Nu) -> nu.Nu:
            row = nu.List(c)
            return _claim_page(base, nu.Str(row[0]), row[1], row[2])

        def run(r: nu.Nu) -> nu.Nu:
            row = nu.List(r)
            return _run_page(base, nu.Str(row[0]), row[1])

        return (
            nu.ForEachDo(nu.List(d["sources"]), src)
            >> nu.ForEachDo(nu.List(d["claims"]), claim)
            >> nu.ForEachDo(nu.List(d["runs"]), run)
        )

    held = nuspace.atomic(_due_pages(whole()))
    return (
        content
        >> section("reading", "Reading list", "lucide:library", cells.READING)
        >> section("claims", "Claims", "lucide:list-checks", cells.CLAIMS)
        >> section("models", "Models", "lucide:boxes", cells.MODELS)
        >> section("evals", "Evals", "lucide:gauge", cells.EVALS)
        >> section("watch", "Watch", "lucide:activity", cells.WATCH)
        >> section("notebook", "Notebook", "lucide:notebook-pen", cells.NOTEBOOK)
        >> nu.let(pages, due=held)
        >> start_probe(base)
    )


# --- runs and the probe ---------------------------------------------------------------------


@nu.host
def new_run(model: str, style: str, context: str, by: str, n: int) -> dict[str, Any]:
    """A run as launched: queued, no answers yet, keyed by when and what."""
    return {
        "key": f"r{int(time.time()) % 10_000_000:07d}{'abcdefgh'[n % 8]}",
        "model": model,
        "style": style,
        "context": context,
        "status": "queued",
        "at": time.time(),
        "done_at": 0.0,
        "answers": {},
        "by": by,
    }


def launch_run(base: nu.Str, run: nu.Nu) -> nu.Nu:
    """A run into the desk, its page, and its job under the page, supervised: it starts now."""
    from .job import job_source

    source = nu.host(job_source, name="RunSource")

    def made(r: nu.ObjectRef) -> nu.Nu:
        rd = nu.Dict(r)
        key = nu.Str(rd["key"])

        def job(ids: nu.ObjectRef) -> nu.Nu:
            page, jid = nu.Str(nu.List(ids)[0]), nu.Str(nu.List(ids)[1])
            cells = [("ask", source(rd))]
            make = headless.make(
                jid, parent=page, name="job", prog=multiproc.SOURCE, spec=RUN_JOB, cells=cells
            )
            return headless.once(jid, make) >> headless.supervise(jid)

        # The job's id minted and kept with the run's page, then the job under the page.
        held = DESK.planes.jobs[key]
        claimed = _keep(base, held.init(MintId("p")))
        ids = nuspace.atomic(nu.List.of(run_plane(key), held))
        return (
            _keep(base, DESK.runs[key].set(rd))
            >> _run_page(base, key, run_title(rd))
            >> claimed
            >> nu.let(job, ids=ids)
        )

    return nu.let(made, r=run)


def start_probe(base: nu.Str) -> nu.Nu:
    """The probe: a headless job under Watch, put under the supervisor. Once per desk."""
    from .job import probe_source

    def made(ids: nu.ObjectRef) -> nu.Nu:
        pid, watch = nu.Str(nu.List(ids)[0]), nu.Str(nu.List(ids)[1])
        make = headless.make(
            pid,
            parent=watch,
            name="probe",
            prog=multiproc.SOURCE,
            spec=PROBE_JOB,
            cells=[("probe", probe_source())],
        )
        return headless.once(pid, make) >> headless.supervise(pid)

    # Its id minted once and kept on the desk, then the job under Watch.
    claimed = _keep(base, DESK.planes.probe.init(MintId("p")))
    ids = nuspace.atomic(nu.List.of(DESK.planes.probe, section_plane("watch")))
    return claimed >> nu.let(made, ids=ids)


# --- what is typed ---------------------------------------------------------------------------


def _tag(text: str) -> str:
    return hashlib.blake2b(text.encode(), digest_size=2).hexdigest()


@nu.host
def typed_source(title: str, authors: str, year: str, venue: str, arxiv: str, by: str) -> dict:
    """A source from the add form: an arXiv id like ``2501.12948`` gives the link."""
    title = title.strip()
    key = re.sub(r"[^a-z0-9]+", "", (authors.split()[0] if authors.strip() else title).lower())
    try:
        yr = int(year)
    except ValueError:
        yr = 0
    ident = arxiv.strip().removeprefix("arXiv:").removeprefix("https://arxiv.org/abs/")
    return {
        "tldr": "",
        "notes": "",
        "key": f"{key[:16]}{yr or ''}{_tag(title)}",
        "title": title,
        "authors": authors.strip() or "Unknown",
        "year": yr,
        "venue": venue.strip() or "arXiv",
        "arxiv": ident,
        "url": f"https://arxiv.org/abs/{ident}" if ident else "",
        "status": "queued",
        "at": time.time(),
        "by": by,
    }


@nu.host
def typed_claim(text: str, topic: str, by: str) -> dict:
    """A claim from the add form."""
    text = text.strip()
    words = re.sub(r"[^a-z0-9 ]+", "", text.lower()).split()
    return {
        "key": "c" + "".join(w[0] for w in words[:6]) + f"{_tag(text)}",
        "text": text,
        "label": views.short(text),
        "topic": topic.strip() or "Open",
        "at": time.time(),
        "by": by,
    }


@nu.host
def typed_evidence(source: str, claim: str, stance: str, weight: str, note: str, by: str) -> dict:
    """A piece of evidence from a source page's form."""
    try:
        w = max(1, min(3, int(float(weight))))
    except ValueError:
        w = 1
    return {
        "key": f"{source}:{claim}",
        "source": source,
        "claim": claim,
        "stance": "against" if stance == "against" else "for",
        "weight": w,
        "note": note.strip(),
        "at": time.time(),
        "by": by,
    }
