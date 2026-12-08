"""Ready-made brackets: store (kv navigator) and store_ro (its read-only twin)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
import nustd
from nu.lang import UNSET, Unset


if TYPE_CHECKING:
    from nu.lang import StrArg


__all__ = ["store", "store_ro"]


#: The temp mount store_ro keeps its secondary's state in, when not given a path.
_SECONDARY = nustd.fs.FsRef("nulog-sec")


def store(path: str) -> nu.With:
    """A bracket providing the RocksDB nulog at ``path``: Codec + Observer + storage + Navigator.

    Always on disk, so the Log planes can read it from a space while this
    process writes. Every ``nulog.getLogger(...)`` / ``.info()`` /
    ``nulog.observe()`` / ``nulog.messages.tail()`` / ... inside the body
    reads and writes through it.
    """
    return nustd.kv.rocksdb_navigator(path)


def store_ro(path: str, *, secondary_path: StrArg | Unset = UNSET) -> nu.With:
    """Read-only Navigator over the RocksDB nulog at ``path``, secondary mode.

    Always opens as a RocksDB secondary instance that catches up with the
    primary in the background, so a live DB another process is writing is
    safe to read. ``secondary_path`` left out, the secondary keeps its state
    in a fresh temp dir, removed when the bracket closes; pass a path (or a
    term yielding one) to control its lifetime.
    """
    if secondary_path is not UNSET:
        return nustd.kv.rocksdb_navigator(path, read_only=True, secondary_path=secondary_path)
    return nu.With(
        nustd.fs.tmp(tag=_SECONDARY, prefix="nulog-sec-"),
        nustd.kv.rocksdb_navigator(path, read_only=True, secondary_path=_SECONDARY.where()),
    )
