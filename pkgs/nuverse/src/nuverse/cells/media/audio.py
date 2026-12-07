"""An audio cell: one sound, dropped in place and played with its waveform, kept live across tabs.

The sound is a :class:`~nuverse.entities.audio.Audio` item of the cell's
own, unless its Config points it at another cell (:mod:`._media`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from nuspace.specs import CellSpec
from nuverse import installs

from ...entities.audio import Audio
from .. import source
from ._media import cell


if TYPE_CHECKING:
    import nu


__all__ = ["CELL", "out"]


def out() -> nu.Nu:
    """The sound, its drop zone and Config, for as long as the cell runs."""
    return cell(Audio, accept="audio/*", empty="Drop a sound", filled="Drop a sound to replace it")


CELL = CellSpec(
    "audio",
    "Audio",
    description="A sound dropped in place, kept as a file in the blob store.",
    group="Media",
    icon="audio-lines",
    install=installs.cell(source(__name__)),
)
