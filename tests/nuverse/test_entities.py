"""nuverse's Entity kinds and its editors' values: what is registered, matched and kept."""

from __future__ import annotations

import datetime

import pytest
from _support import fixed

import nu
import nuspace
import nuverse
from nuspace.entity import (
    SupportsForm,
    SupportsMatch,
    SupportsRender,
    SupportsRepr,
    SupportsSearchForm,
    SupportsStr,
)
from nuspace.shapes import State
from nuspace.specs import entity_spec, kind_name
from nuspace.web.specs import Specs, listing
from nuverse.cells._editing import Date, Flag, Number, Text
from nuverse.cells.inputs import (
    checkbox,
    date_picker,
    number_input,
    select,
    slider,
    switch,
    text_input,
)
from nuverse.cells.text import text_editor
from nuverse.entities.audio import Audio
from nuverse.entities.file import File
from nuverse.entities.image import Image
from nuverse.entities.video import Video
from nuverse.progs import parallel
from nuverse.utils import matches


ENTITIES = nuverse.extension().entities
ENTITY_NAMES = ["nuverse.File", "nuverse.Image", "nuverse.Video", "nuverse.Audio"]


# --- registered ---------------------------------------------------------------------


def test_every_kind_is_registered_by_its_package_and_name():
    names = [kind_name(c.kind) for c in ENTITIES]
    assert names == ENTITY_NAMES
    assert [entity_spec(n) for n in names] == list(ENTITIES)
    specs = Specs(["nuverse"])
    nu.run(listing(specs))
    assert list(specs.registry.entities) == names


@pytest.mark.parametrize("kind", [File, Image, Video, Audio], ids=kind_name)
def test_each_kind_declares_its_own_slots_and_every_verb(kind):
    # No kind inherits another: each is an Entity of its own.
    assert kind.__bases__ == (nuspace.Entity,)
    assert {"blob", "name", "mime", "size"} <= set(vars(kind))
    for verb in (
        SupportsMatch,
        SupportsSearchForm,
        SupportsForm,
        SupportsRender,
        SupportsRepr,
        SupportsStr,
    ):
        assert isinstance(kind, verb)


# --- whole words ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("asked", "hit"),
    [("basil", True), ("WATER THE", True), ("bas", False), ("mint", False), ("", False)],
)
def test_words_match_whole_ignoring_case(asked, hit):
    assert nu.run(matches("Water the Basil's leaves", asked))[0] is hit


# --- editors keep their value in their cell's State -----------------------------------


async def _plane(store, plane: str = "p", **kwargs: object) -> None:
    await store.do(fixed.plane("root", parallel.serve.async_.SOURCE, id=plane, **kwargs))


@pytest.mark.parametrize(
    ("module", "shape", "slot", "value"),
    [
        (text_editor, Text, "text", "Basil likes sun"),
        (text_input, Text, "text", "Basil"),
        (select, Text, "text", "Two"),
        (number_input, Number, "number", 42.0),
        (slider, Number, "number", 7.5),
        (switch, Flag, "flag", True),
        (checkbox, Flag, "flag", True),
        (date_picker, Date, "date", datetime.date(2026, 10, 6)),
    ],
    ids=lambda v: getattr(v, "__name__", "").rpartition(".")[2] or None,
)
async def test_an_editor_keeps_its_value_in_its_cells_own_state(store, module, shape, slot, value):
    await _plane(store)
    await store.do(fixed.spec_cell("p", module.CELL, id="c", fabrics=["ui"]))
    held = getattr(nuspace.Cell.from_id("c").state(shape), slot)
    await store.do(held.set(value))
    assert await store.read(held) == value
    assert slot in await store.read(State.nodes["c"].extract())
    # No Entity of any kind: an editor's value is not an item.
    assert await store.read(nu.list(State.entities.keys())) == []
