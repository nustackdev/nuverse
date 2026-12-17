"""The agent terms: add, ask, cancel, answer, installed, over an agent plane's state."""

from __future__ import annotations

import shutil
import subprocess
import sys

import pytest
from _support.made import MADE

import nu
import nuspace
from nuspace.errors import Missing, Refused
from nuspace.kernel.records import end_run
from nuspace.shapes import Space
from nuverse import agents
from nuverse.agents import terms
from nuverse.agents.owner import owner_live
from nuverse.planes import agent as agent_plane
from nuverse.progs import parallel


async def _plane(store, **kw) -> str:
    return await store.made(agents.add("claude", "/srv/repo", into=MADE, **kw))


async def _live(store, plane: str) -> list[str]:
    ids = Space.run_indexes.live_by_node[plane].ids
    return await store.read(nu.If(ids.exists(), nu.list(ids.keys()), []))


async def test_add_makes_a_headless_asleep_plane_with_its_spec(store):
    p = await _plane(store, system_prompt="be brief")
    row = await store.read(Space.nodes[p].extract())
    assert (row["spec"], row["prog"]) == ("nuverse.agent", parallel.once.async_.SOURCE)
    # Named by its install: the agent plane has no own name, so its id.
    assert await store.read(nuspace.cell.title(nuspace.Cell.from_id(p))) == p
    cells = await store.read(Space.indexes.by_name[p].ids.extract())
    assert list(cells) == ["engine"]
    assert await store.read(Space.nodes[cells["engine"]].prog) == agent_plane.ENGINE
    spec = agents.spec(p)
    held = nu.Dict.of(agent=spec.agent, cwd=spec.cwd, system_prompt=spec.system_prompt)
    assert await store.read(held) == {
        "agent": "claude",
        "cwd": "/srv/repo",
        "system_prompt": "be brief",
    }
    s = agents.session(p)
    assert await store.read(nu.Dict.of(status=s.status, owner=s.owner, sid=s.session_id)) == {
        "status": "asleep",
        "owner": "",
        "sid": "",
    }
    assert await store.read(nu.list(agents.asks(p).prompts.keys())) == []
    assert await store.read(nu.list(agents.trace(p).entries.keys())) == []
    assert await _live(store, p) == []


async def test_add_refuses_an_unknown_agent_and_a_relative_cwd(store):
    with pytest.raises(ValueError, match="no agent preset"):
        await store.run(agents.add("gpt", "/srv"))
    with pytest.raises(ValueError, match="absolute"):
        await store.run(agents.add("claude", "repo"))


async def test_ask_appends_and_wakes_an_asleep_plane(store):
    p = await _plane(store)
    await store.run(agents.ask(p, "why does it flake?", by="user"))
    keys = await store.read(nu.list(agents.asks(p).prompts.keys()))
    assert len(keys) == 1
    prompt = await store.read(agents.asks(p).prompts[keys[0]])
    assert (prompt["text"], prompt["by"]) == ("why does it flake?", "user")
    assert isinstance(prompt["at"], int)
    runs = await _live(store, p)
    assert len(runs) == 1
    assert await store.read(Space.runs[runs[0]].by) == "nuverse.agents"


async def _engine_attempt(store, r: str, cell: str, ran: str) -> tuple[str, str]:
    """The engine cell's child Run under ``r`` and a new attempt begun on it, as the plane's prog does."""
    child = await store.made(nuspace.atomic(nuspace.run.ensure_child(r, cell, into=MADE)))
    attempt = await store.made(
        nuspace.atomic(nuspace.run.begin(child, version=1, ran=ran, into=MADE))
    )
    return child, attempt


async def _begun(store, r: str) -> str:
    """The plane's own Run begun, as its body begins it: its attempt."""
    return await store.made(nuspace.atomic(nuspace.run.begin(r, version=1, ran="", into=MADE)))


async def test_ask_leaves_a_live_owner_alone_and_wakes_past_a_dead_one(store):
    p = await _plane(store)
    r = await store.made(nuspace.atomic(nuspace.run.add(nuspace.Cell.from_id(p), into=MADE)))
    await _begun(store, r)
    # The engine cell's attempt owns it: its child Run and the attempt.
    cell = await store.read(Space.indexes.by_name[p].ids["engine"])
    child, attempt = await _engine_attempt(store, r, cell, "")
    await store.do(agents.session(p).owner.set(f"{child}|{attempt}"))
    await store.run(agents.ask(p, "one"))
    await store.run(agents.ask(p, "two"))
    assert await _live(store, p) == [r]
    # The owner's Run ended without clearing it: the next ask starts one.
    await store.do(end_run(r, "failed", "boom"))
    await store.run(agents.ask(p, "three"))
    runs = await _live(store, p)
    assert len(runs) == 1
    assert runs != [r]
    assert len(await store.read(nu.list(agents.asks(p).prompts.keys()))) == 3


