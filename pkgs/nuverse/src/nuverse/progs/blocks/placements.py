"""Where a child runs: a placement has a pool teleport's shape, ``place(body, **args)``.

- :func:`in_process`: a task of the prog, in the run's process.
- :func:`own_process`: a carrier of its own from the process's mp pool.

A pool facade fits as it is::

    supervise(lambda body, **a: tasks.Pool(TAG).teleport(body, **a))
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
from nustd.pool.pools import mp


if TYPE_CHECKING:
    from collections.abc import Callable


__all__ = ["in_process", "own_process"]


def in_process(body: Callable[..., nu.Nu], **args: nu.Nu) -> nu.Nu:
    """Run ``body`` here, as a task of the prog: the default placement."""
    return nu.let(body, **args)


def own_process(body: Callable[..., nu.Nu], **args: nu.Nu) -> nu.Nu:
    """Run ``body`` on a carrier of its own from the process's mp pool, let go once it ends.

    The pool a carrier opens holds the stores and a nested mp pool, so a
    plane run there can place its own children the same way.
    """
    pool = mp.Pool()

    def held(carrier: nu.ObjectRef) -> nu.Nu:
        return nu.TryCatch(pool.teleport(body, carrier, **args), finally_=pool.stop(carrier))

    return nu.let(held, carrier=pool.launch())
