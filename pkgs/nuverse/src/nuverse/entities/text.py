"""Text: a string any cell keeps, found by the words in it.

What text editor, text input and select cells keep, one item each.
"""

from __future__ import annotations

import re

import nu
import nuspace
import nustd.kv
import nustd.ui
from nu.lang import NULL
from nu.lang.sentinels import UNSET, Unset
from nuspace.entity import TEXT_INPUT, SearchField
from nuspace.specs import EntitySpec


__all__ = ["ENTITY", "Text", "WordAt", "matches"]


def _word_at(value: object, query: object) -> int:
    q = str(query).strip().lower()
    if not q:
        return -1
    found = re.search(rf"(?<!\w){re.escape(q)}(?!\w)", str(value).lower())
    return found.start() if found else -1


#: Where ``query`` first stands in ``value`` as whole words, ignoring case; ``-1`` when nowhere.
#: Whole means no letter, digit or ``_`` right before or after it: ``stack`` is
#: not in ``Haystack``, ``basil`` is in ``basil's``. An empty query is nowhere.
WordAt = nu.host(_word_at, name="TextWordAt")


def matches(value: nu.StrArg, query: nu.StrArg) -> nu.Bool:
    """Whether ``query`` is in ``value`` as whole words, ignoring case (see :data:`WordAt`)."""
    return nu.Int(WordAt(value, query)) >= 0


class Text(nuspace.Entity, name="nuverse.Text"):
    """The text kind: the string, markdown or a plain line, matched by whole words, drawn as markdown."""

    value = nustd.kv.StrRef.slot()

    @classmethod
    def match(cls, item: Text, *, text: nu.StrArg | Unset = UNSET) -> nu.Bool:
        """Whether ``text`` stands in the item as whole words, ignoring case.

        Asked nothing, every item holding a text. A text never written is
        nothing to find.
        """
        held = item.value.exists()
        if text is UNSET:
            return nu.Bool(held)
        return nu.Bool(nu.And(held, matches(nu.str(item.value), text)))

    @classmethod
    def search_fields(cls) -> list[SearchField]:
        """The words to find."""
        return [SearchField("text", TEXT_INPUT, "Text")]

    @classmethod
    def repr(cls, item: Text) -> nu.Str:
        """The text as written, ``""`` before one is."""
        return nu.Str(nu.str(item.value.fallback("")))

    @classmethod
    def render(cls, item: Text) -> nu.Nu:
        """The text whole, as markdown."""
        return nustd.ui.MarkdownRef("view").set(cls.repr(item))

    @classmethod
    def render_form(cls, item: Text = NULL) -> nu.Nu:
        """The text in a text area, empty for a new one."""
        return nustd.ui.TextAreaRef("form").set("" if item is NULL else cls.repr(item))


#: The spec nuverse registers the kind with, as ``nuverse.Text``.
ENTITY = EntitySpec(Text, description="A string, found by its words.")
