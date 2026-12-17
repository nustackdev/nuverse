"""The ``runs`` Plane: what the kernel is running now, live.

Three cells, each drawn again when what is live changes, at most once a
:data:`GAP` (the whole kernel's Runs move in bursts), and only when what
it shows did: the counts, the live top-level Runs (what the kernel
dispatched), and the live Runs below them (each cell executing inside
one, at any depth). Everything is read off ``Space.run_indexes.live``, the
Run records it names and, below each, the ``live_children`` sets down the
tree, so it costs what is running, never history. Times are drawn by the
browser from when each attempt started, so nothing redraws as the clock moves.

The cells are shims (:func:`~nuverse.planes.shim`): :func:`counts`,
:func:`live` and :func:`cells` here are their code.
"""

from __future__ import annotations

import nu
import nuspace
import nuspace.web as web
import nustd.ui
from nuspace.kernel.records import live_below
from nuspace.specs import PlaneSpec
from nuverse import installs
from nuverse.plane import DocPlane
from nuverse.planes import shim


__all__ = [
    "CELLS",
    "CELLS_TABLE",
    "COUNTS",
    "GAP",
    "LIVE",
    "LIVE_INDEX",
    "PLANE",
    "PLANE_COLUMN",
    "POOL_COLUMN",
    "RUNS_TABLE",
    "STARTED_COLUMN",
    "Cells",
    "Counts",
    "Live",
    "cells",
    "count_column",
    "counts",
    "draw_cells",
    "draw_counts",
    "draw_live",
    "id_column",
    "ids",
    "live",
    "live_cells",
    "lives",
    "ms",
    "pool_of",
    "throttled",
    "tile",
]


#: The least time between two draws of a cell here, in seconds: what is live moves in bursts.
GAP = 0.5


def throttled(change: nu.Nu, draw: nu.Nu) -> nu.Nu:
    """``draw`` at once on a change, then at most once a :data:`GAP`, a burst merged into one more."""
    return nu.Reconcile(nuspace.atomic(change), draw >> nu.Delay(GAP))


def ids(held: nu.Nu) -> nu.List:
    """The keys of a live set, ``[]`` when it is not there. A read.

    A Run's live sets may be gone, or never made, by the time a read
    races its end: that reads none.
    """
    return nu.List(nu.If(held.exists(), nu.list(held.keys()), []))


def lives() -> list[nu.Nu]:
    """What says what is live moved: a Run coming or going at any level, an attempt starting, a carrier.

    Fresh subscriptions on every call.
    """
    runs = nuspace.Space.runs
    return [
        LIVE_INDEX.on_children_change(),
        runs.on_descendants_change("*", "live_children", "*"),
        runs.on_descendants_change("*", "started_at"),
        runs.on_descendants_change("*", "carrier"),
    ]


def ms(t: nu.Nu) -> nu.Nu:
    """Epoch seconds ``t`` as the epoch ms a ``RelativeTime`` cell draws, blank while ``t`` reads NULL."""
    return nu.If(nu.IsNull(t), "", nu.int(nu.Float(t) * 1000))


def tile(grid: nustd.ui.GridRef, name: str, label: str, value: nu.Nu) -> nu.Nu:
    """One count in a tile grid: a small Card holding a Stat, at ``grid[name]``."""
    card = grid[name].to(nustd.ui.CardRef.slot(size="sm"))
    return card[0].to(nustd.ui.StatRef).set(nu.str(value), label=label)


def _column(key: str, label: str, cell: object = None, **more: object) -> dict:
    # Nothing sorts: the rows keep the order they are read in.
    column: dict = {"key": key, "label": label, "sortable": False, **more}
    if cell is not None:
        column["cell"] = cell
    return column


#: Columns the system tables share.
PLANE_COLUMN = _column("plane", "Plane", nustd.ui.PageLinkRef.slot(variant="inline"), wrap="nowrap")
POOL_COLUMN = _column("pool", "Pool", nustd.ui.BadgeRef.slot(size="sm"))
STARTED_COLUMN = _column("started", "Started", nustd.ui.RelativeTimeRef, wrap="nowrap")


def id_column(key: str, label: str) -> dict:
    """An id column: cut short, and left out on a narrow pane."""
    return _column(key, label, wrap="truncate", max_width=160, hide_below=720)


def count_column(key: str, label: str) -> dict:
    """A count column, set to the end."""
    return _column(key, label, align="end")


#: The top-level Runs asked for and not ended.
LIVE_INDEX = nuspace.Space.run_indexes.live


def pool_of(run: nu.StrArg) -> nu.Nu:
    """The kind of pool a Run's carrier is from (``mp``), ``""`` before it is hosted."""
    carrier = nuspace.Space.runs[run].carrier
    return nu.If(carrier.exists(), nu.Dict(carrier)["kind"], "")


def live_cells(run: nu.StrArg) -> nu.List:
    """Every live Run below a top-level Run, at any depth, as Run ids, shallowest first. A read: O(those)."""
    return nu.List(nu.Collect(nu.Reversed(live_below(run))))


# --- counts ------------------------------------------------------------------------------


class Counts(nu.Shape):
    """The ``counts`` cell's root: a grid of count tiles."""

    tiles = nustd.ui.GridRef.slot(max_columns=4, min_cell_width=160, gap=3)


