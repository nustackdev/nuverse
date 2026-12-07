"""The Cells ``/`` inserts, one module each, by category.

- :mod:`.text`: prose and a table.
- :mod:`.media`: an image, a video, a sound or any file, a gallery of
  them, and a mic and a camera recording in place, kept as items of the
  file kinds (:mod:`nuverse.entities`).
- :mod:`.inputs`: one control each over a value in a cell's State.
- :mod:`.planes`: a new plane under the cell's own, and a link to it.
- :mod:`.agents`: a chat with a coding agent, a view on its agent plane.
- :mod:`.debugging`: lenses on the store.
- :mod:`.examples`: small programs showing what a cell can do.

A Cell is a view over State and entities: it reads and writes them by
address and exposes no data ops of its own. A Cell module is the cell's
real code, ``out()`` and the shapes it keeps its own state in, and its
``CELL``, registered with :func:`source` of the module as the cell's
prog: one import line, so a change to the code reaches every cell already
made from it.

Nothing here imports a Cell. A cell's prog imports only its own Cell, and
importing this package pulled in every other one with it, on whichever
thread loaded first: two cells loading on two threads deadlocked.
:func:`nuverse.extension` gathers the specs.
"""

from __future__ import annotations


__all__ = ["source"]


def source(module: str) -> str:
    """A cell's prog for the Cell in ``module``: one line, importing its ``out``."""
    return f"from {module} import out\n"
