"""Selector entries the prog tests bind. A module of its own so a carrier can import it.

The selector map crosses into every carrier inside its context. cloudpickle
pickles an importable class by reference, so a carrier imports it here.
``tests/_lib`` is on ``sys.path`` (pytest's ``pythonpath``), and spawned
carriers inherit it. A port of the ``Tagged`` entry nuspace's kernel tests
bind.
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
    """An entry reading its namespace, ``env["tag"]``: the program in a :class:`Tag` frame holding it. None: no transform."""

    def __call__(self, cell: object, env: Mapping[str, object]) -> tuple[nu.Transform, ...]:
        if "tag" not in env:
            return ()
        value = str(env["tag"])
        return (lambda term: nu.let(Tag, term, value=value),)
