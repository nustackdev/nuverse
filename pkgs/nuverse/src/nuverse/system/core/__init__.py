"""The core progs: what a plane runs over its children. Every PlaneSpec names one.

- :data:`INPROC_ASYNC`, ``core.inproc-async``: one process, every cell an
  async task in it. Web planes, the empty plane, most demos.
- :data:`MP`, ``core.mp``: every cell in its own process. Jobs that block.

Each is a real nu prog written with nuspace's public blocks: ``supervise``
(a reconcile over the plane's live children, keyed by id, prog version and
restart token, each child through ``cell_body``), raced with
``until_no_live_runs`` (the end, once every live child is over). Only the
placement differs: in the run's process (the default) or on a carrier of
its own (``nuspace.kernel.own_process``). What runs, how and how deep is the
prog's business: a child plane started here runs its own prog in turn.

They are source strings: a plane stores its prog, and the kernel loads it
where the run is hosted.
"""

from __future__ import annotations


__all__ = ["INPROC_ASYNC", "MP", "PROGS"]


#: ``core.inproc-async``: one process with every cell as an async task.
INPROC_ASYNC = """\
# core.inproc-async
import nu
import nuspace


def out():
    return nu.Race(nuspace.supervise(), nuspace.until_no_live_runs())
"""

#: ``core.mp``: every cell in its own process.
MP = """\
# core.mp
import nu
import nuspace
from nuspace.kernel import own_process


def out():
    return nu.Race(nuspace.supervise(own_process), nuspace.until_no_live_runs())
"""

#: The core progs by name.
PROGS = {"core.inproc-async": INPROC_ASYNC, "core.mp": MP}
