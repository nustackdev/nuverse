"""The categories a plane's mixins come in, and what tells a run on a tab from a headless one.

A mixin says what the plane's UI can do: its switches, the interactions
it hears, the State it keeps. It never runs or schedules children; that
is the executor's (:mod:`.executors`). Each category declares itself on
first paint once (:meth:`Category.enable`), whatever subcategories of it
the line holds; each subcategory brings its own reactions.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

import nu
from nuspace.kernel.here import Here


if TYPE_CHECKING:
    from nuspace.web.refs.plane import PlaneRef


__all__ = ["Category", "Mixin", "on_tab"]


def on_tab() -> nu.Bool:
    """Whether the running plane runs in a slot of a tab: its env names ``web``, as nav's runs do."""
    return nu.Bool(nu.Dict(Here.env).contains("web"))


class Mixin:
    """A subcategory of one category: ``List``, ``Add``, ``Scroll`` and the rest."""

    @classmethod
    def reactions(cls, ref: PlaneRef) -> list[nu.Nu]:
        """Its handlers and painters, each run on its own beside the executor."""
        return []

    @classmethod
    def around(cls, prog: nu.Nu, *, tab: bool) -> nu.Nu:
        """Wraps the prog (on a tab the executor and the UI part, headless the executor). List binds its Window store here."""
        return prog


class Category(Mixin):
    """One category (arrangement, membership, viewport): its name and its first paint.

    The fold calls :meth:`enable` once per category in the line, on the
    category's own class, so a category paints all its switches in one
    write whatever subcategories the line holds.
    """

    category: ClassVar[str] = ""

    @classmethod
    def enable(cls, ref: PlaneRef) -> nu.Nu:
        """The first paint: its props with their switches, so the browser turns them on."""
        return nu.Noop()
