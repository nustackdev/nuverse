"""The done check: :func:`until_no_live_runs`, the end of a plane's run."""

from __future__ import annotations

import nu
from nuspace import ops
from nuspace.ops.brackets import atomic
from nuspace.places import Here
from nuspace.shapes import Space

from .children import RECHECK, changes, depth, key, listed, stopped_out


__all__ = ["until_no_live_runs"]


def _done(child: nu.Nu, below: nu.Nu) -> nu.Bool:
    """Whether a child is over for the live set: stopped and over, or ended at its current key."""
    at = key(child, below)
    row = Space.execs[Here.run].cells[at]
    current = (row.version.fallback(-1) == Space.nodes[child].prog_version.fallback(0)).and_(
        row.ran.fallback("") == row.token.fallback("")
    )
    ended = row.ended_at.exists().and_(current).and_(ops.execs.live(Here.run, at).not_())
    return ended.or_(stopped_out(child, below))


def until_no_live_runs() -> nu.Nu:
    """Return once every live child of the running plane has run to its end, or is stopped.

    A child with no attempt yet for its current key (just added, just
    edited, just restarted) keeps it going. A plane with no children is
    over at once. Level, with the standard re-checks. Cost per wake:
    O(children), a few point reads each.
    """

    def held(below: nu.ObjectRef) -> nu.Nu:
        over = nu.AllOf(nu.Map(listed(), lambda c: _done(c, below)))
        return nu.WaitUntil(changes(), atomic(over), **RECHECK)

    return nu.let(held, below=atomic(depth()))
