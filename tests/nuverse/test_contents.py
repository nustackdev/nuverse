"""nuverse's entity kinds and its editors' values: what is registered, matched, kept and found."""

from __future__ import annotations

import datetime

import pytest
from _support import fixed
from _support.made import MADE

import nu
import nuspace
import nuverse
from nuspace.kernel.here import inside
from nuspace.shapes import Space, State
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
from nuverse.cells.media import gallery, image
from nuverse.cells.text import text_editor
from nuverse.contents.file import File
from nuverse.progs import parallel
from nuverse.system_planes.search import plane as search
from nuverse.utils import matches


ENTITIES = nuverse.extension().entities


# --- registered ---------------------------------------------------------------------


def test_every_kind_is_registered_by_its_package_and_name():
    names = [kind_name(c.kind) for c in ENTITIES]
    assert names == ["nuverse.File"]
    assert [entity_spec(n) for n in names] == list(ENTITIES)
    specs = Specs(["nuverse"])
    nu.run(listing(specs))
    assert list(specs.registry.entities) == names


def test_the_search_form_asks_by_each_kinds_match_keywords():
    asked = {name: [(f["name"], f["input"]) for f in k["fields"]] for name, k in search.kinds().items()}
    assert asked == {"nuverse.File": [("text", "text"), ("type", "text")]}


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
    # No entity of any kind: an editor's value is not an item.
    assert await store.read(nu.list(State.entities.keys())) == []


# --- search, by kind ------------------------------------------------------------------


async def _hits(store, request: dict) -> list[tuple[str, str, str]]:
    """``request`` searched, its cell run where the test runs: the hits as ``(kind, node, key)``."""
    await store.run(search.search(request, into=MADE))
    pid = await store.run(MADE)
    (cell,) = await store.read(nuspace.plane.children(pid))
    source = await store.read(Space.nodes[cell].prog)
    namespace: dict = {}
    exec(compile(source, "search", "exec"), namespace)  # noqa: S102
    await store.run(inside(namespace["out"](), cell=nuspace.Cell.from_entry(["root", pid, cell])))
    hits = nuspace.Cell.from_id(pid).state(search.Search).hits
    found = await store.read(nu.If(hits.exists(), hits.extract(), nu.Literal([])))
    return [(h["kind"], h["node"], h["key"]) for h in found]


async def test_a_search_by_kind_finds_what_cells_keep(store):
    def kept(cell: str, key: str, name: str, mime: str) -> nu.Nu:
        fields = {"blob": f"b-{key}", "name": name, "mime": mime, "size": 1}
        return nuspace.Cell.from_id(cell).entity(File, key).set(fields)

    await store.run(search.install_searches())
    await _plane(store, name="Garden")
    for module, cid in [(image, "i"), (gallery, "g")]:
        await store.do(fixed.spec_cell("p", module.CELL, id=cid, fabrics=["ui"]))
    await store.do(
        kept("i", "value", "basil.png", "image/png")
        >> kept("g", "f1", "mint.png", "image/png")
        >> kept("g", "f2", "basil notes.pdf", "application/pdf")
    )
    files = kind_name(File)
    found = await _hits(store, {files: {"text": "basil"}})
    assert found == [(files, "i", "value"), (files, "g", "f2")]
    assert await _hits(store, {files: {"type": "image"}}) == [
        (files, "i", "value"),
        (files, "g", "f1"),
    ]
    # A kind no installed package registers is not searched.
    assert await _hits(store, {"nowhere.Kind": {}}) == []
