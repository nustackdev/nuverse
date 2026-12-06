"""The entity kinds nuverse ships: the primitives any cell keeps its findable data in.

One module each: the kind, a :class:`nuspace.Entity` named in full on the
class, ``nuverse.<Name>`` (eg ``nuverse.Text``), and ``ENTITY``, the
:class:`~nuspace.specs.EntitySpec` it registers with. The store keys by that
name, never by the module.

- :mod:`.text`: :class:`~.text.Text`, a string, found by its words.
- :mod:`.number`: :class:`~.number.Number`, a float, found within bounds.
- :mod:`.flag`: :class:`~.flag.Flag`, an on or off.
- :mod:`.date`: :class:`~.date.Date`, a day, found within bounds.
- :mod:`.row`: :class:`~.row.Row`, a table row, found by the words in its cells.
- :mod:`.file`: :class:`~.file.File`, a file in the blob store, found by its name and type.

Nothing here imports a kind: a cell's prog imports only the kinds its Cell
keeps. :func:`nuverse.extension` gathers the specs.
"""
