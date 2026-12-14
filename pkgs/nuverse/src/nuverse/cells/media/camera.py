"""A camera cell: a photo or a video taken in place, kept as a file, live across tabs.

Its Config picks photo or video, kept in the cell's own state, and the
mode picks the kind the take is kept as: a photo an
:class:`~nuverse.entities.image.Image` item, a video a
:class:`~nuverse.entities.video.Video` item, the cell's own unless its
Config points it at another cell (:mod:`._capture`). Each mode keeps its
own take; switched, the cell shows the other mode's.

The kept photo or video shows above. A camera frame is as big as the
picture, so while there is one kept the camera stays out of the way behind a
"New photo" (or "New video") button; closed without a take, it goes back.
With nothing kept the camera shows at once.
"""

from __future__ import annotations

import nu
import nuspace
import nustd.kv
import nustd.ui
from nuspace.specs import CellSpec
from nuverse import installs

from ...entities.file import draw
from ...entities.image import Image
from ...entities.video import Video
from .. import source
from .._editing import editor, kept, setting
from ._capture import keep, order, parts, shown


__all__ = ["CELL", "MODE", "PARTS", "Shot", "out"]


MODES = [{"value": "photo", "label": "Photo"}, {"value": "video", "label": "Video"}]


class Shot(nu.Shape):
    """A camera cell's state: photo or video."""

    mode = nustd.kv.StrRef.slot()


#: The control: the kept take, the button that brings the camera back, the camera, the bar, a note.
PARTS = parts(
    nustd.ui.CameraCaptureRef.slot(size="sm", max_duration=300),
    between={"again": nustd.ui.ButtonRef.slot(label="New photo", variant="secondary", size="sm")},
)
AGAIN = PARTS.control.again

SHOWN = shown(PARTS)

#: Photo or video, under the editor's settings.
MODE = setting(
    "mode", "Mode", nustd.ui.SegmentedControlRef.slot(options=MODES, value="photo", size="sm")
)


def _mode(shot: Shot) -> nu.Str:
    """The cell's mode: video when it says so, else photo."""
    raw = nu.Str(shot.mode.fallback("photo"))
    return nu.Str(nu.If(raw == "video", "video", "photo"))


def _edit(item: Image | Video) -> nu.Nu:
    """The kept take shown, the camera out of its way while it is, and each take kept."""
    held = nu.Str(item.blob.fallback("")) != ""
    # Something kept: the camera waits behind the button. Nothing: the camera, at once.
    tucked = nu.IfDo(
        held,
        PARTS.take.hide() >> AGAIN.display(),
        AGAIN.hide() >> PARTS.take.display(),
    )
    show = draw(item, SHOWN) >> tucked

    def moved(event: nu.Nu) -> nu.Nu:
        # Closed (or kept and reset) with a take kept: back behind the button.
        return nu.IfDo(nu.Str(nu.Dict(event)["status"]) == "idle", tucked)

    return show >> nu.ParallelAsync(
        keep(item, PARTS),
        nu.ReactEvery(item.on_change(), show),
        nu.ReactEvery(AGAIN.on_click(), AGAIN.hide() >> PARTS.take.display()),
        nu.ReactEvery(PARTS.take.on_status(), moved),
    )


def _taken(shot: Shot, node: nu.Str) -> nu.Nu:
    """The take of the cell's mode at ``node`` edited: its Image in photo mode, its Video in video mode.

    Started again on the other mode's take whenever the mode changes.
    """
    by_mode = nu.let(
        lambda mode: nu.IfDo(
            nu.Str(mode) == "video", _edit(kept(Video)(node)), _edit(kept(Image)(node))
        ),
        mode=_mode(shot),
    )
    return nu.ReactLatest(shot.mode.on_change(), by_mode, initial=True)


def out() -> nu.Nu:
    """The camera, the kept take and Config, for as long as the cell runs."""
    shot = nuspace.Cell.from_entry(nuspace.Here.cell).state(Shot)

    def apply() -> nu.Nu:
        mode = _mode(shot)
        label = nu.If(mode == "video", "New video", "New photo")
        return MODE.set(mode) >> PARTS.take.set_mode(mode) >> AGAIN.set_label(label)

    first = order(PARTS, ("shown", "again", "take", "bar", "note")) >> AGAIN.hide() >> apply()
    return nu.tree.strip_forms(
        editor(
            lambda node: node,
            lambda node: _taken(shot, node),
            first=first,
            also=(
                nu.ReactEvery(MODE.on_change(), shot.mode.set(nu.ToStr(MODE))),
                nu.ReactEvery(shot.mode.on_change(), apply()),
            ),
        )
    )


CELL = CellSpec(
    "camera",
    "Camera",
    description="A photo or a video taken in place, kept as a file in the blob store.",
    group="Media",
    icon="camera",
    install=installs.cell(source(__name__)),
)
