"""Progs that run a plane's children in parallel, by lifetime and placement.

- :mod:`.once`: each child once, over when all are (``parallel.once.async``,
  ``parallel.once.multiproc``).
- :mod:`.serve`: the children supervised until the run is cancelled
  (``parallel.serve.async``, ``parallel.serve.multiproc``).

``async`` runs each child as a task in the run's process, ``multiproc``
each on a carrier of its own. Each is a :class:`~.named.Named`: ``NAME``,
``prog()`` and ``SOURCE``, eg ``parallel.serve.async_.SOURCE``.
"""

from __future__ import annotations

from . import once, serve


__all__ = ["once", "serve"]
