"""File: one file any cell keeps in the space's blob store, found by its name.

What the file cell keeps, one item, and the gallery cell keeps many of. The
bytes are a blob (``nuspace.Blobs``), served at ``nuspace.blobs``; the item
holds the blob's id and what the person said the file was: its name, its
mime type, its size. A new file is a new blob: an item replaced points at
the new one and the old one stays readable. The name is searchable
(``nuspace.IndexedStrRef``): it is always written through its own ref, the
other three set as one, so the space's text index keeps it.

Image, Video and Audio (:mod:`.image`, :mod:`.video`, :mod:`.audio`) are
kinds of their own with the same four slots, no base shared: what they
have in common is here, as plain functions over any item with those slots
(:class:`Held`). :func:`found` is their ``match``, :func:`plain` their
``repr``, :func:`line` their ``str``, :func:`draw` their ``render``,
:func:`asking` their ``search_form`` and :func:`fill` their ``form``.

How an item draws follows its mime: an image in the viewer, a video, a sound
in the audio row, any other file as a file row. :func:`draw` puts it on any
surface with those four slots (:class:`Shown`).

A kind's ``form`` edits the item at the ref it is given, as a single file
cell does: the file drawn, and a drop zone whose file streams into the
blob store and is kept in the item (:func:`keeping`). A ref holding nothing
yet is a new item, made by the first file dropped. Where it sits, and under
which key, is the caller's.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

import nu
import nuspace
import nustd.kv
import nustd.ui
from nu.lang.sentinels import UNSET, Unset
from nuspace.specs import EntitySpec
from nuverse.utils import matches


if TYPE_CHECKING:
    from collections.abc import Callable


__all__ = [
    "AUDIO",
    "ENTITY",
    "FILE",
    "IMAGE",
    "VIDEO",
    "Asked",
    "Box",
    "File",
    "Held",
    "Hit",
    "MimeIs",
    "Shown",
    "Slots",
    "Surface",
    "asking",
    "draw",
    "editing",
    "fill",
    "found",
    "keeping",
    "kind",
    "line",
    "plain",
    "slots",
]


#: What a mime's first part names, as :func:`kind` reads it. Any other is a :data:`FILE`.
IMAGE, VIDEO, AUDIO, FILE = "image", "video", "audio", "file"


def _mime_is(mime: object, query: object) -> bool:
    asked = str(query).strip().lower()
    held = str(mime).split(";", 1)[0].strip().lower()
    return held == asked or held.startswith(asked.rstrip("/") + "/")


#: Whether ``mime`` is the type ``query`` names, ignoring case: whole (``image/png``)
#: or its first part (``image``, ``image/``). An empty query is any type.
MimeIs = nu.host(_mime_is, name="FileMimeIs")


def _bytes(n: int) -> str:
    """A byte count in decimal units, as the kit's file row reads it: 812 B, 4.2 KB, 1.3 GB."""
    units = ["B", "KB", "MB", "GB", "TB"]
    value, unit = float(max(n, 0)), 0
    while unit < len(units) - 1 and round(value, 0 if unit == 0 or value >= 100 else 1) >= 1000:
        value /= 1000
        unit += 1
    if unit == 0:
        return f"{int(value)} B"
    return f"{value:.0f} {units[unit]}" if value >= 100 else f"{value:.1f} {units[unit]}"


def _hit(name: object, size: object) -> str:
    shown = str(name or "").strip() or "Unnamed file"
    return f"{shown} · {_bytes(size)}" if isinstance(size, int) else shown


#: A file on one line: its name, then its size (``report.pdf · 48.2 KB``).
Hit = nu.host(_hit, name="FileHit")


def kind(mime: nu.StrArg) -> nu.Str:
    """What a mime draws as: :data:`IMAGE`, :data:`VIDEO`, :data:`AUDIO`, else :data:`FILE`."""
    first = nu.Str(mime).lower().split("/")[0]
    media = nu.Or(first == IMAGE, nu.Or(first == VIDEO, first == AUDIO))
    return nu.Str(nu.If(media, first, FILE))


