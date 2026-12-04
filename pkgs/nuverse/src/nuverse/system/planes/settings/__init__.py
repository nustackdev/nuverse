"""``nuverse.system.planes.settings``: the space's own settings plane, the one the ``settings`` role names.

- :mod:`.plane`: its cell, the install tree and the spec (:data:`~.plane.PLANE`,
  a dot-named autoseed spec).
"""

from .plane import PLANE, install


__all__ = ["PLANE", "install"]
