"""``parallel.serve``: every live child supervised until the run is cancelled; never over on its own.

Planes people work in through a slot, and service planes that gain cells
over time. A child added, edited, restarted, stopped or removed is
followed (:func:`~nuverse.progs.blocks.supervise`); a plane with no
children stays live, waiting for its first. Whoever started the run ends
it: nav when the slot closes, a stop or interrupt.

Both build :class:`~nuverse.plane.DocPlane`: on a tab the plane draws
itself as a document, headless it is ``supervise`` alone. So every plane
stored with these sources keeps working as a PlaneRef plane.

- :data:`async_`, ``parallel.serve.async``: each child an async task in the run's process.
- :data:`multiproc`, ``parallel.serve.multiproc``: each child on a carrier of its own.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from nuverse.progs.blocks import in_process, own_process

from .named import Named


if TYPE_CHECKING:
    from collections.abc import Callable

    import nu


__all__ = ["async_", "multiproc"]


def _doc(place: Callable[..., nu.Nu]) -> nu.Nu:
    """:class:`~nuverse.plane.DocPlane`'s prog, its cells placed by ``place``."""
    # Imported here: nuverse.plane is built from this package's blocks.
    from nuverse.plane import DocPlane, executors

    return DocPlane.build(executor=executors.supervise(place))


async_ = Named("parallel.serve.async", "serve", "async_", lambda: _doc(in_process))

multiproc = Named("parallel.serve.multiproc", "serve", "multiproc", lambda: _doc(own_process))
