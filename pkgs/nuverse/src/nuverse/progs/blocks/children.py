"""What the blocks read of the running plane's children: their Runs, who is out, what wakes one.

Each reads :class:`~nuspace.kernel.here.Here`: the blocks run inside a plane's
``cell_body``, as an attempt of its Run, in whatever process its prog runs.
A child's Run is found under that Run by cell (``Run.children``), made on
first need (:func:`ensure`) and never re-pointed.
"""

from __future__ import annotations

import nu
from nuspace import ops
from nuspace.kernel.here import Here, here_id
from nuspace.shapes import STATE_RUNNING, Space


__all__ = ["Child", "child_change", "child_run", "ensure", "listed", "stopped_out"]


class Child(nu.Shape):
    """One child's own Run, once ensured: what its reconcile key and wake name."""

    run = nu.StrRef.slot()


def listed() -> nu.List:
    """The running plane's live cells, in order: its child planes run when opened or booted, not here."""
    return ops.node.children(here_id(), exclude_planes=True)


def child_run(child: nu.StrArg) -> nu.Str:
    """A child's Run under the running plane's Run, ``""`` before it has one. One point read."""
    return ops.run.child_of(Here.run, child)


def ensure(child: nu.StrArg, *, into: nu.Ref) -> nu.Nu:
    """A child's Run under the running plane's Run, made with its index entry when there is none. Bare."""
    return ops.run.ensure_child(Here.run, child, into=into)


def stopped_out(run: nu.StrArg) -> nu.Bool:
    """Whether a child's Run is stopped and its attempt is over: out of the live set. Two point reads."""
    row = Space.runs[run]
    return row.stopped_at.exists().and_(row.state.fallback("") != STATE_RUNNING)


def child_change(child: nu.StrArg, run: nu.StrArg) -> nu.Nu:
    """What moves one child's key: its ``prog_version`` and its Run's restart token. Two keys.

    A stop is not here: the child's body watches its own ``stopped_at`` and
    leaves, and its arm, finished, stays finished until the key moves.
    """
    return nu.OnAny(
        Space.nodes[child].prog_version.on_change(),
        Space.runs[run].token.on_change(),
    )
