"""nuverse's entity kinds and its editors' values: what is registered, matched, kept and found."""

from __future__ import annotations

import datetime

import pytest
from _support import fixed
from _support.made import MADE

import nu
import nuspace
import nuverse
from nuspace.entity import SupportsMatch, SupportsRender, SupportsRepr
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
from nuverse.cells.media import audio, camera, file, gallery, image, mic, video
from nuverse.cells.text import text_editor
from nuverse.entities.audio import Audio
from nuverse.entities.file import File
from nuverse.entities.image import Image
from nuverse.entities.video import Video
from nuverse.progs import parallel
from nuverse.system_planes.search import plane as search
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


def test_the_search_form_asks_by_each_kinds_match_keywords():
    asked = {
        name: [(f["name"], f["input"]) for f in k["fields"]] for name, k in search.kinds().items()
    }
    each = [("text", "text"), ("type", "text")]
    assert asked == dict.fromkeys(ENTITY_NAMES, each)


@pytest.mark.parametrize("kind", [File, Image, Video, Audio], ids=kind_name)
def test_each_kind_declares_its_own_slots_and_every_verb(kind):
    # No kind inherits another: each is an Entity of its own.
    assert kind.__bases__ == (nuspace.Entity,)
    assert {"blob", "name", "mime", "size"} <= set(vars(kind))
    for verb in (SupportsMatch, SupportsRender, SupportsRepr):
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
    def kept(kind: type, cell: str, key: str, name: str, mime: str) -> nu.Nu:
        fields = {"blob": f"b-{cell}-{key}", "name": name, "mime": mime, "size": 1}
        return nuspace.Cell.from_id(cell).entity(kind, key).set(fields)

    await store.run(search.install_searches())
    await _plane(store, name="Garden")
    for module, cid in [
        (image, "i"),
        (video, "v"),
        (audio, "a"),
        (mic, "m"),
        (camera, "c"),
        (file, "f"),
        (gallery, "g"),
    ]:
        await store.do(fixed.spec_cell("p", module.CELL, id=cid, fabrics=["ui"]))
    await store.do(
        kept(Image, "i", "value", "basil.png", "image/png")
        >> kept(Video, "v", "value", "basil growing.mp4", "video/mp4")
        >> kept(Audio, "a", "value", "basil song.mp3", "audio/mpeg")
        >> kept(Audio, "m", "value", "mint take.webm", "audio/webm")
        >> kept(Image, "c", "value", "basil photo.jpg", "image/jpeg")
        >> kept(Video, "c", "value", "mint clip.webm", "video/webm")
        >> kept(File, "f", "value", "basil notes.pdf", "application/pdf")
        >> kept(File, "g", "f1", "mint.png", "image/png")
        >> kept(File, "g", "f2", "basil.txt", "text/plain")
    )
    files, images, videos, sounds = (kind_name(k) for k in (File, Image, Video, Audio))
    # Each kind on its own: only its items, from every cell keeping one.
    assert await _hits(store, {images: {"text": "basil"}}) == [
        (images, "i", "value"),
        (images, "c", "value"),
    ]
    assert await _hits(store, {videos: {}}) == [(videos, "v", "value"), (videos, "c", "value")]
    assert await _hits(store, {sounds: {"type": "audio/webm"}}) == [(sounds, "m", "value")]
    assert await _hits(store, {files: {"text": "basil"}}) == [
        (files, "f", "value"),
        (files, "g", "f2"),
    ]
    assert await _hits(store, {files: {"type": "image"}}) == [(files, "g", "f1")]
    # Every kind at once, kind by kind.
    every = {name: {"text": "basil"} for name in ENTITY_NAMES}
    assert [h[0] for h in await _hits(store, every)] == [
        files,
        files,
        images,
        images,
        videos,
        sounds,
    ]
    # A kind no installed package registers is not searched.
    assert await _hits(store, {"nowhere.Kind": {}}) == []
