"""The ``lists`` Plane: numbered cells on each kind of List, nested under one plane.

Each child is a List line with one viewport or arrangement switch apart,
so each can be scrolled and checked on its own:

- **Short**: a :class:`~nuverse.plane.ListPlane` of :data:`SHORT` cells,
  every cell drawn.
- **Lazy**: :class:`LazyList`, a lazy List that follows its end, of
  :data:`LONG` cells: older cells load at the top edge, every loaded cell
  mounted.
- **Virtualized**: :class:`VirtualList`, every one of :data:`LONG` cells
  shipped and running, only those near the view mounted.

Every cell runs :data:`CELL`: its number, read from its own name, and a
few lines more on some, so the heights vary.
"""

from __future__ import annotations

from nuspace.specs import PlaneSpec
from nuverse import installs
from nuverse.plane import DocPlane, ListPlane, viewport
from nuverse.plane.executors import web


__all__ = ["CELL", "INTRO", "LONG", "PLANE", "SHORT", "LazyList", "VirtualList", "cell_name"]


class LazyList(ListPlane, viewport.Follow):
    """A ListPlane that loads a window from its end and grows it at the edges."""

    lazy = True
    executor = web.lazy_list()


class VirtualList(ListPlane, viewport.Virtualize):
    """A ListPlane that mounts only the cells near the view."""


#: How many cells the short List holds.
SHORT = 30

#: How many cells the long Lists hold.
LONG = 1000


def cell_name(n: int) -> str:
    """The name of the n-th cell, from 1: ``n0001``."""
    return f"n{n:04d}"


CELL = """\
import nu
import nustd.ui
import nuspace

text = nustd.ui.MarkdownRef("text")
me = nuspace.Cell.from_entry(nuspace.Here.cell)


def draw(name):
    # Numbered from the cell's own name: n0042 reads #42, with n % 3 lines more.
    n = nu.int(nu.Str(name)[1:])
    return text.set("`#" + nu.str(n) + "` A numbered cell." + "\\n\\nOne line more." * (n % 3))


out = nu.let(draw, name=nuspace.atomic(me.entry().name)) >> nu.ForeverDo(nu.Delay(3600.0))
"""


INTRO = '''\
import nu
import nustd.ui

TEXT = """\\
### Lists

Numbered cells on each kind of List, each a plane nested under this one.

- **Short**: a few cells, every one drawn.
- **Lazy**: a thousand cells from the end, older ones loaded as you scroll up.
- **Virtualized**: a thousand cells, all running, only those near the view mounted.
"""

out = nustd.ui.MarkdownRef("intro").set(TEXT) >> nu.ForeverDo(nu.Delay(3600.0))
'''


def _cells(count: int) -> tuple[installs.Cell, ...]:
    return tuple(installs.Cell(cell_name(n), CELL) for n in range(1, count + 1))


_SHORT = PlaneSpec(
    "lists_short",
    "Short",
    group="Demos",
    icon="list",
    description="A few numbered cells, every one drawn.",
    install=installs.plane(ListPlane, cells=_cells(SHORT)),
)

_LAZY = PlaneSpec(
    "lists_lazy",
    "Lazy",
    group="Demos",
    icon="list-end",
    description="A thousand numbered cells, loaded from the end as you scroll up.",
    install=installs.plane(LazyList, cells=_cells(LONG)),
)

_VIRTUAL = PlaneSpec(
    "lists_virtual",
    "Virtualized",
    group="Demos",
    icon="list-video",
    description="A thousand numbered cells, all running, only those near the view mounted.",
    install=installs.plane(VirtualList, cells=_cells(LONG)),
)


PLANE = PlaneSpec(
    "lists",
    "Lists",
    group="Demos",
    icon="list-tree",
    description="Numbered cells on a short, a lazy and a virtualized List.",
    install=installs.plane(DocPlane, cells=(("intro", INTRO),), planes=(_SHORT, _LAZY, _VIRTUAL)),
)
