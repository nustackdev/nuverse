"""``nuverse.system_planes.pruner``: the desk pruner, at ``/.desk-pruner``: takes removed planes off every desk.

- :mod:`.plane`: the pass, its state (:class:`~.plane.Pruner`), the install
  tree and the spec (:data:`~.plane.PLANE`, a dot-named autoseed spec).
"""

from .plane import NAME, PATH, PLANE, Pruner, install, pruner


__all__ = ["NAME", "PATH", "PLANE", "Pruner", "install", "pruner"]
