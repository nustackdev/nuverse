"""nuverse's system planes: dot-named autoseed specs, installed at every space's init.

- :mod:`.supervisor`: ``/.supervisor``, restarts the planes it supervises
  when their runs end.

Each is a folder with its own ``shapes`` (its state, in its plane's state),
``ops`` and ``plane`` (its cells, their driver, its install tree and its
spec, ``PLANE``). Its install tree adds it under root, once per space, and
boots it through ``/.init`` (``nuspace.system.install``), told to telemetry
as made by the system. Its cells' progs are short shims naming the code
here, so a fix ships with the package.

Nothing is imported here at module scope: a cell's shim imports only its own plane.
"""
