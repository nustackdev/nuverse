"""A mic cell: a sound recorded in place, kept as a sound in the blob store and played with its waveform, live across tabs.

The recording is a :class:`~nuverse.entities.audio.Audio` item of the cell's
own, unless its Config points it at another cell (:mod:`._capture`).
The kept sound plays above; the recorder sits under it, ready for the next
take, which replaces the kept one once it is stopped.
"""

from __future__ import annotations

import nu
import nustd.ui
from nuspace.specs import CellSpec
from nuverse import installs

from ...entities.audio import Audio
from ...entities.file import draw
from .. import source
from .._editing import editor, kept
from ._capture import keep, order, parts, shown


__all__ = ["CELL", "PARTS", "out"]


#: The control: the kept sound, the recorder, the bar while a take goes up, a note.
PARTS = parts(nustd.ui.MicCaptureRef.slot(size="sm", max_duration=600))

SHOWN = shown(PARTS)


def _edit(item: Audio) -> nu.Nu:
    """The kept sound shown, and each take kept into the item."""
    show = draw(item, SHOWN)
    return show >> nu.ParallelAsync(keep(item, PARTS), nu.ReactEvery(item.on_change(), show))


def out() -> nu.Nu:
    """The recorder, the kept sound and Config, for as long as the cell runs."""
    first = order(PARTS, ("shown", "take", "bar", "note"))
    return nu.tree.strip_forms(editor(kept(Audio), _edit, first=first))


CELL = CellSpec(
    "mic",
    "Microphone",
    description="A sound recorded in place, kept as a file in the blob store.",
    group="Media",
    icon="mic",
    install=installs.cell(source(__name__)),
)
