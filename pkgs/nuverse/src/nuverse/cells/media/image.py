"""An image cell: one image, dropped in place and shown in the viewer, kept live across tabs.

The image is a :class:`~nuverse.entities.image.Image` item of the cell's
own, unless its Config points it at another cell (:mod:`._media`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from nuspace.specs import CellSpec
from nuverse import installs

from ...entities.image import Image
from .. import source
from ._media import cell


if TYPE_CHECKING:
    import nu


__all__ = ["CELL", "out"]


def out() -> nu.Nu:
    """The image, its drop zone and Config, for as long as the cell runs."""
    return cell(
        Image, accept="image/*", empty="Drop an image", filled="Drop an image to replace it"
    )


CELL = CellSpec(
    "image",
    "Image",
    description="An image dropped in place, kept as a file in the blob store.",
    group="Media",
    icon="image",
    install=installs.cell(source(__name__)),
)
