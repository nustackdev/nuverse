"""Plane progs: what a plane runs over its children. Every PlaneSpec names one.

- :mod:`.parallel`: every child at once. :mod:`~.parallel.once` runs each
  once and is over when all are, :mod:`~.parallel.serve` supervises them
  until the run is cancelled. Each by placement: ``async`` (tasks in the
  run's process) or ``multiproc`` (a carrier each).
- :mod:`.blocks`: the machinery they are built from (the reconcile over
  children, the one-shot fan-out, placements), to compose custom progs with.

Each named prog gives the nu term, ``prog()``, and the source a
plane stores, ``SOURCE``: a short shim whose first line names it, loaded by
the kernel where the run is hosted, its code shipped with this package.
"""

from __future__ import annotations

from .parallel import once, serve


__all__ = ["PROGS"]


#: The named progs' sources by name.
PROGS = {p.NAME: p.SOURCE for p in (once.async_, once.multiproc, serve.async_, serve.multiproc)}
