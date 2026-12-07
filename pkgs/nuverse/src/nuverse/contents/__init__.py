"""The entity kinds nuverse ships: what cells keep in their collections.

One module each: an :class:`~nuspace.Entity` named in full on the class,
``nuverse.<Name>``, and ``ENTITY``, the :class:`~nuspace.specs.EntitySpec`
it registers with. The store keys by that name, never by the module.

- :mod:`.file`: :class:`~.file.File`, a file in the blob store, found by its name and type.

Nothing here imports a kind: a cell's prog imports only the kinds its Cell
keeps. :func:`nuverse.extension` gathers the specs.
"""
