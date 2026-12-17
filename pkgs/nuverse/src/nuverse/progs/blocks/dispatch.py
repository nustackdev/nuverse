"""The one-shot fan-out over a plane's children: :func:`dispatch`, each live child once."""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
from nu.lang import UNSET, Unset
from nuspace.ops.brackets import atomic

from .children import Child, ensure, listed
from .placements import in_process
from .reconcile import arm, handed_env, items


if TYPE_CHECKING:
    from collections.abc import Callable


__all__ = ["dispatch"]


def dispatch(
    place: Callable[..., nu.Nu] | None = None,
    *,
    env: nu.DictArg[str, object] | Unset = UNSET,
) -> nu.Nu:
    """Run each live child of the running plane once, all at once; return when every one has.

    The children are read once, at start: no watch, no reconcile, so a
    child added, edited, restarted or removed mid run is not followed.
    Each runs as :func:`~.reconcile.supervise`'s arms do (:func:`~.reconcile.arm`):
    isolated, so a failing child settles ``failed`` and its siblings go on.
    A plane with no children returns at once. Every child's Run is
    ensured first, in one commit, then the keys read in another. Cost:
    O(children), a few point reads each.

    Args:
        place: Where a child runs (:mod:`.placements`). None runs each
            child here, as a task.
        env: Namespaces to override for the children, on top of the
            plane's own env (``Here.env``). Unset: the plane's own.
    """
    placing = place or in_process
    each = arm(placing, handed_env(env))
    made = nu.ForEachDo(listed(), lambda c: ensure(nu.Str(c), into=Child.run))
    ran = nu.let(lambda kept: nu.ForEachParAsync(kept, each), kept=atomic(items()))
    return nu.let(Child, atomic(made) >> ran, run="")
