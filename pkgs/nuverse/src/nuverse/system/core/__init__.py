"""The core progs: what a plane runs over its children. Every PlaneSpec names one.

- :data:`INPROC_ASYNC`, ``core.inproc-async``: one process, every cell an
  async task in it. Web planes, the empty plane, most demos.
- :data:`MP`, ``core.mp``: every cell in its own process. Jobs that block.

Placeholders for now: each is a prog that does nothing, marked with the core
prog it stands for, so a spec already names the one it runs on and a test
can tell them apart. The real progs (a pool per placement, ``reconcile_each``
over live children, ``until_no_live_runs``) replace these two values, here
and nowhere else.
"""

from __future__ import annotations


__all__ = ["INPROC_ASYNC", "MP"]


def _placeholder(name: str) -> str:
    """A prog that does nothing, its first line naming the core prog it stands for."""
    return f"# {name}\ndef out():\n    return nu.Noop()\n"


#: ``core.inproc-async``: one process with every cell as an async task.
INPROC_ASYNC = _placeholder("core.inproc-async")

#: ``core.mp``: every cell in its own process.
MP = _placeholder("core.mp")
