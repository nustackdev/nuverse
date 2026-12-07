"""``nuverse.system_planes.reactions``: reactions, each a cell on the reactions plane that runs a plane.

A reaction is known by its id, its cell's id. Its plane is kept twice, in
State: in its own cell state (:class:`~.shapes.Reaction`) and in the
plane's :attr:`~.shapes.Registry.by_plane`, so remove and clear are point
reads and nothing walks the reaction cells.

Each op writes both stores, Space (the cell) and State (where it is kept),
so it is a wrapper, not a core op: it brackets its own steps and runs them
in a row, one commit each, in an order that a crash in between leaves
harmless (a ``by_plane`` entry naming no live reaction, which :func:`clear`
drops). Call it bare, never inside ``nuspace.atomic``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
import nu.meta
from nu.lang import UNSET, Unset
from nuspace import Cell, ops
from nuspace.errors import Missing
from nuspace.ops.brackets import atomic
from nuspace.shapes import ROOT, Space
from nuspace.utils import keys_of
from nuspace.utils.checks import node_live
from nuspace.utils.tree import stamped

from .shapes import NAME, PATH, Reaction, registry


if TYPE_CHECKING:
    from collections.abc import Sequence


__all__ = ["add", "clear", "remove", "source"]


class _Added(nu.Shape):
    """The id a reaction's cell add hands back, for the State commit after it."""

    id = nu.ObjectRef.slot()


_HEAD = """\
import nu
import nustd.kv
import nuspace
from nuspace import Space, State
from nuspace.kernel.here import here_id
from nuverse.system_planes.reactions import react
"""


def _imports(imports: Sequence[str] | str) -> str:
    """Import lines as source, one per line."""
    lines = [imports] if isinstance(imports, str) else list(imports)
    return "".join(line.rstrip("\n") + "\n" for line in lines if line)


def source(
    change: nu.StrArg,
    plane: nu.StrArg,
    *,
    imports: Sequence[str] | str = (),
) -> nu.Str:
    """A reaction cell's prog: ``react(change, PLANE, REACTION)``. A str term.

    The composition lives in :func:`~.plane.react`, so stored progs name one
    public entry and stay valid when the code behind it moves. ``nu``,
    ``nustd``, ``nuspace``, ``Space`` and ``State`` are in scope for
    ``change``; ``imports`` adds more. ``REACTION`` is the cell's own id,
    read from its run (the id is minted by the add, after the prog is made).

    Args:
        change: Source of an expression yielding a subscription, eg
            ``'nuspace.Cell.from_id("chat").state(Inbox).messages.on_change()'``.
        plane: The plane it runs.
        imports: Import lines put after the standard ones.
    """
    head = _HEAD + _imports(imports)
    return (
        nu.Str(head + "\n#: The plane this reaction runs.\nPLANE = ")
        + nu.Repr(plane)
        + nu.Str("\n#: This reaction's id, what its runs are recorded by.\nREACTION = here_id()")
        + nu.Str("\n\n\ndef out():\n    return react(\n        ")
        + nu.Str(change)
        + nu.Str(",\n        PLANE,\n        REACTION,\n    )\n")
    )


def add(
    change: nu.StrArg,
    plane: nu.StrArg,
    *,
    imports: Sequence[str] | str = (),
    into: nu.Ref | Unset = UNSET,
) -> nu.Nu:
    """Run ``plane`` on every notification of ``change``: a new reaction cell. Additive.

    Adding the same change and plane twice gives two reactions. A caller
    that wants one keeps the id in its own state and adds only when it has
    none. The plane runs to completion (see :mod:`.plane`).

    In a row: the source loaded, as the kernel will load it, before
    anything is written; then Space, one commit: the target plane checked
    and the cell, at the end of the reactions plane (its id minted there);
    then State, one commit: the plane in the reaction's own cell state and
    the id in ``by_plane[plane]``; then ``into``. The live run of the
    reactions plane gives it a first run (its reconcile). A crash between
    the two commits leaves a reaction cell no ``by_plane`` lists. Cost:
    O(1), about 25 keys.

    Args:
        change: Source of an expression yielding a subscription. See
            :func:`source` for what is in scope.
        plane: The plane to run.
        imports: Import lines for names ``change`` uses, eg
            ``("from myapp.shapes import Inbox",)``.
        into: A ref set to the reaction's id.

    Raises:
        Missing: No plane with that id.
        Removed: It is removed.
        nu.meta.ConstructionError: The source does not load (a bad change, a
            bad import). Nothing is written.
    """
    src = source(change, plane, imports=imports)
    cell = node_live(plane, "plane") >> ops.cell.add(
        Cell.from_path(PATH).id, src, fabrics=[], id_into=_Added.id
    )

    def kept(reaction: nu.Str) -> nu.Nu:
        state = Cell.from_id(reaction).state(Reaction).plane.set(plane)
        return atomic(state >> registry().by_plane[plane].ids.set_item(reaction, True))

    steps = atomic(cell) >> kept(nu.Str(_Added.id))
    if into is not UNSET:
        steps = steps >> atomic(into.set(nu.Str(_Added.id)))
    # Loaded first and held only for that: source that does not load
    # raises here, before anything is written.
    return nu.let(lambda _: nu.let(_Added, steps, id=""), _=nu.MSource(src).construct())


def _known(reaction: nu.StrArg) -> nu.Bool:
    """Whether ``reaction`` is a live reaction: a cell on the reactions plane, not removed, with its plane kept."""
    names = Space.indexes.by_name[ROOT].ids
    plane = nu.Str(nu.If(names.exists(), names.get_item(NAME, ""), ""))
    on = Space.entries[plane].children.contains(reaction)
    kept = Cell.from_id(reaction).state(Reaction).plane.exists()
    live = nu.If(on, stamped(plane, reaction).not_(), False)
    return nu.Bool(nu.If(plane == "", False, live)).and_(kept)


def remove(reaction: nu.StrArg) -> nu.Nu:
    """Remove a reaction: its cell (the kernel interrupts its run), then its ``by_plane`` entry.

    Two commits in a row: Space, the reaction checked and its cell removed;
    then State, its id out of ``by_plane`` of the plane its own cell state
    names. A run of the plane it already asked for is left to finish.
    Cost: O(1), about 10 keys.

    Raises:
        Missing: No such reaction: no cell, one removed already, or one that
            is not a reaction (the park cell).
    """
    mine = Cell.from_id(reaction).state(Reaction).plane
    checked = nu.RaiseIf(_known(reaction).not_(), "no reaction ", reaction, exc_cls=Missing)
    dropped = nu.IfDo(
        mine.exists(), registry().by_plane[mine].ids.del_item(reaction, missing_ok=True)
    )
    return atomic(checked >> ops.cell.remove(Cell.from_id(reaction))) >> atomic(dropped)


def clear(plane: nu.StrArg) -> nu.Nu:
    """Remove every reaction that runs ``plane``. None is fine. Cost: O(its reactions).

    One read of ``by_plane[plane]``, then each listed reaction removed
    (:func:`remove`), or only dropped from the list when it is no live
    reaction (a crash between an add's or a remove's commits left it).

    Never raises for a plane with no reactions.
    """
    ids = registry().by_plane[plane].ids
    listed = keys_of(ids)

    def one(at_: nu.Nu) -> nu.Nu:
        reaction = nu.Str(at_)
        dropped = atomic(ids.del_item(reaction, missing_ok=True))
        return nu.IfDo(atomic(_known(reaction)), remove(reaction), dropped)

    return nu.ForEachDo(atomic(listed), one)
