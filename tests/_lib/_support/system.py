"""System planes in tests: found by name under root, installed as their specs install them, and their own programs run as their cells run them.

A system plane's id is minted, so a test asks for it by its name under
root. A program that reads its own plane (``nuspace.Cell.from_entry(nuspace.Here.cell).parent()``) runs inside
a cell run; a test runs it with :class:`~nuspace.kernel.here.Here` bound to that
plane. The service planes boot through ``/.init``, so their installs here
seed it first (``init.ensure``, idempotent).
"""

from __future__ import annotations

import nu
from nuspace import Cell
from nuspace.kernel import init
from nuspace.kernel.here import inside
from nuspace.kernel.init import plane_named
from nuspace.shapes import ROOT
from nuspace.specs import registered_name
from nuspace.web.server.driver import ensure_favorites
from nuverse.system_planes import roles
from nuverse.system_planes.home import plane as home
from nuverse.system_planes.indexer import plane as indexer
from nuverse.system_planes.pruner import plane as pruner
from nuverse.system_planes.search import plane as search
from nuverse.system_planes.settings import plane as settings


__all__ = [
    "as_indexer",
    "catch_up",
    "install",
    "install_favorites",
    "install_indexer",
    "install_pruner",
    "install_roles",
    "install_searches",
    "named",
]


async def named(store, name: str) -> str:
    """The id of root's child named ``name``, ``""`` when there is none."""
    return await store.read(plane_named(name))


def install_roles() -> nu.Nu:
    """Home, search and settings, each where its role finds none: the role half of their install trees."""
    return nu.Sequential(
        home.install(),
        roles.install(
            search.ROLE,
            search.NAME,
            search.ICON,
            search.CELLS,
            spec=registered_name(search.PLANE),
        ),
        settings.install(),
    )


def install_searches() -> nu.Nu:
    """The searches folder where missing."""
    return search.install_searches()


def install_favorites() -> nu.Nu:
    """The Favorites desk, once per space: what web's own init makes."""
    return ensure_favorites()


def install_indexer() -> nu.Nu:
    """``/.init`` where missing, then the indexer's install tree."""
    return init.ensure() >> indexer.install()


def install_pruner() -> nu.Nu:
    """``/.init`` where missing, then the pruner's install tree."""
    return init.ensure() >> pruner.install()


def install() -> nu.Nu:
    """Every web plane a space's init makes, but the reactions: roles, searches, indexer, pruner, Favorites."""
    return (
        install_roles()
        >> install_searches()
        >> install_indexer()
        >> install_pruner()
        >> install_favorites()
    )


async def as_indexer(store, term: nu.Nu) -> object:
    """``term`` run as the home indexer's cell runs it: its plane made where missing, Here bound."""
    await store.run(install_indexer())
    plane = await named(store, indexer.NAME)
    # Its own main cell: ``Cell.from_entry(Here.cell).parent()``, its plane, is all the pass reads.
    return await store.run(inside(term, cell=Cell.from_entry(ROOT, plane) / "main"))


async def catch_up(store, **kwargs: int) -> None:
    """One indexer pass, as its cell runs it. ``kwargs``: :func:`~nuverse.system_planes.indexer.plane.catch_up`'s."""
    await as_indexer(store, indexer.catch_up(**kwargs))
