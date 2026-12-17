"""Headless jobs as the demos make and steer them: a plane the web never shows, its cells, the supervisor.

A demo's background work is a job: a plane on a nuverse prog and no web row,
its cells a few lines of Nu each, kept up or scheduled by the supervisor.
Cells make and steer them, so every helper here brackets itself: run it on
its own, in a flow, or under ``nuspace.bracketed`` (a bracket already in a
term is kept, never doubled).

- :func:`make`: the plane and its cells, each named, in one commit;
  :func:`cell_of` finds one back by its name. :func:`kept` makes a plane
  only while a store slot holds no id, then keeps its id there.
- :func:`supervise`: under the supervisor, or its policy changed; brought up
  when it is down. :func:`unsupervise`: off it, its run stopped.
  :func:`restart`: a new attempt of its run, in place.
- :func:`live`: whether it has a live run.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import nu
import nuspace
from nu.lang import UNSET, Unset
from nuspace import Space
from nuspace.ops import node
from nuverse.progs import parallel
from nuverse.system_planes import supervisor


if TYPE_CHECKING:
    from collections.abc import Callable, Sequence


__all__ = ["cell_of", "kept", "live", "make", "restart", "supervise", "unsupervise"]


class _Made(nu.Shape):
    """What :func:`make`'s add hands back: the plane's id."""

    id = nu.ObjectRef.slot()


class _Kept(nu.Shape):
    """What :func:`kept`'s make hands back: the id to keep."""

    id = nu.ObjectRef.slot()


def make(
    *,
    parent: nu.StrArg,
    name: nu.StrArg,
    spec: str,
    cells: Sequence[tuple[str, nu.StrArg]],
    prog: str = parallel.once.multiproc.SOURCE,
    meta: nu.DictArg[str, Any] | Unset = UNSET,
    id_into: nu.Ref | Unset = UNSET,
) -> nu.Nu:
    """A headless plane under ``parent`` with its cells, each named: one commit on Space.

    The plane and its cells go in one commit, so a cell or a page finds a
    job's cell by its name with one read (:func:`cell_of`). The plane takes
    ``name`` when it is free in ``parent``, else its id.

    A job draws nothing, so its fabrics are none, given rather than worked
    out: nothing is built inside the commit.

    Args:
        parent: The plane it hangs under.
        name: Its name in ``parent``, when free.
        spec: What it records as ``spec``, what the demo calls this kind of job.
        cells: ``(name, source)`` per cell, in order. Names are unique per job.
        prog: Its program over its cells: ``parallel.once.multiproc`` for a job in its own
            process (:mod:`nuverse.progs`).
        meta: Its free dict.
        id_into: A ref set to the plane's id once made.

    Raises:
        Missing: No ``parent``.
    """
    names = [cname for cname, _ in cells]
    if len(set(names)) != len(names):
        msg = f"headless.make: cell names repeat in {names}"
        raise ValueError(msg)
    pid = nu.Str(_Made.id)
    made = nuspace.plane.add(
        parent,
        prog,
        spec=spec,
        name=node.free_name(parent, name),
        meta=meta,
        id_into=_Made.id,
        skip_validation=True,
    )
    added = [
        nuspace.cell.add(pid, src, name=cname, classes=[], fabrics=[], skip_validation=True)
        for cname, src in cells
    ]
    # A ref in a store is its own commit; atomic passes a ref in memory through.
    handed = [] if id_into is UNSET else [nuspace.atomic(id_into.set(pid))]
    return nu.let(_Made, nu.Sequential(nuspace.atomic(nu.Sequential(made, *added)), *handed), id="")


def kept(held: nu.Ref, make: Callable[[nu.Ref], nu.Nu]) -> nu.Nu:
    """``make(id_into)`` while ``held`` names no node, then the id it made kept in ``held``.

    ``held`` is a demo's store slot for the id: read in one commit, set in
    another after the make. ``make`` hands its id to the ref in memory it is
    given. One already held, removed or not, is left alone.
    """
    made = make(_Kept.id) >> nuspace.atomic(held.set(nu.Str(_Kept.id)))
    fresh = nu.let(_Kept, made, id="")
    return nu.IfDo(nu.Bool(nuspace.atomic(held.exists())).not_(), fresh)


def cell_of(plane: nu.StrArg, name: nu.StrArg) -> nu.Str:
    """The id of job ``plane``'s cell named ``name`` (:func:`make`), NULL for none. A Space read, bare."""
    return nu.Str(Space.indexes.by_name[plane].ids[name])


def supervise(
    plane: nu.StrArg, policy: nu.StrArg = supervisor.ON_FAILURE, delay: nu.FloatArg | Unset = UNSET
) -> nu.Nu:
    """Make sure ``plane`` is under the supervisor with ``policy``: one supervised already takes it. One commit.

    A plane its supervisor run left down is brought up again.

    Raises:
        Missing: No plane with that id.
        Removed: It is removed.
    """
    return nuspace.atomic(supervisor.supervise(plane, policy=policy, delay=delay, exists_ok=True))


def _run(plane: nu.StrArg) -> nu.Str:
    """The run the supervisor last asked for of ``plane``, ``""`` for none. A State read."""
    return nu.Str(supervisor.supervised()[plane].run.fallback(""))


def unsupervise(plane: nu.StrArg) -> nu.Nu:
    """Take ``plane`` off the supervisor and stop the run it started, if it is live. Two commits.

    A plane not supervised is fine. Its run is asked to stop (interrupted,
    killed after the grace); nothing waits for it to end.
    """

    def off(run: nu.ObjectRef) -> nu.Nu:
        r = nu.Str(run)
        stop = nuspace.atomic(nuspace.run.stop(r))
        return nuspace.atomic(supervisor.unsupervise(plane, missing_ok=True)) >> nu.IfDo(
            r != "", stop
        )

    return nu.let(off, run=nuspace.atomic(_run(plane)))


def restart(
    plane: nu.StrArg, policy: nu.StrArg = supervisor.ON_FAILURE, delay: nu.FloatArg | Unset = UNSET
) -> nu.Nu:
    """A new attempt of ``plane``'s supervisor run, in place, then supervised with ``policy``. Two commits.

    The kernel cancels the attempt where it stands and begins a new one on
    the same run, its prog read as it is now: no new record. With no
    supervisor run yet, supervising it asks for one.
    """

    def again(run: nu.ObjectRef) -> nu.Nu:
        r = nu.Str(run)
        known = Space.runs.contains(r)
        restarted = nuspace.atomic(nu.IfDo(known, nuspace.run.restart(r)))
        return nu.IfDo(r != "", restarted) >> supervise(plane, policy, delay)

    return nu.let(again, run=nuspace.atomic(_run(plane)))


def live(plane: nu.StrArg) -> nu.Bool:
    """Whether ``plane`` has a live run, False when there is no such plane. A Space read, bare."""
    known = nuspace.cell.exists(nuspace.Cell.from_id(plane), removed=True)
    return nu.Bool(nu.If(known, nuspace.run.any_live(plane), False))
