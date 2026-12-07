"""A file cell: any one file, dropped in place, to open or save, kept live across tabs.

The file is a :class:`~nuverse.entities.file.File` item of the cell's
own, unless its Config points it at another cell (:mod:`._media`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from nuspace.specs import CellSpec
from nuverse import installs

from ...entities.file import File
from .. import source
from ._media import cell


if TYPE_CHECKING:
    import nu


__all__ = ["CELL", "out"]


def out() -> nu.Nu:
    """The file, its drop zone and Config, for as long as the cell runs."""
    return cell(File, accept="", empty="Drop a file", filled="Drop a file to replace it")


CELL = CellSpec(
    "file",
    "File",
    description="Any file dropped in place, kept as a file in the blob store.",
    group="Media",
    icon="file",
    install=installs.cell(source(__name__)),
)
