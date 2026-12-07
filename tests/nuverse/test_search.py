"""Text search over what nuverse keeps: the slots marked searchable, and their writes kept in the index.

- what is marked: an editor's text and every file kind's name, never a
  blob id or a mime type;
- every write of a marked slot in the cells is kept by the rewrite
  ``nuspace.load`` runs, a file's name included, which the file cells and
  the gallery write through its own ref;
- end to end on a kernel, a cell async and on a worker of its own: an
  editor's text and a file's name found.

The Search plane's cell is tested with the other web planes
(``test_web_planes``).
"""

from __future__ import annotations

import pytest
from _support.kernel import ended, only_cell, opened

import nu
import nuspace
import nustd.kv
from nuspace.kernel.here import inside
from nuspace.search import ENTITY, STATE, indexed
from nuspace.shapes import EXIT_OK
from nuverse.cells._editing import Text
from nuverse.cells.inputs import select, text_input
from nuverse.cells.media import gallery
from nuverse.cells.media._media import BAR, DROP, NOTE
from nuverse.cells.text import text_editor
from nuverse.entities.audio import Audio
from nuverse.entities.file import File, keeping
from nuverse.entities.image import Image
from nuverse.entities.video import Video


pytestmark = pytest.mark.timeout(60)


KINDS = [File, Image, Video, Audio]


def _kept(term: nu.Nu) -> list[type]:
    """The index brackets ``term`` holds once rewritten, in tree order."""
    found = nu.tree.preorder(indexed(term))
    return [type(n) for n in found if isinstance(n, nustd.kv.Index | nustd.kv.Unindex)]


# --- what is marked ---------------------------------------------------------------------


def test_an_editors_text_is_marked_searchable():
    assert type(Text.text) is nuspace.IndexedStrRef


@pytest.mark.parametrize("kind", KINDS, ids=lambda k: k.__name__)
def test_a_files_name_is_marked_and_its_blob_and_mime_are_not(kind):
    assert type(kind.name) is nuspace.IndexedStrRef
    assert type(kind.blob) is nustd.kv.StrRef
    assert type(kind.mime) is nustd.kv.StrRef


# --- every write is kept ----------------------------------------------------------------


@pytest.mark.parametrize("module", [text_input, text_editor, select], ids=lambda m: m.__name__)
def test_an_editor_cells_writes_of_its_text_are_kept(module):
    # Every set of the text, from the browser and from a submit, is kept.
    kept = _kept(inside(module.out(), cell=nuspace.Cell.from_id("c")))
    assert kept and set(kept) == {nustd.kv.Index}


def test_a_file_kept_writes_its_name_through_its_own_ref():
    # The name is the only marked slot: its set is the one kept.
    item = nuspace.Cell.from_id("c").entity(File, "value")
    assert _kept(keeping(item, DROP, BAR, NOTE)) == [nustd.kv.Index]


def test_the_gallery_writes_each_files_name_through_its_own_ref():
    out = inside(gallery.out(), cell=nuspace.Cell.from_id("g"))
    assert _kept(out) == [nustd.kv.Index]


# --- end to end on a kernel -------------------------------------------------------------


#: A cell keeping its own text, as an editor does, and a file as the gallery does.
KEEPS = """
import nu
import nuspace
from nuverse.cells._editing import Text
from nuverse.entities.file import File


def out():
    me = nuspace.Cell.from_entry(nuspace.Here.cell)
    item = me.entity(File, "f1")
    fields = nu.Dict.of(blob="b1", mime="image/png", size=2048)
    text = nuspace.atomic(me.state(Text).text.set("Basil likes the sun"))
    return text >> nuspace.atomic(item.set(fields) >> item.name.set("Tomato seedlings.png"))
"""


@pytest.mark.parametrize("kind", ["async", "mp"])
async def test_an_editors_text_and_a_files_name_are_found(tmp_path, kind):
    k = await opened(data=str(tmp_path / ".nuspace"))
    try:
        p, (c,) = await k.plane(KEEPS, kind=kind)
        r = await k.start(p)
        row = await k.run_row(r, ended, 20.0)
        assert only_cell(row)["exit"] == EXIT_OK, only_cell(row)
        (text,) = (await k.read(nuspace.search.found("basil")))["hits"]
        assert (text["at"], text["node"], text["field"]) == (STATE, c, ["text"])
        (name,) = (await k.read(nuspace.search.found("tomato seed")))["hits"]
        assert (name["at"], name["kind"], name["node"], name["key"]) == (
            ENTITY,
            "nuverse.File",
            c,
            "f1",
        )
        assert name["label"] == "Tomato seedlings.png · 2.0 KB"
    finally:
        await k.close()
