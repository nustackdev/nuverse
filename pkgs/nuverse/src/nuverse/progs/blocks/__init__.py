"""The machinery named progs are built from, over the running plane's children.

- :func:`supervise` (:mod:`.reconcile`): one isolated arm per live child,
  keyed by id, prog version and restart token, each through nuspace's
  ``cell_body``. Follows adds, edits, restarts, stops and removes. Never
  returns: it ends when the run is cancelled.
- :func:`dispatch` (:mod:`.dispatch`): each live child once, the same
  isolated arm, no reconcile. Returns once every child has.
- :func:`in_process`, :func:`own_process` (:mod:`.placements`): where a
  child runs.

The two shapes a prog takes::

    def out():
        return supervise()  # serve: until the run is cancelled

    def out():
        return dispatch()  # once: over when every child is

Both read :class:`~nuspace.kernel.here.Here`: they run inside a plane's
``cell_body``, under its run. A child plane started here runs its own prog
in turn.
"""

from __future__ import annotations

from .dispatch import dispatch
from .placements import in_process, own_process
from .reconcile import supervise


__all__ = ["dispatch", "in_process", "own_process", "supervise"]
