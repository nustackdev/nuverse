"""Rules the prog tests bind. A module of its own so a carrier can import it.

A rule crosses into every carrier inside its context, so pickle has to find
its class by module name there. ``tests/_lib`` is on ``sys.path`` (pytest's
``pythonpath``), and spawned carriers inherit it. A port of the ``Tagged``
rule nuspace's kernel tests bind.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu


if TYPE_CHECKING:
    from collections.abc import Mapping


class Tag(nu.Shape):
    """What :class:`Tagged` holds in a frame around a program, for the program to read."""

    value = nu.StrRef.slot()


class Tagged:
    """Reads its namespace, ``env["tag"]``: the program in a :class:`Tag` frame holding it. None: no wrap."""

    def __call__(self, term: nu.Nu, cell: object, env: Mapping[str, object]) -> nu.Nu:
        if "tag" not in env:
            return term
        return nu.let(Tag, term, value=str(env["tag"]))
