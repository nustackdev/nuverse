"""Node names from demo text: a title or a label made slug-safe.

A node's name is letters, digits, ``_``, ``-`` and ``.`` only. A demo names
pages after its data (a source's title, a run's label), so :func:`slug`
spells that text as a name, and :data:`Slug` does it for a term::

    slug("Storefront API")  # "Storefront-API"
    node.free_name(parent, Slug(title))
"""

from __future__ import annotations

import re

import nu


__all__ = ["Slug", "slug"]


_OTHER = re.compile(r"[^A-Za-z0-9_.-]+")


def slug(text: str) -> str:
    """``text`` as a name: each run of other characters a ``-``, none at the ends, no leading ``.``.

    ``""`` when nothing is left: the add names the node by its id.
    """
    out = _OTHER.sub("-", text).strip("-").lstrip(".")
    return "" if out in ("", ".", "..") else out


#: :func:`slug` over a term.
Slug = nu.host(slug, name="Slug")
