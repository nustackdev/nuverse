"""``parallel.async``: every child at once, each an async task in the run's one process.

Web planes, the empty plane, most demos. :func:`prog` is the nu term, to
compose a custom prog with; :data:`SOURCE` is the shim a plane stores.
"""

from __future__ import annotations

import nu
from nuverse.progs.blocks import supervise, until_no_live_runs


__all__ = ["NAME", "SOURCE", "prog"]


#: The name, also the source's first-line marker.
NAME = "parallel.async"


def prog() -> nu.Nu:
    """Every live child supervised in this process, over once none is live."""
    return nu.Race(supervise(), until_no_live_runs())


#: The source a plane stores: the shim naming :func:`prog`.
SOURCE = f"""\
# {NAME}
from nuverse.progs.parallel import async_

out = async_.prog()
"""
