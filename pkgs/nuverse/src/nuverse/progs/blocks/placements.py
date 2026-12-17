"""Where a child runs: a placement has a pool teleport's shape, ``place(body, **args)``.

- :func:`in_process`: a task of the prog, in the plane's process.
- :func:`own_process`: a carrier of its own from the process's mp pool, recorded on the child's Run.

A placement gets the child's Run as ``run`` among its args; one that puts
the child on a carrier writes it there (``nuspace.run.start``). A pool
facade fits as it is::

    supervise(lambda body, **a: tasks.Pool(TAG).teleport(body, **a))
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
from nuspace import ops
from nuspace.ops.brackets import atomic
from nustd.pool.pools import mp


if TYPE_CHECKING:
    from collections.abc import Callable


__all__ = ["in_process", "own_process"]


def in_process(body: Callable[..., nu.Nu], **args: nu.Nu) -> nu.Nu:
    """Run ``body`` here, as a task of the prog: the default placement."""
    return nu.let(body, **args)


def own_process(body: Callable[..., nu.Nu], **args: nu.Nu) -> nu.Nu:
    """Run ``body`` on a carrier of its own from the process's mp pool, recorded, let go once it ends.

    The carrier is written on the child's Run (``nuspace.run.start``)
    before the body goes over. The pool a carrier opens holds the stores
    and a nested mp pool, so a plane run there can place its own children
    the same way.
    """
    pool = mp.Pool()

    def held(carrier: nu.ObjectRef) -> nu.Nu:
        placed = atomic(ops.run.start(args["run"], carrier=nu.Dict(carrier)))
        hosted = placed >> pool.teleport(body, carrier, **args)
        return nu.TryCatch(hosted, finally_=pool.stop(carrier))

    return nu.let(held, carrier=pool.launch())
