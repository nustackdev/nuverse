"""Small helpers more than one part of nuverse shares.

- :data:`WordAt`, :func:`matches`: whole word matching, ignoring case, what a
  kind's ``match`` finds text by.

Workers import this module: nothing here may pull in a server.
"""

from __future__ import annotations

import re

import nu


__all__ = ["WordAt", "matches"]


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
