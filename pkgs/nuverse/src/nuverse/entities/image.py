"""Image: one image any cell keeps in the space's blob store, found by its name.

What the image cell and the camera in photo mode keep, one item each. The
same four slots as :class:`~.file.File`, declared again, no base shared:
the blob's id, the name, the mime type, the size in bytes. Matched, drawn,
read as plain data, put on one line, searched for and filled in by the
functions every file kind shares (:mod:`.file`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import nuspace
import nustd.kv
from nu.lang.sentinels import UNSET, Unset
from nuspace.specs import EntitySpec

from .file import Shown, asking, draw, fill, found, line, plain


if TYPE_CHECKING:
    import nu


__all__ = ["ENTITY", "Image"]


class Image(nuspace.Entity, name="nuverse.Image"):
    """The image kind: the blob it is kept in, its name, mime type and size in bytes.

    Matched by the words in its name and by its type, drawn by its type.
    """

    blob = nustd.kv.StrRef.slot()
    name = nustd.kv.StrRef.slot()
    mime = nustd.kv.StrRef.slot()
    size = nustd.kv.IntRef.slot()

    @classmethod
    def match(
        cls,
        item: Image,
        *,
        text: nu.StrArg | Unset = UNSET,
        type: nu.StrArg | Unset = UNSET,
    ) -> nu.Bool:
        """Whether ``text`` stands in the name as whole words, and the mime is ``type`` (:func:`~.file.found`)."""
        return found(item, text=text, type=type)

    @classmethod
    def search_form(cls) -> nu.Nu:
        """The words asked of the name, and the type (:func:`~.file.asking`)."""
        return asking()

    @classmethod
    def form(cls, item: Image) -> nu.Nu:
        """The image at ``item`` and a drop zone taking an image, kept into it (:func:`~.file.fill`)."""
        return fill(
            item, accept="image/*", empty="Drop an image", filled="Drop an image to replace it"
        )

    @classmethod
    def render(cls, item: Image) -> nu.Nu:
        """The image whole, drawn by its type."""
        return draw(item, Shown)

    @classmethod
    def repr(cls, item: Image) -> nu.Dict:
        """The image as plain data: name, mime type, size and blob id."""
        return plain(item)

    @classmethod
    def str(cls, item: Image) -> nu.Str:
        """The image's name and size as one line of text."""
        return line(item)


#: The spec nuverse registers the kind with, as ``nuverse.Image``.
ENTITY = EntitySpec(Image, description="An image kept in the blob store, found by its name.")
