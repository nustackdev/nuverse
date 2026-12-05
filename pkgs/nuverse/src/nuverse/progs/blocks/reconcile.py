"""The reconcile over a plane's children: :func:`supervise`, one isolated arm per live child."""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
from nuspace import cell_body, ops
from nuspace.kernel import lost_text
from nuspace.ops.brackets import atomic
from nuspace.places import Here
from nuspace.shapes import EXIT_FAILED, Space
from nuspace.utils.policies import report

from .children import RECHECK, changes, depth, key, listed, stopped_out
from .placements import in_process


if TYPE_CHECKING:
    from collections.abc import Callable, Mapping


__all__ = ["supervise"]


def _items(below: nu.Nu) -> nu.List:
    """The live set's reconcile keys: ``(id, prog_version, restart token)`` per live child but the stopped."""

    def item(child: nu.ObjectRef) -> nu.Tuple:
        token = Space.execs[Here.run].cells[key(child, below)].token.fallback("")
        return nu.Tuple.of(child, Space.nodes[child].prog_version.fallback(0), token)

    kept = nu.Filter(listed(), lambda c: stopped_out(c, below).not_())
    return nu.List(nu.Collect(nu.Map(kept, item)))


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


def supervise(
    place: Callable[..., nu.Nu] | None = None,
    *,
    env: Mapping[str, object] | nu.Nu | None = None,
) -> nu.Nu:
    """Keep one isolated arm per live child of the running plane, keyed by ``(id, prog_version, token)``.

    A new child starts, an edited prog restarts just that child, a restart
    request (``execs.restart``) restarts one child, a removed or moved
    child is cancelled, a stopped one ends and stays down. Each arm runs
    the child's ``cell_body`` where ``place`` puts it, isolated: a raise,
    or a process lost under it, ends that exec ``failed`` and nothing else.

    Never returns: race it with :func:`~.done.until_no_live_runs`. Level,
    with the standard re-checks: a missed notification is a late start,
    never a lost one. Cost per pass: O(children), a few point reads each.

    Args:
        place: Where a child runs (:mod:`.placements`). None runs each
            child here, as a task.
        env: Namespaces to override for the children, on top of the
            plane's own env (``Here.env``), which they inherit. None: the
            plane's own, as it is.
    """
    placing = place or in_process
    handed = Here.env if env is None else Here.env.merge(env)

    def held(below: nu.ObjectRef) -> nu.Nu:
        def arm(item: nu.ObjectRef) -> nu.Nu:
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

            placed = placing(
                _child_body, cell=chain, run=Here.run, env=handed, key=at, version=version, ran=ran
            )
            return nu.TryCatch(placed, catch=lost)

        return nu.ReconcileLatestEach(atomic(_items(below)), changes(), arm, **RECHECK)

    return nu.let(held, below=atomic(depth()))
