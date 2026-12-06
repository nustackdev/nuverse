"""Number: a float any cell keeps, found within bounds.

What number input and slider cells keep, one item each.
"""

from __future__ import annotations

import nu
import nuspace
import nustd.kv
import nustd.ui
from nu.lang import NULL
from nu.lang.sentinels import UNSET, Unset
from nuspace.entity import NUMBER_INPUT, SearchField
from nuspace.specs import EntitySpec


__all__ = ["ENTITY", "Number", "Shown"]


def _shown(value: float) -> str:
    return f"{float(value):g}"


#: A number as a person writes it: ``42``, not ``42.0``.
Shown = nu.host(_shown, name="NumberShown")


class Number(nuspace.Entity, name="nuverse.Number"):
    """The number kind: the value, matched within bounds, drawn as a person writes it."""

    value = nustd.kv.FloatRef.slot()

    @classmethod
    def match(
        cls,
        item: Number,
        *,
        min: nu.FloatArg | Unset = UNSET,
        max: nu.FloatArg | Unset = UNSET,
    ) -> nu.Bool:
        """Whether the item's value is within ``min`` and ``max``, both included.

        Either bound left out is no bound. Asked nothing, every item holding a
        value. A value never set is nothing to find.
        """
        checks: list[nu.Nu] = [item.value.exists()]
        if min is not UNSET:
            checks.append(nu.Float(item.value) >= min)
        if max is not UNSET:
            checks.append(nu.Float(item.value) <= max)
        return nu.Bool(nu.And(*checks))

    @classmethod
    def search_fields(cls) -> list[SearchField]:
        """The bounds, both included."""
        return [SearchField("min", NUMBER_INPUT, "Min"), SearchField("max", NUMBER_INPUT, "Max")]

    @classmethod
    def repr(cls, item: Number) -> nu.Str:
        """The value as a person writes it, ``0`` before one is set."""
        return nu.Str(Shown(item.value.fallback(0.0)))

    @classmethod
    def render(cls, item: Number) -> nu.Nu:
        """The value as a stat, ``0`` before one is set."""
        return nustd.ui.StatRef("view").set_value(cls.repr(item))

    @classmethod
    def render_form(cls, item: Number = NULL) -> nu.Nu:
        """The value in a number input, ``0`` for a new one."""
        value = 0.0 if item is NULL else item.value.fallback(0.0)
        return nustd.ui.NumberInputRef("form").set(value)


#: The spec nuverse registers the kind with, as ``nuverse.Number``.
ENTITY = EntitySpec(Number, description="A number, found within bounds.")
