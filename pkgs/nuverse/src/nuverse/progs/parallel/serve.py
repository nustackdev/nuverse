"""``parallel.serve``: every live child supervised until the run is cancelled; never over on its own.

Planes people work in through a pane, and service planes that gain cells
over time. A child added, edited, restarted, stopped or removed is
followed (:func:`~nuverse.progs.blocks.supervise`); a plane with no
children stays live, waiting for its first. Whoever started the run ends
it: nav when the pane closes, a stop or interrupt.

- :data:`async_`, ``parallel.serve.async``: each child an async task in the run's process.
- :data:`multiproc`, ``parallel.serve.multiproc``: each child on a carrier of its own.
"""

from __future__ import annotations

from nuverse.progs.blocks import own_process, supervise

from .named import Named


__all__ = ["async_", "multiproc"]


async_ = Named("parallel.serve.async", "serve", "async_", supervise)

multiproc = Named("parallel.serve.multiproc", "serve", "multiproc", lambda: supervise(own_process))
