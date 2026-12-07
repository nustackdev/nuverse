"""Shared fixtures: a space's stores (Space, State, Web, Conn) held open across evaluations.

``store`` is in memory, its text index (``nuspace.Search``) a SQLite file
of the test's own, bound as every process of a space binds it. A test
module that sets ``STORES`` to backend names (``"memory"``, ``"sqlite"``)
runs each of its ``store`` tests once per name.
A module that sets ``SYSTEM = True`` gets ``/.init`` and the supervisor
installed in each store, as a space's init makes them: its demos put jobs
under the supervisor.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import pytest_asyncio
from _support.made import MADE, MADE_STORE

import nu
import nuspace
import nustd.kv
import nustd.search
from nu.lang import UNSET, ScalarQuery
from nuspace.kernel import seed_live
from nuspace.shapes.stores import SPACE_STORE, STATE_STORE
from nuspace.space.local.layout import STORES as PLACES
from nuspace.web.stores import CONN_STORE, WEB_STORE


if TYPE_CHECKING:
    from collections.abc import Callable


class _Hold(ScalarQuery):
    """Hands the ctx it runs in to ``opened``, then waits for ``done``.

    Inside ``nu.With(memory_navigator(...))`` that ctx has the whole stack
    bound, and it stays bound until ``done`` is set, so many terms can be
    evaluated against one in memory store.
    """

    def __init__(self, opened: asyncio.Future, done: asyncio.Event) -> None:
        super().__init__(nu.Literal(opened), nu.Literal(done))

    def _acompile(self, nid: int, children: tuple[Callable, ...]) -> Callable:
        opened, done = children

        async def athunk(rt: object) -> object:
            (await opened(rt)).set_result(rt.ctx)
            await (await done(rt)).wait()

        return athunk


@dataclass
class Store:
    """``run`` evaluates a term as is, ``read`` a reading term inside ``atomic``, a snapshot of each store it reads.

    ``do`` runs a term in one commit (``atomic``). ``read`` refuses a term
    that writes, so a test that says it reads does. ``made`` runs an op that
    sets ``into`` and reads it back.
    """

    ctx: nu.Context

    async def run(self, term: nu.Nu) -> object:
        value, _ = await nu.arun(term, self.ctx)
        return value

    async def read(self, term: nu.Nu) -> object:
        """``term``, a read, in a snapshot of each store it reads. A term that writes raises."""
        written = nu.tree.writes(term)
        if written:
            msg = f"read() got a term that writes {sorted(map(repr, written))[:3]}: use do()"
            raise AssertionError(msg)
        return await self.run(nustd.kv.atomic(term))

    async def do(self, term: nu.Nu) -> object:
        """``term`` in one commit: ``atomic``."""
        return await self.run(nustd.kv.atomic(term))

    async def made(self, term: nu.Nu) -> object:
        """Run ``term``, an op given ``id_into=MADE``, and read what it set there."""
        await self.run(term)
        return await self.run(MADE)

    async def installed(
        self, spec: object, parent: nu.StrArg = "root", name: object = UNSET
    ) -> str:
        """Run ``spec``'s install in ``parent`` and read the id it made."""
        await self.run(MADE.set(""))
        return await self.made(
            spec.install(spec, parent=parent, name=name, id_into=MADE, name_into=UNSET)
        )


def pytest_generate_tests(metafunc):
    """A module's ``STORES``, when it names any, parametrize every test using ``store``."""
    backends = getattr(metafunc.module, "STORES", ())
    if backends and "store" in metafunc.fixturenames:
        metafunc.parametrize("store", backends, indirect=True)


#: Every store of a space with the web device on, in the order they are made.
STORES_OF_A_SPACE = (SPACE_STORE, STATE_STORE, WEB_STORE, CONN_STORE)


def _navigators(backend: str, root: Path) -> tuple[nu.Nu, ...]:
    """Every store's navigator on one backend: in memory, or the space's sqlite files under ``root``."""
    if backend == "sqlite":
        for s in STORES_OF_A_SPACE:
            (root / PLACES[s.root].file).parent.mkdir(parents=True, exist_ok=True)
        return tuple(
            nustd.kv.sqlite_navigator(str(root / PLACES[s.root].file), tags=(s.root,))
            for s in STORES_OF_A_SPACE
        )
    return tuple(nustd.kv.memory_navigator(tags=(s.root,)) for s in STORES_OF_A_SPACE)


def init_stores() -> nu.Nu:
    """Every store's fixed containers, made where missing: one commit per store, then live's."""
    stores = (nustd.kv.atomic(s.init()) for s in STORES_OF_A_SPACE)
    return nu.Sequential(*stores, nustd.kv.atomic(seed_live()))


def _system() -> nu.Nu:
    """``/.init`` seeded, then the supervisor's install tree: what a space's init makes of them."""
    from nuspace.kernel.init import ensure
    from nuverse.system_planes import supervisor

    spec = supervisor.PLANE
    return ensure() >> spec.install(spec, parent=UNSET, name=UNSET, id_into=UNSET, name_into=UNSET)


@pytest_asyncio.fixture
async def store(request, tmp_path):
    loop = asyncio.get_running_loop()
    opened, done = loop.create_future(), asyncio.Event()
    navigators = _navigators(getattr(request, "param", "memory"), tmp_path / "space")
    index = nustd.search.sqlite(nuspace.Search, tmp_path / "search.db")
    bound = nu.With(*navigators, MADE_STORE, index, body=_Hold(opened, done))
    held = asyncio.create_task(nu.arun(bound))
    ctx = await opened
    held_store = Store(ctx)
    await held_store.run(init_stores())
    if getattr(request.module, "SYSTEM", False):
        await held_store.run(_system())
    yield held_store
    done.set()
    await held


@dataclass
class DiskStore(Store):
    """The same calls against the space's sqlite files, opened per evaluation. A few tests only."""

    path: str = ""

    async def run(self, term: nu.Nu) -> object:
        stack = nu.With(*_navigators("sqlite", Path(self.path)))
        value, _ = await nu.arun(nu.With(stack, body=term))
        return value


@pytest_asyncio.fixture
async def disk(tmp_path):
    held = DiskStore(ctx=None, path=str(tmp_path / "space"))
    await held.run(init_stores())
    return held
