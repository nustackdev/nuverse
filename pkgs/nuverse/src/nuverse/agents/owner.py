"""The engine's ownership token: which execution of the engine cell owns an agent plane.

A token is ``<run>|<key>|<token>``: the kernel run the engine executes
under (``Here.run``), its exec key in that run (its chain below the run's
cell, ``""`` when the engine is the run's own cell) and the restart token
its attempt started under. A restart of the engine cell inside one run
(its token bumped) is a new owner, so the replaced attempt never passes for
the live one. The token is live while that exec is live under that token,
inside a live run, or, with no key, while the run is live.
"""

from __future__ import annotations

import nu
from nuspace import execs
from nuspace.kernel.here import Here
from nuspace.shapes import Space


__all__ = ["here_owner", "owner_live"]


def _below(chain: object, depth: object) -> str:
    """The exec key of a chain in a run whose own chain is ``depth`` long."""
    return "/".join(str(i) for i in list(chain)[int(depth) :])  # type: ignore[call-overload]


def _part(owner: object, part: object) -> str:
    """One part of an owner token: 0 the run, 1 the exec key, 2 the restart token. ``""`` past the end."""
    parts = str(owner).split("|")
    return parts[int(part)] if int(part) < len(parts) else ""  # type: ignore[call-overload]


_Below = nu.host(_below, name="AgentExecKey")
_Part = nu.host(_part, name="AgentOwnerPart")


def here_owner() -> nu.Str:
    """The running engine's owner token. Reads the frame and the run's exec record."""
    run = nu.Str(Here.run)
    key = nu.Str(_Below(Here.cell, nu.Len(nu.List(Space.runs[run].cell))))
    token = nu.Str(nu.If(key == "", "", Space.execs[run].cells[key].ran.fallback("")))
    return run + "|" + key + "|" + token


def owner_live(owner: nu.StrArg) -> nu.Bool:
    """Whether the execution ``owner`` names is still live. ``""`` is not. A few point reads."""
    run, key, token = (nu.Str(_Part(owner, i)) for i in range(3))
    as_run = Space.run_indexes.live.contains(run)
    exec_live = execs.live(run, key).and_(Space.execs[run].cells[key].ran.fallback("") == token)
    held = nu.If(key == "", as_run, as_run.and_(exec_live))
    return nu.Bool(nu.If(run == "", False, held))
