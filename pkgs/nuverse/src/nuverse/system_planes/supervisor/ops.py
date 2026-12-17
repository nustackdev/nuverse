"""``nuverse.system_planes.supervisor``: the ops over the supervisor's policies.

Bare terms over the supervisor plane's state and ``/.init``'s, the caller
brackets them (``nuspace.atomic``): each writes State and reads Space, one
commit. The driver (:mod:`.plane`) acts on what they write. A supervised
plane is held at ``/.init`` (``nuspace.kernel.init.hold``), so init leaves
its runs to the supervisor even when it is on the boot list.
"""

from __future__ import annotations

import nu
from nu.lang import UNSET, Unset
from nuspace.errors import Exists, Missing, Refused
from nuspace.kernel import init
from nuspace.shapes import Space
from nuspace.utils.checks import node_live

from .shapes import POLICIES, supervised


__all__ = ["supervise", "unsupervise"]


def _checked(policy: nu.StrArg, delay: nu.FloatArg | Unset) -> nu.Nu:
    """The policy is one of :data:`~.shapes.POLICIES` and the delay not negative.

    Raises:
        Refused: When it runs: any other policy, a negative delay.
    """
    unknown = nu.List.of(*POLICIES).contains(policy).not_()
    checks = nu.Reject(
        unknown, "policy ", policy, " is none of ", ", ".join(POLICIES), exc_cls=Refused
    )
    if delay is UNSET:
        return checks
    return checks >> nu.Reject(
        nu.Float(delay) < 0.0, "delay ", nu.ToStr(delay), " is negative", exc_cls=Refused
    )


def supervise(
    plane: nu.StrArg,
    *,
    policy: nu.StrArg,
    delay: nu.FloatArg | Unset = UNSET,
    exists_ok: bool = False,
) -> nu.Nu:
    """Put a plane under the supervisor: it runs now, and again when its run ends as ``policy`` says.

    A plane whose supervisor Run is over (left down by its policy) is
    brought up again: supervising it forgets that Run, so the driver asks
    for a new one (a new ask, not a restart: this bracket writes State only). Cost: O(depth), a
    few reads and 4 keys.

    Args:
        plane: The plane.
        policy: :data:`~.shapes.ON_FAILURE` (restart after a failed exit) or
            :data:`~.shapes.ALWAYS` (after an ok or a failed one).
        delay: Seconds to wait before every restart. Unset: the backoff.
        exists_ok: An already supervised plane is fine: it gets the given
            policy and delay.

    Raises:
        Missing: No plane with that id.
        Removed: It is removed.
        Exists: It is supervised already, unless ``exists_ok``.
        Refused: A policy none of ``POLICIES``, a negative delay.
    """
    checks = _checked(policy, delay)
    row = supervised()[plane]
    taken = nu.Reject(
        row.policy.exists(), "plane ", plane, " is supervised already", exc_cls=Exists
    )
    run = row.run.fallback("")
    over = (run != "").and_(Space.run_indexes.live.contains(run).not_())
    timing = row.delay.erase() if delay is UNSET else row.delay.set(nu.float(delay))
    return (
        checks
        >> node_live(plane, "plane")
        >> (nu.Noop() if exists_ok else taken)
        >> row.policy.set(policy)
        >> timing
        >> nu.IfDo(over, row.run.erase())
        >> init.hold(plane)
    )


def unsupervise(plane: nu.StrArg, *, missing_ok: bool = False) -> nu.Nu:
    """Stop supervising a plane, and release it at ``/.init``. A run already going is left alone. Cost: O(1), 4 keys.

    Args:
        plane: The plane. Its row is not read: a removed plane comes off too.
        missing_ok: A plane not supervised is fine.

    Raises:
        Missing: It is not supervised, unless ``missing_ok``.
    """
    planes = supervised()
    if missing_ok:
        return planes.del_item(plane, missing_ok=True) >> init.release(plane)
    unknown = planes[plane].policy.exists().not_()
    off = planes.del_item(plane) >> init.release(plane)
    return nu.Reject(unknown, "plane ", plane, " is not supervised", exc_cls=Missing) >> off
