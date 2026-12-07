"""Media Cells: an image, a video, a sound or any file, dropped in place, a gallery of them, and a mic and a camera recording in place.

Each keeps what it shows as items of a file kind (:mod:`nuverse.entities`):
an image cell an Image, a video cell a Video, an audio or mic cell an
Audio, a file cell and the gallery a File, a camera an Image or a Video by
its mode. The bytes are in the space's blob store. The single file Cells share
:mod:`._media`; the mic and camera Cells, whose takes read as uploads,
share :mod:`._capture` on top of it.
"""