def _counts() -> nu.List:
    runs = ids(LIVE_INDEX)
    held = runs.iter().map(lambda r: live_cells(nu.Str(r)).len())
    return nu.List.of(runs.len(), nu.Sum(held), nu.Count(runs.iter().filter(_hosted)))


def _hosted(r: nu.Nu) -> nu.Bool:
    """Whether a live Run sits on a carrier: started, its pool handle written."""
    return nu.Bool(nuspace.Space.runs[nu.Str(r)].carrier.exists())


def draw_counts() -> nu.Nu:
    """Read the counts once and draw the tiles."""

    def tiles(n: nu.ObjectRef) -> nu.Nu:
        got = nu.List(n)
        return (
            tile(Counts.tiles, "runs", "Live runs", got[0])
            >> tile(Counts.tiles, "cells", "Live cells", got[1])
            >> tile(Counts.tiles, "carriers", "Carriers up", got[2])
        )

    return nu.let(tiles, n=nuspace.atomic(_counts()))


def counts(plane: nu.StrArg) -> nu.Nu:
    """The ``counts`` cell: live runs, live cells, carriers up, drawn again when one moves."""
    return throttled(nu.OnAny(*lives()), draw_counts())


# --- live runs --------------------------------------------------------------------------


class Live(nu.Shape):
    """The ``live`` cell's root: a titled Card holding the table."""

    runs = nustd.ui.CardRef.slot(title="Live runs", subtitle="Runs the kernel is hosting now")


RUNS_TABLE = Live.runs[0].to(
    nustd.ui.DataTableRef.slot(
        columns=[
            PLANE_COLUMN,
            POOL_COLUMN,
            _column("by", "By"),
            count_column("cells", "Cells"),
            STARTED_COLUMN,
            id_column("run", "Run"),
        ],
        row_key="run",
        label="Live runs",
    )
)


def _live_rows() -> nu.List:
    def row(at: nu.ObjectRef) -> nu.Dict:
        r = nu.Str(at)
        run = nuspace.Space.runs[r]
        return nu.Dict.of(
            plane=web.plane_link(nu.Str(run.node)),
            pool=pool_of(r),
            by=run.by.fallback(""),
            cells=live_cells(r).len(),
            started=ms(run.started_at),
            run=r,
        )

    return ids(LIVE_INDEX).iter().map(row).to_list()


def draw_live() -> nu.Nu:
    """Read the live top-level Runs once and draw their table."""
    return nu.let(lambda held: RUNS_TABLE.set_rows(held), held=nuspace.atomic(_live_rows()))


def live(plane: nu.StrArg) -> nu.Nu:
    """The ``live`` cell: every live top-level Run, drawn again when what is live moves."""
    return throttled(nu.OnAny(*lives()), draw_live())


# --- live cells --------------------------------------------------------------------------


class Cells(nu.Shape):
    """The ``cells`` cell's root: a titled Card holding the table."""

    cells = nustd.ui.CardRef.slot(
        title="Live cells", subtitle="The cells executing inside those runs"
    )


CELLS_TABLE = Cells.cells[0].to(
    nustd.ui.DataTableRef.slot(
        columns=[
            PLANE_COLUMN,
            _column("cell", "Cell", wrap="truncate", max_width=180),
            _column("state", "State", nustd.ui.StatusPillRef),
            _column("by", "By", hide_below=640),
            count_column("version", "Version"),
            STARTED_COLUMN,
            id_column("run", "Run"),
            id_column("id", "ID"),
        ],
        row_key="id",
        label="Live cells",
    )
)


def _cell_rows() -> nu.List:
    def row(r: nu.Str, at: nu.ObjectRef) -> nu.Dict:
        c = nu.Str(at)
        child = nuspace.Space.runs[c]
        running = child.state.fallback("") == nuspace.shapes.STATE_RUNNING
        return nu.Dict.of(
            plane=web.plane_link(nu.Str(child.parent)),
            cell=nuspace.cell.title(nuspace.Cell.from_id(child.node)),
            state=nu.Dict.of(
                label=nu.If(running, "running", "starting"),
                tone=nu.If(running, "ok", "neutral"),
            ),
            by=nuspace.Space.runs[r].by.fallback(""),
            version=child.version.fallback(0),
            started=ms(child.started_at),
            run=r,
            id=c,
        )

    def of_run(at: nu.ObjectRef) -> nu.List:
        r = nu.Str(at)
        return live_cells(r).iter().map(lambda c: row(r, c)).to_list()

    return nu.List(nu.Collect(nu.Flatten(ids(LIVE_INDEX).iter().map(of_run))))


def draw_cells() -> nu.Nu:
    """Read the live cells once and draw their table."""
    return nu.let(lambda held: CELLS_TABLE.set_rows(held), held=nuspace.atomic(_cell_rows()))


def cells(plane: nu.StrArg) -> nu.Nu:
    """The ``cells`` cell: every live Run below a live top-level Run, drawn again when what is live moves."""
    return throttled(nu.OnAny(*lives()), draw_cells())


COUNTS = shim("runs", "counts")
LIVE = shim("runs", "live")
CELLS = shim("runs", "cells")


PLANE = PlaneSpec(
    "runs",
    "Runs",
    group="System",
    icon="activity",
    description="Live runs and the cells executing in them, kept live.",
    install=installs.plane(DocPlane, cells=(("counts", COUNTS), ("live", LIVE), ("cells", CELLS))),
)
