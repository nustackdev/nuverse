"""What the blocks read of the running plane's children: exec keys, who is out, what wakes them.

Each reads :class:`~nuspace.kernel.here.Here`: the blocks run inside a plane's
``cell_body``, under its run, in whatever process its prog runs.
"""

from __future__ import annotations

import nu
from nuspace import ops
from nuspace.kernel.here import Here, here_id
from nuspace.shapes import Space


__all__ = ["child_change", "depth", "key", "listed", "membership", "stopped_out"]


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


def membership() -> nu.Nu:
    """What moves the running plane's list of children: its ``Children.modified_at``, one key.

    Stamped by every write to its entries: an add, a removal, a restore, a
    move, a link, a transfer in or out, a rename. Never by a child's own slots.
    """
    return Space.entries[here_id()].modified_at.on_change()


def child_change(child: nu.StrArg, depth: nu.IntArg) -> nu.Nu:
    """What moves one child's key: its ``prog_version`` and its exec's restart token. Two keys.

    A stop is not here: the child's body watches its own ``stopped_at`` and
    leaves, and its arm, finished, stays finished until the key moves.
    """
    return nu.OnAny(
        Space.nodes[child].prog_version.on_change(),
        Space.execs[Here.run].cells[key(child, depth)].token.on_change(),
    )
