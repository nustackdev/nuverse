"""What the blocks read of the running plane's children: exec keys, who is out, what moves the set.

Each reads :class:`~nuspace.kernel.here.Here`: the blocks run inside a plane's
``cell_body``, under its run, in whatever process its prog runs.
"""

from __future__ import annotations

import nu
from nuspace import ops
from nuspace.kernel.here import Here, here_id
from nuspace.ops.brackets import atomic
from nuspace.shapes import Space


__all__ = ["RECHECK", "changes", "depth", "key", "listed", "stopped_out"]


#: The standard re-checks every level fold here opts in to.
RECHECK = {"after": nu.RECHECK_AFTER, "every": nu.RECHECK_EVERY}


def depth() -> nu.Int:
    """The length of the running run's own chain: where exec keys start in ``Here.cell``."""
    return Space.runs[Here.run].cell.len()


def listed() -> nu.List:
    """The running plane's live cells, in order: its child planes run when opened or booted, not here."""
    return ops.node.children(here_id(), exclude_planes=True)


def key(child: nu.StrArg, depth: nu.IntArg) -> nu.Str:
    """A child's exec key in the running run."""
    return ops.execs.key_below(Here.cell, depth, child)


def stopped_out(child: nu.StrArg, depth: nu.IntArg) -> nu.Bool:
    """Whether a child is stopped and its attempt is over: out of the live set."""
    at = key(child, depth)
    row = Space.execs[Here.run].cells[at]
    return row.stopped_at.exists().and_(ops.execs.live(Here.run, at).not_())


def changes() -> nu.Nu:
    """What moves the live set: the plane's version (children, their progs), the execs' lives and asks."""
    sheet = Space.execs[Here.run]
    return nu.OnAny(
        atomic(Space.nodes[here_id()].version.on_change()),
        atomic(sheet.live.on_change()),
        atomic(sheet.asked_at.on_change()),
    )
