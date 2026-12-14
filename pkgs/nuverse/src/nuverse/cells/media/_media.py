"""What the single file Cells share: a drop zone over one file item, and the file drawn above it.

An image, video, audio or file cell keeps one item of its kind
(:class:`~nuverse.entities.image.Image`, :class:`~nuverse.entities.video.Video`,
:class:`~nuverse.entities.audio.Audio`, :class:`~nuverse.entities.file.File`):
under :data:`~.._editing.ITEM` in its own cell's collection of that kind,
unless its Config points it at another cell, as any editor's
(:mod:`.._editing`).
Its control is a :class:`~nuverse.entities.file.Box`: the file drawn by its type
(:func:`~nuverse.entities.file.draw`), a progress bar while one goes up, the
drop zone, and a note when one fails.

A file dropped streams from the upload intake into the space's blob store
(``nuspace.Blobs.put_stream``), and the item is pointed at the new blob in
one commit, so every tab and every cell on the item shows it. The drop zone
lets the file go once it is kept. Dropped over a kept file, the new one
replaces it; the old blob stays readable.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu

from ...entities.file import Box, editing, slots
from .._editing import ENTRY, editor, kept


if TYPE_CHECKING:
    from collections.abc import Callable

    import nuspace

    from ...entities.file import Held


__all__ = ["BAR", "CONTROL", "DROP", "NOTE", "SHOWN", "cell"]


#: The control, in the editor's Field: the file kinds' form surface (:class:`~nuverse.entities.file.Box`).
CONTROL = ENTRY.control.to(Box.slot(gap=2))

BAR, DROP, NOTE = CONTROL.bar, CONTROL.drop, CONTROL.note

#: Where the file draws, by its type.
SHOWN = slots(
    CONTROL.shown, image={"fit": "contain", "radius": "md", "zoom": True}, video={"radius": "md"}
)

#: The box's parts in the order they draw, the bar hidden until a file goes up.
ORDER = nu.Sequential(*(CONTROL.insert(part) for part in ("shown", "bar", "drop", "note")))


def _edit(empty: str, filled: str) -> Callable[[Held], nu.Nu]:
    """The body :func:`editor` runs over the item: the file shown, and a drop kept into it (:func:`~nuverse.entities.file.editing`)."""

    def edit(item: Held) -> nu.Nu:
        return editing(item, SHOWN, DROP, BAR, NOTE, empty=empty, filled=filled)

    return edit


def cell(kind: type[nuspace.Entity], *, accept: str, empty: str, filled: str) -> nu.Nu:
    """A whole single file cell: its file, drop zone and Config, for as long as it runs.

    Args:
        kind: The file kind it keeps its item as, eg :class:`~nuverse.entities.image.Image`.
        accept: What the drop zone takes, as the browser's ``accept``
            (``image/*``); "" takes any file.
        empty: The drop zone's prompt while the item holds no file.
        filled: Its prompt once it holds one.
    """
    first = ORDER >> BAR.hide() >> DROP.set_accept(accept)
    return nu.tree.strip_forms(editor(kept(kind), _edit(empty, filled), first=first))
