"""The content kinds nuverse ships: the primitives any cell keeps its findable data in.

One module each: a data Shape, its :class:`~nuspace.shapes.content.Content`, named in
full on the class, ``nuverse.<Name>`` (the class less ``Content``), eg
``nuverse.Text``, and ``CONTENT``, the :class:`~nuspace.specs.ContentSpec` it
registers with. The store keys by that name, never by the module.

- :mod:`.text`: :class:`~.text.TextContent`, a string, found by its words.
- :mod:`.number`: :class:`~.number.NumberContent`, a float, found within bounds.
- :mod:`.flag`: :class:`~.flag.FlagContent`, an on or off.
- :mod:`.date`: :class:`~.date.DateContent`, a day, found within bounds.
- :mod:`.row`: :class:`~.row.RowContent`, a table row, found by the words in its cells.
- :mod:`.file`: :class:`~.file.FileContent`, a file in the blob store, found by its name and type.

Nothing here imports a kind: a cell's prog imports only the kinds its Cell
keeps. :func:`nuverse.extension` gathers the specs.
"""
