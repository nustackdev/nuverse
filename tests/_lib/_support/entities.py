"""Kinds of Entity for the search tests. A module of its own so a worker can import it.

``Note`` asks three things, draws a filter for each in its search form, and
reads as one line of text (``str``); ``Plain`` asks nothing, so a search of
it lists every item. It draws no search form, so the viewer does not offer
it, and has a ``repr`` but no ``str``, so a hit shows its repr as text.
"""

from __future__ import annotations

import nu
import nuspace
import nuspace.entity
import nustd.kv
import nustd.ui
from nu.lang import UNSET, Unset


class Asked(nu.Shape):
    """A note's search filters, one per ``match`` keyword, named by it."""

    text = nustd.ui.InputRef.slot(placeholder="Search by text")
    min_stars = nustd.ui.FieldRef.slot(label="Min stars")
    done = nustd.ui.FieldRef.slot(label="Done")


class Note(nuspace.Entity, name="testing.Note"):
    body = nustd.kv.StrRef.slot()
    stars = nustd.kv.FloatRef.slot()
    done = nustd.kv.BoolRef.slot()

    @classmethod
    def match(
        cls,
        item: Note,
        *,
        text: nu.StrArg | Unset = UNSET,
        min_stars: nu.FloatArg | Unset = UNSET,
        done: nu.BoolArg | Unset = UNSET,
    ) -> nu.Bool:
        checks: list[nu.Nu] = []
        if text is not UNSET:
            body = nu.Str(item.body.fallback("")).lower()
            checks.append(body.contains(nu.Str(text).lower()))
        if min_stars is not UNSET:
            checks.append(nu.Float(item.stars.fallback(0.0)) >= min_stars)
        if done is not UNSET:
            checks.append(nu.Bool(item.done.fallback(False)) == done)
        return nu.And(*checks) if checks else nu.Bool(True)

    @classmethod
    def search_form(cls) -> nu.Nu:
        stars = Asked.min_stars.control.to(nustd.ui.NumberInputRef.slot(placeholder="Any"))
        done = Asked.done.control.to(nustd.ui.SwitchRef)
        return Asked.text.init() >> stars.init() >> done.init()

    @classmethod
    def repr(cls, item: Note) -> nu.Nu:
        return nu.Dict.of(
            body=item.body.fallback(""),
            stars=item.stars.fallback(0.0),
            done=item.done.fallback(False),
        )

    @classmethod
    def str(cls, item: Note) -> nu.Str:
        return nu.Str(item.body.fallback(""))


class Plain(nuspace.Entity, name="testing.Plain"):
    body = nustd.kv.StrRef.slot()

    @classmethod
    def match(cls, item: Plain) -> nu.Bool:
        return nu.Bool(True)

    @classmethod
    def repr(cls, item: Plain) -> nu.Nu:
        return nu.Dict.of(body=item.body.fallback(""))


def write(kind: type[nuspace.Entity], node: str, key: str, **fields: object) -> nu.Nu:
    """One item's fields set at ``node``, as a program keeping it would. One commit."""
    at = nuspace.entity.collection(kind, node)[key]
    writes = nu.Sequential(*[getattr(at, k).set(v) for k, v in fields.items()])
    return nustd.kv.atomic(writes)


def registered(monkeypatch) -> None:
    """The kinds above registered as ``testing.Note`` and ``testing.Plain`` in this process, for one test.

    nuspace registers its test kinds through an installed test extension;
    nuverse's tests add them to the installed registry instead.
    """
    from dataclasses import replace

    from nuspace.specs import EntitySpec, Extension, registry

    real = registry._installed()
    entities = (
        EntitySpec(Note, description="A note: its body, its stars, done or not."),
        EntitySpec(Plain, label="Plain note"),
    )
    extra = registry.Registry.merge({"testing": Extension(entities=entities)})
    merged = replace(real.registry, entities={**real.registry.entities, **extra.entities})
    patched = registry._Installed(merged, real.names)
    monkeypatch.setattr(registry, "_installed", lambda group=registry.GROUP: patched)
