"""A named prog: its name, its nu term, and the source a plane stores."""

from __future__ import annotations

from typing import TYPE_CHECKING


if TYPE_CHECKING:
    from collections.abc import Callable

    import nu


__all__ = ["Named"]


class Named:
    """One named prog, eg ``parallel.serve.async``.

    Attributes:
        NAME: The name, also the source's first-line marker.
        SOURCE: The source a plane stores: a shim whose ``out`` is
            :meth:`prog`, loaded by the kernel where the run is hosted.
    """

    def __init__(self, name: str, module: str, attr: str, term: Callable[[], nu.Nu]) -> None:
        self.NAME = name
        self.SOURCE = f"# {name}\nfrom nuverse.progs.parallel import {module}\n\nout = {module}.{attr}.prog()\n"
        self._term = term

    def prog(self) -> nu.Nu:
        """The nu term, to compose a custom prog with."""
        return self._term()

    def __repr__(self) -> str:
        return f"Named({self.NAME!r})"
