"""nuverse: the extensions a space offers out of the box.

- :mod:`.planes`: what ``+`` creates: the empty plane first, then
  ``quickstart``, ``jobs``, ``runs``, ``workers``, ``planes``.
- :mod:`.progs`: what a plane runs over its children, named progs
  (``parallel.async``, ``parallel.multiproc``) and the blocks they are
  built from.
- :mod:`.system_planes`: dot-named autoseed specs (``.reactions``,
  ``.home``, ``.search``, ``.settings``, ``.home-indexer``,
  ``.desk-pruner``, ``.supervisor``).
- :mod:`.cells`: what ``/`` inserts, one module each, by category:
  prose, agents, media, inputs, planes, items, lenses, examples.
- :mod:`.agents`: a coding agent run on a headless plane, which the
  agents cells view.
- :mod:`.contents`: the content kinds the Cells keep their findable data
  in, Text, Number, Flag, Date, Row and File.

nuspace finds this package through the ``nuspace.extensions`` entry point,
which names :func:`extension`. Nothing is imported here at module scope:
workers import cell programs, and a program never needs the registry.
"""

from __future__ import annotations

from typing import TYPE_CHECKING


if TYPE_CHECKING:
    from nuspace.specs import Extension


__all__ = ["extension"]


def extension() -> Extension:
    """Every nuverse Plane, Cell and content kind, as one extension.

    Each spec lives beside its code, ``PLANE``, ``CELL`` or ``CONTENT`` in
    its module, gathered here in order: Planes as the picker lists them
    (the empty plane first; dot-named system ones hidden from it, last,
    the reactions before the indexer and the pruner, which add a reaction),
    Cells as the ``/`` menu does, kinds as the search form does.
    """
    from nuspace.specs import Extension

    from .cells.agents import chat
    from .cells.debugging import (
        cell_content_lens,
        cell_lens,
        lens,
        plane_content_lens,
        plane_lens,
        space_content_lens,
    )
    from .cells.examples import converter, password, ticker
    from .cells.inputs import (
        checkbox,
        date_picker,
        number_input,
        select,
        slider,
        switch,
        text_input,
    )
    from .cells.items import item, item_picker, items
    from .cells.media import audio, camera, file, gallery, image, mic, video
    from .cells.planes import plane
    from .cells.text import table, text_editor
    from .contents import date, flag, number, row, text
    from .contents import file as file_kind
    from .planes import empty, jobs, planes, quickstart, runs, workers
    from .system_planes.home import plane as home
    from .system_planes.indexer import plane as indexer
    from .system_planes.pruner import plane as pruner
    from .system_planes.reactions import plane as reactions
    from .system_planes.search import plane as search
    from .system_planes.settings import plane as settings
    from .system_planes.supervisor import plane as supervisor

    cells = (
        text_editor,
        table,
        chat,
        image,
        video,
        audio,
        file,
        gallery,
        mic,
        camera,
        text_input,
        number_input,
        slider,
        switch,
        checkbox,
        select,
        date_picker,
        plane,
        item,
        items,
        item_picker,
        lens,
        plane_lens,
        cell_lens,
        space_content_lens,
        plane_content_lens,
        cell_content_lens,
        ticker,
        password,
        converter,
    )
    system = (reactions, home, search, settings, indexer, pruner, supervisor)
    return Extension(
        planes=tuple(m.PLANE for m in (empty, quickstart, jobs, runs, workers, planes, *system)),
        cells=tuple(m.CELL for m in cells),
        contents=tuple(m.CONTENT for m in (text, number, flag, date, row, file_kind)),
    )