async def test_an_owner_is_live_only_while_its_attempt_runs(store):
    """A restart of the engine cell is a new attempt on the same Run, so a new owner: the old token is dead."""
    p = await _plane(store)
    r = await store.made(nuspace.atomic(nuspace.run.add(nuspace.Cell.from_id(p), into=MADE)))
    mine = await _begun(store, r)
    cell = await store.read(Space.indexes.by_name[p].ids["engine"])
    child, attempt = await _engine_attempt(store, r, cell, "")
    old = f"{child}|{attempt}"
    assert await store.read(owner_live(old)) is True
    assert await store.read(owner_live(f"{child}|a-none")) is False
    # Restarted: the attempt ends under a moved token and a new one begins on the same Run.
    await store.do(nuspace.run.restart(child))
    await store.do(nuspace.run.end(child, attempt, "interrupted"))
    token = await store.read(Space.runs[child].token)
    again, attempt2 = await _engine_attempt(store, r, cell, token)
    assert again == child
    new = f"{child}|{attempt2}"
    assert await store.read(owner_live(old)) is False
    assert await store.read(owner_live(new)) is True
    # A top-level Run's own attempt owns the same way; "" never is live.
    assert await store.read(owner_live(f"{r}|{mine}")) is True
    assert await store.read(owner_live("")) is False
    assert await store.read(owner_live(f"{r}|")) is False
    await store.do(end_run(r, "ok"))
    assert await store.read(owner_live(f"{r}|{mine}")) is False
    assert await store.read(owner_live(new)) is False


async def test_ask_refuses_blank_text(store):
    p = await _plane(store)
    with pytest.raises(Refused, match="needs text"):
        await store.run(agents.ask(p, "  "))
    assert await _live(store, p) == []


async def test_cancel_stamps_cancel_at(store):
    p = await _plane(store)
    await store.run(agents.cancel(p))
    assert await store.read(agents.asks(p).cancel_at) > 0


async def test_answer_writes_an_offered_option_and_refuses_others(store):
    p = await _plane(store)
    options = [
        {"option_id": "allow", "name": "Allow", "kind": "allow_once"},
        {"option_id": "reject", "name": "Reject", "kind": "reject_once"},
    ]
    entry = {
        "kind": "permission",
        "turn": "t",
        "at": 1,
        "permission": {"request": 1, "options": options},
    }
    await store.do(agents.trace(p).entries.set_item("perm:x", entry))
    with pytest.raises(Refused, match="offers no option"):
        await store.run(agents.answer(p, "perm:x", "always"))
    with pytest.raises(Missing, match="no entry"):
        await store.run(agents.answer(p, "perm:y", "allow"))
    await store.run(agents.answer(p, "perm:x", "allow"))
    permission = await store.read(agents.trace(p).entries["perm:x"].permission.extract())
    assert permission["answer"] == "allow"
    assert permission["options"] == options


async def test_installed_needs_npx_and_the_cli(monkeypatch, store):
    on_path = {"npx", "codex"}
    monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}" if name in on_path else None)
    monkeypatch.setattr(terms.importlib.util, "find_spec", lambda name: object())
    assert await store.read(agents.installed()) == ["codex"]
    on_path.add("claude")
    assert await store.read(agents.installed()) == ["claude", "codex"]
    on_path.discard("npx")
    assert await store.read(agents.installed()) == []


def test_nuverse_loads_without_the_acp_sdk():
    """The agent cell and plane are offered with no ACP SDK: the cell says so, nothing fails to load."""
    script = (
        "import sys; sys.modules['acp'] = None\n"
        "import nuverse; nuverse.extension()\n"
        "from nuverse import agents; print(sorted(agents.PRESETS))\n"
    )
    done = subprocess.run(  # noqa: S603 - our own interpreter on a fixed script
        [sys.executable, "-c", script], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr
    assert "claude" in done.stdout
