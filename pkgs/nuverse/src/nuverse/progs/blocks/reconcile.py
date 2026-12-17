"""The reconcile over a plane's children: :func:`supervise`, one isolated arm per live child.

:func:`arm` and :func:`item` are shared with :func:`~.dispatch.dispatch`, the one-shot fan-out.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
from nu.lang import UNSET, Unset
from nuspace import cell_body, ops
from nuspace.kernel import lost_text
from nuspace.kernel.here import Here, here_id
from nuspace.ops.brackets import atomic
from nuspace.shapes import EXIT_FAILED, Space
from nuspace.utils.policies import report
from nuspace.utils.watch import follow_children

from .children import Child, child_change, child_run, ensure, listed, stopped_out
from .placements import in_process


if TYPE_CHECKING:
    from collections.abc import Callable


__all__ = ["arm", "handed_env", "item", "items", "supervise"]


def item(child: nu.StrArg, run: nu.StrArg) -> nu.Nu:
    """One child's reconcile key, ``(id, Run, prog_version, restart token)``; None once it is stopped and over.

    ``run`` is the child's own Run (:func:`~.children.ensure`), fixed for
    the child's life under this plane's Run, so the key moves on the
    version and the token only.
    """
    token = Space.runs[run].token.fallback("")
    keyed = nu.Tuple.of(child, run, Space.nodes[child].prog_version.fallback(0), token)
    return nu.If(stopped_out(run), None, keyed)


def items() -> nu.List:
    """The live set's reconcile keys: :func:`item` per live child but the stopped, under the Runs they have."""

    def one(c: nu.ObjectRef) -> nu.Nu:
        return item(c, child_run(nu.Str(c)))

    kept = nu.Filter(listed(), lambda c: stopped_out(child_run(nu.Str(c))).not_())
    return nu.List(nu.Collect(nu.Map(kept, one)))


def _child_body(
    cell: nu.ObjectRef,
    run: nu.ObjectRef,
    env: nu.ObjectRef,
    version: nu.ObjectRef,
    ran: nu.ObjectRef,
) -> nu.Nu:
    """A child's ``cell_body``, over the values its placement ships."""
    return cell_body(cell, run=run, env=env, version=version, ran=ran)


def arm(place: Callable[..., nu.Nu], env: nu.Nu) -> Callable[[nu.ObjectRef], nu.Nu]:
    """One child's isolated arm, over its ``(id, Run, prog_version, restart token)`` item.

    Runs an attempt of the child's own Run (``cell_body``) where ``place``
    puts it, with ``env``. A raise, or a process lost under it, ends that
    attempt ``failed`` and nothing else.
    """

    def one(item: nu.ObjectRef) -> nu.Nu:
        entry = nu.Tuple(item)
        child, run, version, ran = entry[0], nu.Str(entry[1]), entry[2], entry[3]
        chain = Here.cell + nu.List.of(child)

        def lost(err: nu.Nu) -> nu.Nu:
            why = lost_text(err)
            settled = ops.run.settle(run, version=version, ran=ran, exit=EXIT_FAILED, error=why)
            return report("supervise", child, why) >> atomic(settled)

        placed = place(_child_body, cell=chain, run=run, env=env, version=version, ran=ran)
        return nu.TryCatch(placed, catch=lost)

    return one


def handed_env(env: nu.DictArg[str, object] | Unset) -> nu.Nu:
    """The env the children get: the plane's own (``Here.env``), ``env`` merged over it when given."""
    return Here.env if env is UNSET else Here.env.merge(env)


def supervise(
    place: Callable[..., nu.Nu] | None = None,
    *,
    env: nu.DictArg[str, object] | Unset = UNSET,
    items: Callable[[], nu.List] | Unset = UNSET,
    wake: Callable[[], nu.Nu] | Unset = UNSET,
) -> nu.Nu:
    """Keep one isolated arm per live child of the running plane, keyed by ``(id, prog_version, token)``.

    Each child's Run is ensured when the child is first followed
    (``nuspace.run.ensure_child``), so its key and wake name a fixed Run.
    A new child starts, an edited prog restarts just that child, a restart
    (``nuspace.run.restart`` on the child's Run) begins a new attempt of
    it, a removed or moved child is cancelled, a stopped one ends and
    stays down. Each arm runs an attempt of the child's Run where ``place``
    puts it, isolated (:func:`arm`).

    Two levels. Which children: by default every live cell, followed one
    child at a time (:func:`nuspace.utils.watch.follow_children`), so an
    add, a removal, a restore or a transfer starts or ends that child only,
    O(1) whatever the plane holds, and a rename or a move wakes nothing.
    Per child: its key on its own ``prog_version`` and restart token
    (:func:`~.children.child_change`), so a child's edit wakes that child
    only, and an attempt starting or ending wakes nothing here. Never returns:
    it ends only when the plane's attempt is cancelled.

    Args:
        place: Where a child runs (:mod:`.placements`). None runs each
            child here, as a task.
        env: Namespaces to override for the children, on top of the
            plane's own env (``Here.env``), which they inherit. Unset: the
            plane's own, as it is.
        items: A bounded set of ids to keep an arm for instead of every
            live cell (a window), read again on every ``wake``: a read,
            built where the prog is built and run under ``Here``. Given
            with ``wake``. O(ids) a wake.
        wake: The subscription that says ``items`` may have moved. Given
            with ``items``. An ``items`` reading more than one value needs
            a wake that fires on each, or it goes stale.

    Raises:
        TypeError: ``items`` or ``wake`` given without the other.
    """
    if (items is UNSET) != (wake is UNSET):
        msg = "supervise: give items and wake together, or neither"
        raise TypeError(msg)
    placing = place or in_process
    each = arm(placing, handed_env(env))

    def child(c: nu.ObjectRef) -> nu.Nu:
        at = nu.Str(c)
        run = nu.Str(Child.run)
        kept = nu.ReconcileLatest(atomic(item(at, run)), atomic(child_change(at, run)), each)
        return nu.let(Child, atomic(ensure(at, into=Child.run)) >> kept, run="")

    if items is UNSET:
        return follow_children(here_id(), child, exclude_planes=True)
    return nu.ReconcileLatestEach(atomic(items()), atomic(wake()), child)