class Held(Protocol):
    """An item of a file kind: File, Image, Video or Audio, each declaring these four slots."""

    blob: nustd.kv.StrRef
    name: nuspace.IndexedStrRef
    mime: nustd.kv.StrRef
    size: nustd.kv.IntRef


class Surface(Protocol):
    """Where :func:`draw` puts a file: one slot per way it draws."""

    image: nustd.ui.ImageRef
    video: nustd.ui.VideoRef
    audio: nustd.ui.AudioRef
    file: nustd.ui.FileRef


class Shown(nu.Shape):
    """The bare surface a file item's ``render`` draws on, one slot per way it draws."""

    image = nustd.ui.ImageRef.slot(fit="contain", radius="md", zoom=True)
    video = nustd.ui.VideoRef.slot(radius="md")
    audio = nustd.ui.AudioRef.slot()
    file = nustd.ui.FileRef.slot()


@dataclass(frozen=True)
class Slots:
    """A :class:`Surface` under a container, each slot made only when a file draws in it."""

    image: nustd.ui.ImageRef
    video: nustd.ui.VideoRef
    audio: nustd.ui.AudioRef
    file: nustd.ui.FileRef


def slots(
    under: nustd.ui.ColumnRef,
    *,
    image: dict[str, Any] | None = None,
    video: dict[str, Any] | None = None,
) -> Slots:
    """The four slots as children of ``under`` (a column), keyed by way.

    A declared Shape's slots all draw when it is put on screen; these come up
    only when written, so a file shows in its one slot and no empty player
    flashes in the others. ``image`` and ``video`` are their slots' looks.
    """
    return Slots(
        image=under["image"].to(nustd.ui.ImageRef.slot(**(image or {}))),
        video=under["video"].to(nustd.ui.VideoRef.slot(**(video or {}))),
        audio=under["audio"].to(nustd.ui.AudioRef.slot()),
        file=under["file"].to(nustd.ui.FileRef.slot()),
    )


def draw(item: Held, at: Surface) -> nu.Nu:
    """``item`` on ``at``, in the slot its mime names, the other three erased.

    A slot's node keeps its type once drawn, so a file that changes kind
    draws in another slot instead of the same one. An item with no blob
    draws nothing.
    """
    bid = nu.Str(item.blob.fallback(""))
    mime = nu.Str(item.mime.fallback(""))
    name = nu.Str(item.name.fallback(""))
    src, saved = nuspace.blobs.url(bid), nuspace.blobs.url(bid, download=True)
    ways = {
        IMAGE: at.image.set_src(src) >> at.image.set_alt(name) >> at.image.set_download(saved),
        VIDEO: at.video.set_src(src) >> at.video.set_download(saved),
        AUDIO: at.audio.set(src, title=name) >> at.audio.set_download(saved),
        FILE: at.file.set(src, name=name, size=item.size.fallback(None), mime=mime, download=saved),
    }
    slots = {IMAGE: at.image, VIDEO: at.video, AUDIO: at.audio, FILE: at.file}

    def only(way: str) -> nu.Nu:
        others = (slot.erase() for other, slot in slots.items() if other != way)
        return nu.Sequential(*others, ways[way])

    drawn = nu.let(lambda k: _pick(nu.Str(k), only), k=kind(mime))
    none = nu.Sequential(*(slot.erase() for slot in slots.values()))
    return nu.IfDo(bid == "", none, drawn)


def _pick(k: nu.Str, only: Callable[[str], nu.Nu]) -> nu.Nu:
    return nu.IfDo(
        k == IMAGE,
        only(IMAGE),
        nu.IfDo(k == VIDEO, only(VIDEO), nu.IfDo(k == AUDIO, only(AUDIO), only(FILE))),
    )


