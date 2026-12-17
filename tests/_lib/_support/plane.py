"""A plane prog run on a tab with no socket: the harness the plane tests share.

A line's prog runs as plane ``p``'s, inside a run of ``p`` (``Here`` bound
as the kernel binds it), on a store, with a :class:`Tab` bound as the
Session: what the prog paints is the frames the tab kept (a List's ids
applied op by op, as the browser applies them), what the browser sends is
a notify fired by hand.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import TYPE_CHECKING

import nu
import nuspace
from _support.made import MADE
from nuspace.kernel.here import inside
from nuspace.shapes import Space
from nuspace.web.refs.plane.arrangement import NEAR_EDGE
from nuspace.web.refs.plane.viewport import FOLLOW
from nustd.ui.core import OP_NOTIFY, Frame, WsSession
from nustd.ui.core.session import Session


if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable


#: Twice the time a pass takes on a loaded machine; met early, it costs nothing.
SLOW = 10.0

#: A cell that does nothing.
SRC = "def out():\n    return nu.Noop()\n"


def env(slot: str = "left") -> dict:
    """The env nav gives the run of ``p`` in ``slot``."""
    return {"web": {"sid": "tab-1", "slot": slot, "plane": "p"}}


def at(run: str, slot: str = "left") -> tuple[str, ...]:
    """Where ``p``'s PlaneRef sits in ``slot`` for ``run``."""
    return ("shell", "ui", slot, run, "p")


def applied(held: list[str], op: str, w: dict) -> list[str]:
    """One List op applied as the browser applies it (``nuspace``'s wire contract)."""
    if op == "clear":
        return []
    ids = list(w["ids"])
    kept = [i for i in held if i not in ids]
    if op == "remove":
        return kept
    after = w["after"]
    spot = 0 if after == "" else kept.index(after) + 1
    return kept[:spot] + ids + kept[spot:]


class Tab(WsSession):
    """A tab with no socket: frames kept in order, events fired by hand, reads answered by none.

    One run draws on it (``run``, set by :func:`running`); every read is of
    one slot's PlaneRef.
    """

    def __init__(self) -> None:
        super().__init__(ws=None)
        self.frames: list[Frame] = []
        self.run = ""

    async def send(self, frame: Frame) -> None:
        self.frames.append(frame)

    def mine(self, f: Frame, slot: str) -> bool:
        return tuple(f.ref) == at(self.run, slot)

    def event(self, slot: str, event: str, **fields: object) -> None:
        """One PlaneRef event, as the browser emits it."""
        payload = {"event": event, **fields}
        self._dispatch(Frame(OP_NOTIFY, ref=at(self.run, slot), payload=payload))

    def near(self, edge: str, slot: str = "left") -> None:
        """The view came near ``edge`` of what the browser holds: one ``arrangement.near_edge``."""
        self.event(slot, NEAR_EDGE, edge=edge)

    def writes(self, slot: str = "left") -> list[dict]:
        return [f.payload for f in self.frames if f.op == "write" and self.mine(f, slot)]

    def props(self, slot: str = "left") -> dict:
        """The PlaneRef's props as the browser holds them: every write merged, by key."""
        out: dict = {}
        for w in self.writes(slot):
            out |= w
        return out

    def follows(self, slot: str = "left") -> list[dict]:
        """The follow commands sent, in order."""
        return [f.payload for f in self.frames if f.op == FOLLOW and self.mine(f, slot)]

    def sent(self, op: str) -> list[dict]:
        return [f.payload for f in self.frames if f.op == op]

    def ops(self, slot: str = "left") -> list[tuple[str, dict]]:
        """A List's ops in order: ``(insert|remove|clear, payload)``."""
        names = {"arrangement.insert", "arrangement.remove", "arrangement.clear"}
        return [
            (f.op.split(".")[1], f.payload)
            for f in self.frames
            if f.op in names and self.mine(f, slot)
        ]

    def ids(self, slot: str = "left") -> list[str] | None:
        """A List's ids as the browser holds them; None before its first op."""
        held: list[str] | None = None
        for op, w in self.ops(slot):
            held = applied(held or [], op, w)
        return held

    def since(self, n: int, slot: str = "left") -> list[str]:
        """The names of a List's ops from op ``n`` on."""
        return [op for op, _ in self.ops(slot)[n:]]

    def hears(self, event: str, slot: str = "left") -> bool:
        return (at(self.run, slot), event) in self._watching

    async def heard(self, event: str, slot: str = "left") -> None:
        """Until the prog listens to ``event``: the browser sends nothing before."""
        await until(lambda: self.hears(event, slot))


async def until(ok: Callable[[], object]) -> None:
    """Until ``ok()`` holds; fails after :data:`SLOW`."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + SLOW
    while not ok():
        assert loop.time() < deadline, "timed out"
        await asyncio.sleep(0.02)


async def do(store, term: nu.Nu) -> object:
    return await store.run(nuspace.atomic(term))


async def started(store) -> str:
    """A started Run of ``p``, its attempt begun so its children may begin: its id."""
    r = await store.made(nuspace.atomic(nuspace.run.add(nuspace.Cell.from_id("p"), into=MADE)))
    await do(store, nuspace.run.start(r))
    await store.made(nuspace.atomic(nuspace.run.begin(r, version=1, ran="", into=MADE)))
    return r


async def attempts(store, run: str) -> dict[str, dict]:
    """Each child Run of ``run`` by cell: ``{id, attempt, state, started_at}``, ``attempt`` ``""`` before one began."""
    kids = await store.read(Space.runs[run].children.extract()) or {}
    out = {}
    for c, r in kids.items():
        row = Space.runs[r]
        out[c] = {
            "id": r,
            "attempt": await store.read(row.attempt.fallback("")),
            "state": await store.read(row.state.fallback("")),
            "started_at": await store.read(row.started_at.fallback(None)),
        }
    return out


@contextlib.asynccontextmanager
async def running(
    store, run: str, prog: nu.Nu, tab: Tab | None, slot: str | None = "left"
) -> AsyncIterator[asyncio.Task]:
    """``prog`` as ``p``'s, in ``slot`` on ``tab`` (no slot: headless, nothing bound), until the block ends."""
    held = inside(prog, cell=nuspace.Cell.from_id("p"), run=run, env=env(slot) if slot else {})
    if tab is not None:
        tab.run = run
    ctx = store.ctx if tab is None else store.ctx.bind(Session, tab)
    task = asyncio.create_task(nu.arun(held, ctx))
    try:
        yield task
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def ran(store, run: str, want: list[str]) -> list[str]:
    """The cells with a child Run under ``run`` that began an attempt, once they are ``want`` or the wait is over."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + SLOW
    while True:
        got = sorted(c for c, a in (await attempts(store, run)).items() if a["attempt"])
        if got == sorted(want) or loop.time() > deadline:
            return got
        await asyncio.sleep(0.05)
