"""The ``data`` Plane: Owlbridge Coffee Roasters, a small shop's numbers as a live space.

Two years of a made up coffee roaster (beans, a subscription, gear, wholesale
to cafes) as three tables in the root's state, a stream selling into them as
you watch, and an importer loading the exports dropped in its inbox. Every
dashboard is a page of small programs over those tables: revenue, funnel,
cohorts, customers with a page each, the catalog as a sheet, a forecast with
what-ifs, a cell per metric, a million web events queried as you type.

- :mod:`.shop`, :mod:`.gen`: the shop and its seeded history, plain data.
- :mod:`.calc`: every view, plain numpy over the tables.
- :mod:`.kit`: the store, the shards and the reads over them, where pages are, the jobs.
- :mod:`.jobs`: the stream and the importer, each a headless job.
- :mod:`.views`, :mod:`.imports`: what the cells show that is not a view of the tables.
- :mod:`.cells`, :mod:`.pages`: every page's cells, as sources.
"""

from __future__ import annotations

from nuspace.specs import PlaneSpec
from nuverse import installs
from nuverse.progs import parallel

from .. import bases
from . import cells, pages


__all__ = ["PLANE", "SPEC"]


#: The name the root's spec registers under: one Owlbridge per space, found
#: as the newest plane made from it. Spelled out so no module reads the
#: registry while it loads, and kept here, not in :mod:`.kit`, so loading the
#: extension does not import numpy (the ``data`` extra).
SPEC = "nudemos.data"


PLANE = PlaneSpec(
    "data",
    "Owlbridge",
    group="Demos",
    icon="chart-line",
    description="Owlbridge Coffee Roasters: a shop's numbers, live, every chart a cell.",
    install=bases.once(
        SPEC,
        installs.plane(
            parallel.serve.async_.SOURCE,
            cells=cells.ROOT,
            planes=pages.PAGES,
            width="board",
            name="Owlbridge",
        ),
    ),
)
