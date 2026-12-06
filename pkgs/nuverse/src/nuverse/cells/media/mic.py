"""A mic cell: a sound recorded in place, kept as a file entity and played with its waveform, live across tabs.

The recording is a :class:`~nuverse.entities.file.File` item: the
cell's own ``value`` unless its Config points it elsewhere (:mod:`._capture`).
The kept sound plays above; the recorder sits under it, ready for the next
take, which replaces the kept one once it is stopped.
"""

from __future__ import annotations

import nu
import nustd.ui
from nuspace.specs import CellSpec
from nuverse import installs

from ...entities.file import File, draw
from .. import source
from .._editing import Edited, editor
from ._capture import keep, order, parts, shown


__all__ = ["CELL", "PARTS", "out"]


#: The control: the kept sound, the recorder, the bar while a take goes up, a note.
PARTS = parts(nustd.ui.MicCaptureRef.slot(size="sm", max_duration=600))

SHOWN = shown(PARTS)


def _edit(edited: Edited[File]) -> nu.Nu:
    """The kept sound shown, and each take kept as the item."""
    item = edited.item
    show = draw(item, SHOWN)
    return show >> nu.ParallelAsync(keep(edited, PARTS), nu.ReactEvery(item.on_change(), show))


def out() -> nu.Nu:
    """The recorder, the kept sound and Config, for as long as the cell runs."""
    first = order(PARTS, ("shown", "take", "bar", "note"))
    return editor(File, _edit, first=first)


CELL = CellSpec(
    "mic",
    "Microphone",
    description="A sound recorded in place, kept as a file entity in the blob store.",
    group="Media",
    icon="mic",
    install=installs.cell(source(__name__)),
)