def found(
    item: Held, *, text: nu.StrArg | Unset = UNSET, type: nu.StrArg | Unset = UNSET
) -> nu.Bool:
    """Whether ``text`` stands in the name as whole words, and the mime is ``type``.

    Asked nothing, every item holding a file. An item never given a file is
    nothing to find.
    """
    held = item.blob.exists()
    asks: list[nu.Nu] = [held]
    if text is not UNSET:
        asks.append(matches(nu.str(item.name.fallback("")), text))
    if type is not UNSET:
        asks.append(MimeIs(nu.str(item.mime.fallback("")), type))
    hit = asks[0]
    for ask in asks[1:]:
        hit = nu.And(hit, ask)
    return nu.Bool(hit)


def plain(item: Held) -> nu.Dict:
    """The item as plain data: its name, mime type and size in bytes."""
    return nu.Dict.of(
        name=item.name.fallback(""),
        mime=item.mime.fallback(""),
        size=item.size.fallback(None),
    )


def line(item: Held) -> nu.Str:
    """The item's name and size as one line of text (:data:`Hit`)."""
    return nu.Str(Hit(item.name.fallback(""), item.size.fallback(None)))


class Asked(nu.Shape):
    """The bare surface a file kind's search form draws on: one input per ``match`` keyword, named by it."""

    text = nustd.ui.InputRef.slot(placeholder="Search by text")
    type = nustd.ui.FieldRef.slot(label="Type")


def asking() -> nu.Nu:
    """A file kind's search form: the words asked of the name, and the type on a labelled line under it.

    Drawn as declared (an init), so what was typed stays when it is drawn
    again. In a form, its values are ``match``'s keywords: ``text`` and
    ``type``, the text typed, blank when not asked.
    """
    typed = Asked.type.control.to(nustd.ui.InputRef.slot(placeholder="Anything"))
    return Asked.text.init() >> typed.init()


class Box(nustd.ui.Column):
    """A file kind's form, and a single file cell's control: the file, the bar while one goes up, the drop zone, a note."""

    # The file lands here, in the one slot its type names (:func:`slots`).
    shown = nustd.ui.ColumnRef.slot(gap=2)
    bar = nustd.ui.ProgressRef.slot(caption="Uploading")
    drop = nustd.ui.UploadFileRef.slot(size="sm")
    note = nustd.ui.TextRef.slot()


#: Where a kind's form draws the file, by its type: the bare :class:`Box`'s.
BOXED = slots(
    Box.shown, image={"fit": "contain", "radius": "md", "zoom": True}, video={"radius": "md"}
)


def keeping(item: Held, given: nu.Nu, bar: nu.Nu, note: nu.Nu) -> nu.Nu:
    """A file handed to ``given`` streamed into the blob store and kept in ``item``, for as long as it runs.

    ``given`` is any input whose value is one file and whose bytes read with
    ``open()``: an upload drop zone, or a mic or camera capture whose take
    reads as an upload. ``bar`` shows the bytes going up, ``note`` a failure.
    Once kept, the input lets the file go and is reset.
    """

    def keep(f: nu.Dict) -> nu.Nu:
        put = nuspace.Blobs.put_stream(given.open(), mime=f["mime"], name=f["name"])

        def kept(bid: nu.Nu) -> nu.Nu:
            # The name through its own ref, so the space's text index keeps it.
            fields = nu.Dict.of(blob=bid, mime=f["mime"], size=f["size"])
            return nuspace.atomic(item.set(fields) >> item.name.set(f["name"]))

        going = note.set("") >> bar.set(0.0, caption=nu.Str("Uploading ") + f["name"])
        stored = bar.display() >> going >> nu.let(kept, bid=put)
        done = bar.hide() >> given.discard() >> given.reset()

        def failed(err: nu.Nu) -> nu.Nu:
            return bar.hide() >> note.set(nu.Str("Could not keep the file: ") + nu.str(err))

        return nu.TryCatch(stored >> done, catch=failed)

    def moved(event: nu.Nu) -> nu.Nu:
        ev = nu.Dict(event)
        size = nu.Float(ev["size"])
        return nu.IfDo(size > 0, bar.set_value(nu.Float(ev["sent"]) / size))

    # A value cleared (a reset, a remove, a take deleted) reads NULL: nothing to keep.
    picked = nu.IfDo(nu.IsNull(given), nu.Noop(), nu.let(lambda f: keep(nu.Dict(f)), f=given))
    return nu.ParallelAsync(
        nu.ReactLatest(given.on_change(), picked),
        nu.ReactEvery(given.on_progress(), moved),
    )


