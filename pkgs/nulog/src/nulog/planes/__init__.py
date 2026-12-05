"""The Log planes: a nulog store read live in a space, as nuspace Planes.

One root and three children, all reading the store the root's config names
(:mod:`.state`)::

    Log           what this is, the store's streams and series at a glance
      Messages    one stream, read off either end, filtered
      Metrics     one series over a window, charted from a sample
      Config    which store, how often, how much

- :mod:`.state`: the config, how a plane finds its root, how a cell
  follows the config and opens the store it names.
- :mod:`.bar`, :mod:`.overview`, :mod:`.messages`, :mod:`.metrics`,
  :mod:`.config`: the planes, as package code behind shim cells
  (:mod:`.cells`), so a fix reaches every Log plane already made.
- :mod:`.store`, :mod:`.reads`, :mod:`.fmt`, :mod:`.consts`: what the cells
  open, read and show: the store at the saved path, the bounded reads, the
  rows and tiles shaped from them, the knobs.

Needs nuspace: install ``nulog[space]``. ``import nulog`` never loads this.
"""

from __future__ import annotations

from nuspace.specs import CellSpec, PlaneSpec, WebOptions
from nuverse.progs.parallel import async_

from . import config, messages, metrics
from .cells import BAR, INTRO, OVERVIEW
from .state import ROOT


__all__ = ["PLANE"]


#: The planes under the root, in order.
CHILDREN = (messages.PLANE, metrics.PLANE, config.PLANE)

PLANE = PlaneSpec(
    ROOT,
    "Log",
    icon="database",
    description="A nulog store read live: log streams, metric series, and its config.",
    web=WebOptions(editable=True, width="board"),
    cells=(
        CellSpec("intro", "Intro", INTRO, classes=("web",)),
        CellSpec("bar", "Bar", BAR, classes=("web",)),
        CellSpec("overview", "Overview", OVERVIEW, classes=("web",)),
    ),
    planes=CHILDREN,
    group="Observe",
    prog=async_.SOURCE,
)
