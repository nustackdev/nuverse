"""A video cell: one video, dropped in place and played, kept live across tabs.

The video is a :class:`~nuverse.entities.video.Video` item of the cell's
own, unless its Config points it at another cell (:mod:`._media`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from nuspace.specs import CellSpec
from nuverse import installs

from ...entities.video import Video
from .. import source
from ._media import cell


if TYPE_CHECKING:
    import nu


__all__ = ["CELL", "out"]


def out() -> nu.Nu:
    """The video, its drop zone and Config, for as long as the cell runs."""
    return cell(Video, accept="video/*", empty="Drop a video", filled="Drop a video to replace it")


CELL = CellSpec(
    "video",
    "Video",
    description="A video dropped in place, kept as a file in the blob store.",
    group="Media",
    icon="video",
    install=installs.cell(source(__name__)),
)
