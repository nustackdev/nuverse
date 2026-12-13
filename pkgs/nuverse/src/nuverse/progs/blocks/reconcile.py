"""The reconcile over a plane's children: :func:`supervise`, one isolated arm per live child.

:func:`arm` and :func:`item` are shared with :func:`~.dispatch.dispatch`, the one-shot fan-out.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
from nu.lang import UNSET, Unset
from nuspace import cell_body, ops
from nuspace.kernel import lost_text
from nuspace.kernel.here import Here
from nuspace.ops.brackets import atomic
from nuspace.shapes import EXIT_FAILED, Space
from nuspace.utils.policies import report

from .children import child_change, depth, key, listed, membership, stopped_out
from .placements import in_process


if TYPE_CHECKING:
    from collections.abc import Callable


__all__ = ["arm", "handed_env", "item", "items", "supervise"]


def item(child: nu.StrArg, below: nu.Nu) -> nu.Nu:
    """One child's reconcile key, ``(id, prog_version, restart token)``; None once it is stopped and over."""
    token = Space.execs[Here.run].cells[key(child, below)].token.fallback("")
    keyed = nu.Tuple.of(child, Space.nodes[child].prog_version.fallback(0), token)
    return nu.If(stopped_out(child, below), None, keyed)


def items(below: nu.Nu) -> nu.List:
    """The live set's reconcile keys: :func:`item` per live child but the stopped."""
    kept = nu.Filter(listed(), lambda c: stopped_out(c, below).not_())
    return nu.List(nu.Collect(nu.Map(kept, lambda c: item(c, below))))


def _child_body(
    cell: nu.ObjectRef,
    run: nu.ObjectRef,
    env: nu.ObjectRef,
    key: nu.ObjectRef,
    version: nu.ObjectRef,
    ran: nu.ObjectRef,
) -> nu.Nu:
    """A child's ``cell_body``, over the values its placement ships."""
    return cell_body(cell, run=run, env=env, key=key, version=version, ran=ran)


def arm(place: Callable[..., nu.Nu], env: nu.Nu, below: nu.Nu) -> Callable[[nu.ObjectRef], nu.Nu]:
    """One child's isolated arm, over its ``(id, prog_version, restart token)`` item.

    Runs the child's ``cell_body`` where ``place`` puts it, with ``env``. A
    raise, or a process lost under it, ends that exec ``failed`` and nothing
    else. ``below`` is the running run's chain length (:func:`~.children.depth`).
    """

    def one(item: nu.ObjectRef) -> nu.Nu:
        entry = nu.Tuple(item)
        child, version, ran = entry[0], entry[1], entry[2]
        at = key(child, below)
        chain = Here.cell + nu.List.of(child)

        def lost(err: nu.Nu) -> nu.Nu:
            why = lost_text(err)
            settled = ops.execs.settle(
                Here.run, at, chain, version=version, ran=ran, exit=EXIT_FAILED, error=why
            )
            return report("supervise", child, why) >> atomic(settled)

        placed = place(
            _child_body, cell=chain, run=Here.run, env=env, key=at, version=version, ran=ran
        )
        return nu.TryCatch(placed, catch=lost)

    return one


def handed_env(env: nu.DictArg[str, object] | Unset) -> nu.Nu:
    """The env the children get: the plane's own (``Here.env``), ``env`` merged over it when given."""
    return Here.env if env is UNSET else Here.env.merge(env)


def supervise(
    place: Callable[..., nu.Nu] | None = None,
    *,
    env: nu.DictArg[str, object] | Unset = UNSET,
    items: Callable[[], nu.List] = listed,
    wake: Callable[[], nu.Nu] = membership,
) -> nu.Nu:
    """Keep one isolated arm per live child of the running plane, keyed by ``(id, prog_version, token)``.

    A new child starts, an edited prog restarts just that child, a restart
    request (``execs.restart``) restarts one child, a removed or moved
    child is cancelled, a stopped one ends and stays down. Each arm runs
    the child's ``cell_body`` where ``place`` puts it, isolated (:func:`arm`).

    Two levels, both level flows with no re-checks: ``items`` on ``wake``,
    by default the plane's children on its ``Children.modified_at``
    (:func:`~.children.membership`), and per child its key on its own
    ``prog_version`` and restart token (:func:`~.children.child_change`). So a child's edit wakes that child
    only, and an exec starting or ending wakes nothing here. Never returns:
    it ends only when the run is cancelled. Cost: a membership pass is
    O(children); a child's wake a few point reads.

    Args:
        place: Where a child runs (:mod:`.placements`). None runs each
            child here, as a task.
        env: Namespaces to override for the children, on top of the
            plane's own env (``Here.env``), which they inherit. Unset: the
            plane's own, as it is.
        items: The ids to keep an arm for, read on every wake: a read, built
            where the prog is built and run under ``Here``. Default: every
            live cell (:func:`~.children.listed`). A plane that runs only
            some of its cells (a window) passes its own.
        wake: The subscription that says ``items`` may have moved. Default:
            the plane's membership (:func:`~.children.membership`). An
            ``items`` reading more than the plane's entries needs a wake
            that fires on that too, or it goes stale.
    """
    placing = place or in_process

    def held(below: nu.ObjectRef) -> nu.Nu:
        each = arm(placing, handed_env(env), below)

        def child(c: nu.ObjectRef) -> nu.Nu:
            at = nu.Str(c)
            return nu.ReconcileLatest(
                atomic(item(at, below)), atomic(child_change(at, below)), each
            )

        return nu.ReconcileLatestEach(atomic(items()), atomic(wake()), child)

    return nu.let(held, below=atomic(depth()))
