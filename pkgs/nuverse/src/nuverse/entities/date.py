"""Date: a day any cell keeps, found within bounds.

What date picker cells keep, one item each.
"""

from __future__ import annotations

import nu
import nuspace
import nustd.datetime.kv
import nustd.ui
from nu.lang import NULL
from nu.lang.sentinels import UNSET, Unset
from nuspace.entity import TEXT_INPUT, SearchField
from nuspace.specs import EntitySpec


__all__ = ["ENTITY", "Date", "iso"]


class Date(nuspace.Entity, name="nuverse.Date"):
    """The date kind: the day, stored ISO ``YYYY-MM-DD``, matched within bounds, drawn ISO."""

    value = nustd.datetime.kv.DateRef.slot()

    @classmethod
    def match(
        cls,
        item: Date,
        *,
        min: nu.StrArg | Unset = UNSET,
        max: nu.StrArg | Unset = UNSET,
    ) -> nu.Bool:
        """Whether the item's date is within ``min`` and ``max``, ISO dates, both included.

        ISO dates sort as they fall, so the bounds compare as strings. Either
        left out is no bound. Asked nothing, every item holding a date. A
        date never set is nothing to find.
        """
        checks: list[nu.Nu] = [item.value.exists()]
        if min is not UNSET:
            checks.append(iso(item) >= nu.Str(min).strip())
        if max is not UNSET:
            checks.append(iso(item) <= nu.Str(max).strip())
        return nu.Bool(nu.And(*checks))

    @classmethod
    def search_fields(cls) -> list[SearchField]:
        """The bounds, ISO dates, both included."""
        return [SearchField("min", TEXT_INPUT, "Min"), SearchField("max", TEXT_INPUT, "Max")]

    @classmethod
    def repr(cls, item: Date) -> nu.Str:
        """The date, ISO, ``""`` before one is set."""
        return iso(item)

    @classmethod
    def render(cls, item: Date) -> nu.Nu:
        """The date, ISO."""
        return nustd.ui.TextRef("view").set(iso(item))

    @classmethod
    def render_form(cls, item: Date = NULL) -> nu.Nu:
        """The date on a date picker, none for a new one."""
        return nustd.ui.DatePickerRef("form").set("" if item is NULL else iso(item))


def iso(item: Date) -> nu.Str:
    """The item's date as ISO ``YYYY-MM-DD``, ``""`` before one is set."""
    return nu.Str(nu.If(item.value.exists(), nu.ToStr(item.value), ""))


#: The spec nuverse registers the kind with, as ``nuverse.Date``.
ENTITY = EntitySpec(Date, description="A day, found within bounds.")
