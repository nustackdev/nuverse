"""``parallel.multiproc``: every child at once, each on a carrier of its own.

Jobs that block. :func:`prog` is the nu term, to compose a custom prog
with; :data:`SOURCE` is the shim a plane stores.
"""

from __future__ import annotations

import nu
from nuverse.progs.blocks import own_process, supervise, until_no_live_runs


__all__ = ["NAME", "SOURCE", "prog"]


#: The name, also the source's first-line marker.
NAME = "parallel.multiproc"


def prog() -> nu.Nu:
    """Every live child supervised on a carrier of its own, over once none is live."""
    return nu.Race(supervise(own_process), until_no_live_runs())


#: The source a plane stores: the shim naming :func:`prog`.
SOURCE = f"""\
# {NAME}
from nuverse.progs.parallel import multiproc

out = multiproc.prog()
"""
