"""Flag: an on or off any cell keeps, found by which.

What switch and checkbox cells keep, one item each.
"""

from __future__ import annotations

import nu
import nuspace
import nustd.kv
import nustd.ui
from nu.lang import NULL
from nu.lang.sentinels import UNSET, Unset
from nuspace.entity import SWITCH_INPUT, SearchField
from nuspace.specs import EntitySpec


__all__ = ["ENTITY", "Flag"]


class Flag(nuspace.Entity, name="nuverse.Flag"):
    """The flag kind: whether it is on, matched by on or off, drawn as a badge."""

    value = nustd.kv.BoolRef.slot()

    @classmethod
    def match(cls, item: Flag, *, on: nu.BoolArg | Unset = UNSET) -> nu.Bool:
        """Whether the item is ``on``, or off for ``on=False``.

        Asked nothing, every item holding a value. A value never set is
        nothing to find.
        """
        held = item.value.exists()
        if on is UNSET:
            return nu.Bool(held)
        return nu.Bool(nu.And(held, nu.Bool(item.value) == on))

    @classmethod
    def search_fields(cls) -> list[SearchField]:
        """Whether it is on."""
        return [SearchField("on", SWITCH_INPUT, "On")]

    @classmethod
    def repr(cls, item: Flag) -> nu.Str:
        """``on`` or ``off``, off before one is set."""
        return nu.Str(nu.If(item.value.fallback(False), "on", "off"))

    @classmethod
    def render(cls, item: Flag) -> nu.Nu:
        """``on`` or ``off``, as a badge. Off before one is set."""
        return _badge(nustd.ui.BadgeRef("view"), item)

    @classmethod
    def render_hit(cls, item: Flag) -> nu.Nu:
        """``on`` or ``off``, as a badge."""
        return _badge(nustd.ui.BadgeRef("hit"), item)

    @classmethod
    def render_form(cls, item: Flag = NULL) -> nu.Nu:
        """The value on a switch, off for a new one."""
        on = False if item is NULL else item.value.fallback(False)
        return nustd.ui.SwitchRef("form").set(on)


def _badge(at: nustd.ui.BadgeRef, item: Flag) -> nu.Nu:
    """The item on ``at``: ``on`` and ok, ``off`` and neutral."""
    variant = nu.If(item.value.fallback(False), "ok", "neutral")
    return at.set(Flag.repr(item), variant=variant)


#: The spec nuverse registers the kind with, as ``nuverse.Flag``.
ENTITY = EntitySpec(Flag, description="An on or off.")
