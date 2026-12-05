"""``nuverse.system_planes.search``: content search, its viewer the ``search`` role names, and the searches folder.

- :mod:`.plane`: a search (:func:`~.plane.search`), the walk, the viewer's
  cells, the install tree and the spec (:data:`~.plane.PLANE`, a dot-named
  autoseed spec).
"""

from .plane import PLANE, SEARCHES, Hit, Search, folder, install, search


__all__ = ["PLANE", "SEARCHES", "Hit", "Search", "folder", "install", "search"]
