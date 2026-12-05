"""Progs that run every live child at once, by placement.

- :mod:`.async_`, ``parallel.async``: each child an async task in the run's process.
- :mod:`.multiproc`, ``parallel.multiproc``: each child on a carrier of its own.
"""

from __future__ import annotations

from . import async_, multiproc


__all__ = ["async_", "multiproc"]