def editing(
    item: Held, at: Surface, drop: nu.Nu, bar: nu.Nu, note: nu.Nu, *, empty: str, filled: str
) -> nu.Nu:
    """``item`` drawn on ``at`` and kept live, a file dropped on ``drop`` kept into it, for as long as it runs.

    ``drop``'s prompt is ``empty`` while the item holds no file, ``filled``
    once it does. ``bar`` shows a file going up, ``note`` a failure.
    """
    held = nu.Str(item.blob.fallback(""))
    show = draw(item, at) >> drop.set_prompt(nu.If(held == "", empty, filled))
    return show >> nu.ParallelAsync(
        keeping(item, drop, bar, note),
        nu.ReactEvery(item.on_change(), show),
    )


def fill(item: Held, *, accept: str, empty: str, filled: str) -> nu.Nu:
    """A file kind's form over ``item``, on the bare :class:`Box`, for as long as it runs (:func:`editing`).

    Bare, as a cell's body is: its caller brackets it (``nuspace.bracketed``).

    Args:
        item: Where the item is: one kept is edited, a file dropped replacing
            its file; one holding nothing yet is made by the first file dropped.
        accept: What the drop zone takes, as the browser's ``accept``
            (``image/*``); "" takes any file.
        empty: The drop zone's prompt while the item holds no file.
        filled: Its prompt once it holds one.
    """
    first = Box.shown.init() >> Box.bar.hide() >> Box.drop.set_accept(accept)
    return first >> editing(item, BOXED, Box.drop, Box.bar, Box.note, empty=empty, filled=filled)


class File(nuspace.Entity, name="nuverse.File"):
    """The file kind: the blob it is kept in, its name, mime type and size in bytes.

    Matched by the words in its name and by its type, drawn by its type.
    Its name is in the space's text index.
    """

    blob = nustd.kv.StrRef.slot()
    name = nuspace.IndexedStrRef.slot()
    mime = nustd.kv.StrRef.slot()
    size = nustd.kv.IntRef.slot()

    @classmethod
    def match(
        cls,
        item: File,
        *,
        text: nu.StrArg | Unset = UNSET,
        type: nu.StrArg | Unset = UNSET,
    ) -> nu.Bool:
        """Whether ``text`` stands in the name as whole words, and the mime is ``type`` (:func:`found`)."""
        return found(item, text=text, type=type)

    @classmethod
    def search_form(cls) -> nu.Nu:
        """The words asked of the name, and the type (:func:`asking`)."""
        return asking()

    @classmethod
    def form(cls, item: File) -> nu.Nu:
        """The file at ``item`` and a drop zone taking any file, kept into it (:func:`fill`)."""
        return fill(item, accept="", empty="Drop a file", filled="Drop a file to replace it")

    @classmethod
    def render(cls, item: File) -> nu.Nu:
        """The file whole: the image, the video, the sound or the file row."""
        return draw(item, Shown)

    @classmethod
    def repr(cls, item: File) -> nu.Dict:
        """The file as plain data: name, mime type and size."""
        return plain(item)

    @classmethod
    def str(cls, item: File) -> nu.Str:
        """The file's name and size as one line of text."""
        return line(item)


#: The spec nuverse registers the kind with, as ``nuverse.File``.
ENTITY = EntitySpec(File, description="A file kept in the blob store, found by its name.")
