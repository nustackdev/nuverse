"""``parallel.once``: each child of the plane run once, at once; the run is over when every one is.

Planes meant to finish: jobs, headless runs, search runs, the system
passes that run to completion. The children are read at start, no
reconcile: a child added or edited mid run waits for the next run.

- :data:`async_`, ``parallel.once.async``: each child an async task in the run's process.
- :data:`multiproc`, ``parallel.once.multiproc``: each child on a carrier of its own.
"""

from __future__ import annotations

import nu
from nuverse.progs.blocks import dispatch, own_process

from .named import Named


__all__ = ["async_", "multiproc"]


async_ = Named("parallel.once.async", "once", "async_", lambda: nu.tree.strip_forms(dispatch()))

multiproc = Named(
    "parallel.once.multiproc",
    "once",
    "multiproc",
    lambda: nu.tree.strip_forms(dispatch(own_process)),
)
