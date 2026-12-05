"""Plane progs: what a plane runs over its children. Every PlaneSpec names one.

- :mod:`.parallel`: every live child at once, :mod:`~.parallel.async_`
  (``parallel.async``, tasks in the run's process) or
  :mod:`~.parallel.multiproc` (``parallel.multiproc``, a carrier each).
- :mod:`.blocks`: the machinery they are built from (the reconcile over
  children, the done check, placements), to compose custom progs with.

Each named prog module gives the nu term, ``prog()``, and the source a
plane stores, ``SOURCE``: a short shim whose first line names it, loaded by
the kernel where the run is hosted, its code shipped with this package.
"""

from __future__ import annotations

from .parallel import async_, multiproc


__all__ = ["PROGS"]


#: The named progs' sources by name.
PROGS = {m.NAME: m.SOURCE for m in (async_, multiproc)}
