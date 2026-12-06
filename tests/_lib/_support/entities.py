"""Entity kinds for the entity and search tests. A module of its own so a worker can import it.

``Note`` is an Entity asking three things, one per search input; ``Plain``
asks nothing, so a search of it lists every item.
"""

from __future__ import annotations

import nu
import nuspace
import nustd.kv
import nustd.ui
from nu.lang import NULL
from nu.lang.sentinels import UNSET, Unset
from nuspace.entity import NUMBER_INPUT, SWITCH_INPUT, TEXT_INPUT, SearchField, entries


class Shown(nustd.ui.Column):
    """How a note draws as a hit."""

    body = nustd.ui.TextRef.slot()


class Asked(nustd.ui.Column):
    """A note's form."""

    body = nustd.ui.InputRef.slot()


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
    def search_fields(cls) -> list[SearchField]:
        return [
            SearchField("text", TEXT_INPUT, "Text"),
            SearchField("min_stars", NUMBER_INPUT, "Min stars"),
            SearchField("done", SWITCH_INPUT, "Done"),
        ]

    @classmethod
    def repr(cls, item: Note) -> nu.Str:
        return nu.Str(item.body.fallback(""))

    @classmethod
    def render(cls, item: Note) -> nu.Nu:
        return Shown.body.set(item.body)

    @classmethod
    def render_hit(cls, item: Note) -> nu.Nu:
        return Shown.body.set(item.body)

    @classmethod
    def render_form(cls, item: Note = NULL) -> nu.Nu:
        return Asked.body.set("" if item is NULL else nu.Str(item.body.fallback("")))


class Plain(nuspace.Entity, name="testing.Plain"):
    body = nustd.kv.StrRef.slot()

    @classmethod
    def match(cls, item: Plain) -> nu.Bool:
        return nu.Bool(True)

    @classmethod
    def search_fields(cls) -> list[SearchField]:
        return []

    @classmethod
    def repr(cls, item: Plain) -> nu.Str:
        return nu.Str(item.body.fallback(""))

    @classmethod
    def render(cls, item: Plain) -> nu.Nu:
        return Shown.body.set(item.body)

    @classmethod
    def render_form(cls, item: Plain = NULL) -> nu.Nu:
        return Asked.body.set("" if item is NULL else nu.Str(item.body.fallback("")))


def write(kind: type[nuspace.BaseEntity], node: str, key: str, **fields: object) -> nu.Nu:
    """One item's fields set at ``node``, slot by slot, as a program keeping it would. One commit."""
    at = entries(kind, node)[key]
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
