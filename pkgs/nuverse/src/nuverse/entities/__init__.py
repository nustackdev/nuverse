"""The Entity kinds nuverse ships: what cells keep in their collections.

One module each: an :class:`~nuspace.Entity` named in full on the class,
``nuverse.<Name>``, and ``ENTITY``, the :class:`~nuspace.specs.EntitySpec`
it registers with. The store keys by that name, never by the module.

- :mod:`.file`: :class:`~.file.File`, any file in the blob store, found by
  its name and type, and what the four file kinds share.
- :mod:`.image`: :class:`~.image.Image`, an image.
- :mod:`.video`: :class:`~.video.Video`, a video.
- :mod:`.audio`: :class:`~.audio.Audio`, a sound.

Each declares its own slots: no kind inherits another. Nothing here imports
a kind: a cell's prog imports only the kinds its Cell keeps.
:func:`nuverse.extension` gathers the specs.
"""
