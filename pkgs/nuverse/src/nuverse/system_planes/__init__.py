"""nuverse's system planes: dot-named autoseed specs, installed at every space's init.

- :mod:`.reactions`: ``/.reactions``, runs a plane when something changes.
- :mod:`.home`, :mod:`.search`, :mod:`.settings`: the web planes the
  ``home``, ``search`` and ``settings`` roles name (:mod:`.roles`), and
  search's ``/.searches`` folder.
- :mod:`.indexer`: ``/.home-indexer``, counts what is added for Home.
- :mod:`.pruner`: ``/.desk-pruner``, takes removed planes off every desk.
- :mod:`.supervisor`: ``/.supervisor``, restarts the planes it supervises
  when their runs end.

Each is a folder whose ``plane`` module holds its cells, their programs,
its install tree and its spec, ``PLANE`` (the supervisor and the reactions
split their ``shapes`` and ``ops`` out too). Its install tree adds it
under root, once per space, told to telemetry as made by the system: a
service plane through ``nuspace.kernel.init.install`` (booted through
``/.init``, except the searches folder), a role plane through
:mod:`.roles`. Its cells' progs are short shims naming the code here, so a
fix ships with the package. The reactions install before the indexer and
the pruner, which add a reaction each.

Nothing is imported here at module scope: a cell's shim imports only its own plane.
"""
