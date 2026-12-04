"""Demos a space holds once (ops, research, Owlbridge): their install trees keep one per space."""

from __future__ import annotations

import pytest

import nuspace
import nuspace.errors
import nuspace.utils.tree
from nudemos import bases, data, ops, research
from nuspace import Space


KEYED = [ops, research, data]


@pytest.mark.parametrize("module", KEYED, ids=lambda m: m.PLANE.name)
async def test_a_demo_held_once_installs_once_per_space(store, module):
    """Its install tree dedups: seeding twice makes one, ``+`` is refused while one is there."""
    spec, name = module.PLANE, f"nudemos.{module.PLANE.name}"
    assert spec.install is not None
    await store.run(nuspace.specs.install(spec))
    first = await store.read(bases.newest(name))
    assert await store.read(nuspace.cell.title(first)) == spec.label
    assert await store.read(nuspace.utils.tree.parent_of(first)) == "root"
    await store.run(nuspace.specs.install(spec))
    assert await store.read(Space.indexes.by_spec[name].ids.extract()) == {first: True}
    # The web's + (a placement): refused while the space holds one.
    with pytest.raises(nuspace.errors.Exists):
        await store.run(nuspace.specs.install(spec, id="again", parent="root", name="Again"))
    assert await store.read(nuspace.cell.exists("again")) is False
    # Removed, it no longer counts: + makes a new one where asked.
    await store.do(nuspace.cell.remove(first))
    await store.run(nuspace.specs.install(spec, id="again", parent="root", name="Again"))
    assert await store.read(bases.newest(name)) == "again"
    assert await store.read(nuspace.cell.title("again")) == "Again"
