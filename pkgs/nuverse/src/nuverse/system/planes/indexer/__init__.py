"""``nuverse.system.planes.indexer``: the home indexer, at ``/.home-indexer``: counts what is added, by day, for Home.

- :mod:`.plane`: the pass, its state (:class:`~.plane.Index`), the install
  tree and the spec (:data:`~.plane.PLANE`, a dot-named autoseed spec).
"""

from .plane import NAME, PATH, PLANE, Index, index, install


__all__ = ["NAME", "PATH", "PLANE", "Index", "index", "install"]
