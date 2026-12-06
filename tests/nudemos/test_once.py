"""Demos a space holds once (ops, research, Owlbridge): their install trees keep one per space."""

from __future__ import annotations

import pytest

import nuspace
import nuspace.errors
import nuspace.utils.tree
from nu.lang import UNSET
from nudemos import bases, data, ops, research
from nuspace import Space


KEYED = [ops, research, data]


@pytest.mark.parametrize("module", KEYED, ids=lambda m: m.PLANE.name)
async def test_a_demo_held_once_installs_once_per_space(store, module):
    """Its install tree dedups: seeding twice makes one, ``+`` is refused while one is there."""
    spec, name = module.PLANE, f"nudemos.{module.PLANE.name}"
    assert spec.install is not None
    seed = spec.install(spec, parent=UNSET, name=UNSET, id_into=UNSET, name_into=UNSET)
    await store.run(seed)
    first = await store.read(bases.newest(name))
    assert (
        await store.read(nuspace.cell.title(nuspace.Cell.from_id(first))) == spec.install.inner.name
    )
    assert await store.read(nuspace.utils.tree.parent_of(first)) == "root"
    await store.run(seed)
    assert await store.read(Space.indexes.by_spec[name].ids.extract()) == {first: True}
    # The web's + (a placement): refused while the space holds one.
    with pytest.raises(nuspace.errors.Exists):
        await store.installed(spec, name="Again")
    assert await store.read(Space.indexes.by_name["root"].ids.contains("Again")) is False
    # Removed, it no longer counts: + makes a new one where asked.
    await store.do(nuspace.cell.remove(nuspace.Cell.from_id(first)))
    again = await store.installed(spec, name="Again")
    assert await store.read(bases.newest(name)) == again
    assert await store.read(nuspace.cell.title(nuspace.Cell.from_id(again))) == "Again"
