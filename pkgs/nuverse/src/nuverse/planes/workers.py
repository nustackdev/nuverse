"""The ``workers`` Plane: the carriers the kernel's top-level Runs sit on, live.

Two cells, each drawn again when what is live changes, and only when what it
shows did: the counts per pool, and every live top-level Run's carrier (the
pool handle the dispatcher hosts it on, ``Run.carrier``). Read off
``Space.run_indexes.live`` and the Run records it names, so it costs what
is up, never history. Carriers a prog places its cells on
(``parallel.*.multiproc``) are written on the child Runs but belong to the
prog's own pools, and are not listed. Times are drawn by the browser from
when each attempt started, so nothing redraws as the clock moves.

The cells are shims (:func:`~nuverse.planes.shim`): :func:`counts` and
:func:`listing` here are their code.
"""

from __future__ import annotations

import nu
import nuspace
import nuspace.web as web
import nustd.ui
from nuspace.specs import PlaneSpec
from nuverse import installs
from nuverse.plane import DocPlane
from nuverse.planes import shim
from nuverse.planes.runs import (
    LIVE_INDEX,
    PLANE_COLUMN,
    POOL_COLUMN,
    STARTED_COLUMN,
    count_column,
    id_column,
    ids,
    live_cells,
    lives,
    ms,
    pool_of,
    throttled,
    tile,
)


__all__ = [
    "COUNTS",
    "PAGE",
    "PLANE",
    "POOLS",
    "TABLE",
    "TABLE_REF",
    "Counts",
    "Listing",
    "counts",
    "draw_counts",
    "draw_listing",
    "listing",
]


#: The most carriers the table lists.
PAGE = 100

#: The pools a top-level Run's carrier comes from.
POOLS = ("mp",)


# --- counts ------------------------------------------------------------------------------


class Counts(nu.Shape):
    """The ``counts`` cell's root: a grid of count tiles, all up then one per pool."""

    tiles = nustd.ui.GridRef.slot(max_columns=4, min_cell_width=160, gap=3)


def _pools() -> nu.List:
    # Each hosted live top-level Run's pool kind.
    hosted = ids(LIVE_INDEX).iter().filter(lambda r: nuspace.Space.runs[nu.Str(r)].carrier.exists())
    return hosted.map(lambda r: pool_of(nu.Str(r))).to_list()


def _count(held: nu.List, pool: str) -> nu.Nu:
    return nu.Count(held.iter().filter(lambda b: b == pool))


def draw_counts() -> nu.Nu:
    """Read the live carriers' pools once and draw the tiles."""

    def tiles(got: nu.ObjectRef) -> nu.Nu:
        held = nu.List(got)
        each = [tile(Counts.tiles, pool, pool, _count(held, pool)) for pool in POOLS]
        return tile(Counts.tiles, "up", "Up", held.len()) >> nu.Sequential(*each)

    return nu.let(tiles, got=nuspace.atomic(_pools()))


def counts(plane: nu.StrArg) -> nu.Nu:
    """The ``counts`` cell: carriers up, and per pool, drawn again when a Run comes, goes or is hosted."""
    # Carriers per pool: a top-level Run coming, going or hosted. No attempt moves them.
    hosted = [
        LIVE_INDEX.on_children_change(),
        nuspace.Space.runs.on_descendants_change("*", "carrier"),
    ]
    return throttled(nu.OnAny(*hosted), draw_counts())


# --- the table ---------------------------------------------------------------------------


class Listing(nu.Shape):
    """The ``workers`` cell's root: a titled Card holding the table."""

    workers = nustd.ui.CardRef.slot(title="Carriers", subtitle=f"Newest first, {PAGE} at most")


TABLE_REF = Listing.workers[0].to(
    nustd.ui.DataTableRef.slot(
        columns=[
            PLANE_COLUMN,
            POOL_COLUMN,
            count_column("cells", "Cells"),
            count_column("pid", "PID"),
            STARTED_COLUMN,
            id_column("run", "Run"),
        ],
        row_key="run",
        label="Carriers",
    )
)


def _rows() -> nu.List:
    def row(at: nu.ObjectRef) -> nu.Dict:
        r = nu.Str(at)
        run = nuspace.Space.runs[r]
        return nu.Dict.of(
            plane=web.plane_link(nu.Str(run.node)),
            pool=pool_of(r),
            cells=live_cells(r).len(),
            pid=nu.Dict(run.carrier)["pid"],
            started=ms(run.started_at),
            run=r,
        )

    # Run ids sort by when they were minted: newest first, one page of the hosted ones.
    newest = nu.List(LIVE_INDEX.reversed_keys(limit=PAGE))
    hosted = newest.iter().filter(lambda r: nuspace.Space.runs[nu.Str(r)].carrier.exists())
    return hosted.map(row).to_list()


def draw_listing() -> nu.Nu:
    """Read the live carriers once and draw the table."""
    return nu.let(lambda held: TABLE_REF.set_rows(held), held=nuspace.atomic(_rows()))


def listing(plane: nu.StrArg) -> nu.Nu:
    """The ``workers`` cell: every live top-level Run's carrier, newest first, drawn again when what is live moves."""
    return throttled(nu.OnAny(*lives()), draw_listing())


COUNTS = shim("workers", "counts")
TABLE = shim("workers", "listing")


PLANE = PlaneSpec(
    "workers",
    "Workers",
    group="System",
    icon="cpu",
    description="The carriers the kernel's top-level runs sit on, kept live.",
    install=installs.plane(DocPlane, cells=(("counts", COUNTS), ("workers", TABLE))),
)
