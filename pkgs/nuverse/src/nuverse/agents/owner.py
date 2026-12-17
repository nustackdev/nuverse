"""The engine's ownership token: which attempt of the engine cell owns an agent plane.

A token is ``<run>|<attempt>``: the Run the engine executes as
(``Here.run``, its own Run at any level) and the attempt ``begin`` minted
for it (``Here.attempt``). A restart is a new attempt on the same Run, so
the replaced attempt never passes for the live one. The token is live
while its Run is ``running`` that attempt.
"""

from __future__ import annotations

import nu
from nuspace.kernel.here import Here
from nuspace.shapes import STATE_RUNNING, Space


__all__ = ["here_owner", "owner_live"]


def here_owner() -> nu.Str:
    """The running engine's owner token. A read of the frame."""
    return nu.Str(Here.run) + "|" + nu.Str(Here.attempt)


def owner_live(owner: nu.StrArg) -> nu.Bool:
    """Whether the attempt ``owner`` names is still live. ``""`` is not. Two point reads."""
    parts = nu.Str(owner).partition("|")
    run, attempt = nu.Str(parts[0]), nu.Str(parts[2])
    row = Space.runs[run]
    held = (row.attempt.fallback("") == attempt).and_(row.state.fallback("") == STATE_RUNNING)
    return nu.Bool(nu.If((run == "").or_(attempt == ""), False, held))
