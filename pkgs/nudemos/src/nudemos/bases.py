"""Where a demo plane finds the base plane it belongs to: an id in its own plane state, checked when read.

A demo a space may hold more than once (movies, knowledge, design, memes)
keeps its store in its base plane's state. Each plane it makes under the
base records the base's id in its own plane state (:class:`Belongs`), in
the commit that keeps the new plane's id. The base itself records nothing:
a plane made from the demo's own spec is a base.

:func:`base_of` reads it and refuses what is not there, never falling back
to another plane: a plane with no record raises ``Missing``, a base removed
since raises ``Removed``.

A demo a space holds once (data, research, ops) finds its root as the
newest plane made from its spec (:func:`newest`), wherever the asking cell
sits, and keeps it once through its spec's install (:func:`once`).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import nu
import nuspace
import nustd.kv
from nu.lang import UNSET, Unset
from nuspace import Space
from nuspace.errors import Exists, Missing, Removed
from nuspace.specs import PlaneSpec, registered_name


if TYPE_CHECKING:
    from collections.abc import Callable


__all__ = ["Belongs", "Once", "base_of", "belongs", "newest", "once", "recorded"]


class Belongs(nu.Shape):
    """A plane's, in its plane state: the base plane it was made under."""

    base = nustd.kv.StrRef.slot()


def newest(spec: str) -> nu.Str:
    """The newest plane made from the spec registered as ``spec`` (``nudemos.data``), NULL for none.

    What a demo a space holds once finds its root by, wherever the asking
    cell sits: one seek in ``Space.indexes.by_spec``, renames and moves
    included. A bare Space read.
    """
    return nu.Str(Space.indexes.by_spec[spec].ids.last(default=nu.NullForm()))


def _held(spec: str) -> nu.Bool:
    """Whether the space holds a live plane made from ``spec``: its newest one, not removed. A bare read."""
    last = newest(spec)
    return nu.Bool(nu.If(nu.IsNull(last), False, nuspace.cell.exists(nuspace.Cell.from_id(last))))


@dataclass(frozen=True)
class Once:
    """The install of a demo a space holds once, from :func:`once`. Plain data, called as an install."""

    spec: str
    inner: Callable[..., nu.Nu]

    def __call__(
        self,
        found: PlaneSpec,
        *,
        parent: nu.StrArg | Unset = UNSET,
        name: nu.StrArg | Unset = UNSET,
        id_into: nu.Ref | Unset = UNSET,
        name_into: nu.Ref | Unset = UNSET,
        **anchor: nu.StrArg,
    ) -> nu.Nu:
        """``inner``, while the space holds none: skipped when seeding, refused when placed.

        An anchor (``before`` or ``after`` a sibling) is handed on to ``inner`` as given.
        """
        held = nuspace.atomic(_held(self.spec))
        made = self.inner(
            found, parent=parent, name=name, id_into=id_into, name_into=name_into, **anchor
        )
        if parent is UNSET:
            return nu.IfDo(nu.Bool(held).not_(), made)
        taken = nu.Reject(
            held, "the space holds a ", found.label, " already: one per space", exc_cls=Exists
        )
        return taken >> made


def once(spec: str, inner: Callable[..., nu.Nu]) -> Once:
    """The install of a demo a space holds once: ``inner`` run only while the space has none.

    For ``PlaneSpec(install=once("nudemos.data", installs.plane(...)))``,
    called as a spec's install is (``install(spec, parent=, name=, id_into=, name_into=)``).
    Seeding (no placement) runs ``inner`` with no placement too, and does
    nothing when the space holds one already: safe to run again. The web's
    ``+`` (a placement) runs it where asked, and is refused while the space
    holds one. One removed does not count: a new one can be made.

    Args:
        spec: The name the spec registers under, the same :func:`newest` reads.
        inner: The install that makes the plane (eg :func:`nuverse.installs.plane`).
    """
    return Once(spec, inner)


def belongs(plane: nu.StrArg, base: nu.StrArg) -> nu.Nu:
    """``plane`` recorded as one of ``base``'s. A bare State write: the caller brackets it."""
    return nuspace.Cell.from_id(plane).state(Belongs).base.set(base)


def recorded(plane: nu.StrArg) -> nu.Str:
    """The base ``plane`` recorded (:func:`belongs`). A bare read, a few point reads.

    Raises:
        Missing: ``plane`` recorded none.
        Removed: The base it recorded is removed.
    """
    p = nu.Str(plane)
    held = nuspace.Cell.from_id(p).state(Belongs).base
    known = nu.Require(held.exists(), held, "plane " + p + " belongs to no base", exc_cls=Missing)

    # Read once into a frame: ``exists`` reads a missing node as False, so the check runs first.
    def there(base: nu.ObjectRef) -> nu.Nu:
        live = nuspace.cell.exists(nuspace.Cell.from_id(nu.Str(base)))
        why = "the base of plane " + p + " is removed"
        return nu.Require(live, base, why, exc_cls=Removed)

    return nu.Str(nu.let(there, base=known))


def base_of(plane: nu.StrArg, spec: PlaneSpec) -> nu.Str:
    """The base ``plane`` belongs to: ``plane`` itself when made from ``spec``, else the one it recorded.

    A bare read over Space and State, a few point reads: the caller brackets it.

    Raises:
        Missing: ``plane`` is no base and recorded none.
        Removed: The base it recorded is removed.
    """
    p = nu.Str(plane)
    itself = Space.nodes[p].spec.fallback("") == registered_name(spec)
    return nu.Str(nu.If(itself, p, recorded(p)))
