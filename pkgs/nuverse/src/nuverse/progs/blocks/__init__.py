"""The machinery named progs are built from, over the running plane's children.

- :func:`supervise` (:mod:`.reconcile`): one isolated arm per live child,
  keyed by id, prog version and restart token, each through nuspace's
  ``cell_body``. Never returns.
- :func:`until_no_live_runs` (:mod:`.done`): returns once every live
  child is over.
- :func:`in_process`, :func:`own_process` (:mod:`.placements`): where a
  child runs.

The usual shape, every child supervised, the prog over once none is live::

    def out():
        return nu.Race(supervise(), until_no_live_runs())

Both read :class:`~nuspace.places.Here`: they run inside a plane's
``cell_body``, under its run. A child plane started here runs its own prog
in turn.
"""

from __future__ import annotations

from .done import until_no_live_runs
from .placements import in_process, own_process
from .reconcile import supervise


__all__ = ["in_process", "own_process", "supervise", "until_no_live_runs"]
