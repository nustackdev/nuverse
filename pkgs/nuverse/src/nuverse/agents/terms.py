"""What callers use: the terms over an agent plane's state.

The chat cell, later cells and agents all reach an agent plane through
these and nothing else:

- :func:`add`: make an agent plane and write its Spec. A wrapper.
- :func:`ask`: append a prompt, then wake the engine if it has no live
  owner. A wrapper: State, then Space.
- :func:`cancel`: stamp ``cancel_at``; the engine cancels the running turn.
- :func:`answer`: answer a permission entry with one of its options.
- :func:`installed`: which agents this machine can run.
- :func:`spec`, :func:`session`, :func:`asks`, :func:`trace`: the typed
  Shapes, for reading.

Every term brackets itself, so call them bare. :data:`PRESETS` maps an
agent name to what it spawns, which the engine binds at run time.
"""

from __future__ import annotations

import importlib.util
import shutil

import nu
import nuspace
import nustd.acp
import nustd.time
from nu.lang import UNSET, Unset
from nuspace.errors import Missing, Refused
from nuspace.ops.node import free_name
from nuspace.shapes import ROOT
from nuspace.utils import MintId
from nuverse.planes.agent import PLANE

from .owner import owner_live
from .shapes import ASLEEP, asks_of, session_of, spec_of, trace_of


__all__ = [
    "CLIS",
    "PRESETS",
    "add",
    "answer",
    "ask",
    "asks",
    "cancel",
    "installed",
    "now_ms",
    "session",
    "spec",
    "trace",
]


#: What each agent spawns, by the name a Spec holds: ``command``, its argv, and
#: optionally ``env``, set on top of this process's. The engine binds it at run
#: time with the Spec's ``cwd`` and ``permissions="ask"``: the trace shows each
#: request and a person answers it.
PRESETS: dict[str, dict[str, object]] = {
    "claude": {"command": list(nustd.acp.CLAUDE)},
    "codex": {"command": list(nustd.acp.CODEX)},
}

#: The CLI each preset's adapter drives, which must be on PATH beside ``npx``.
CLIS = {"claude": "claude", "codex": "codex"}


def now_ms() -> nu.Int:
    """Now, in milliseconds since the epoch, as the agent shapes keep time."""
    return nu.int(nustd.time.time() * 1000)


# --- readers ------------------------------------------------------------------------------------


spec = spec_of
session = session_of
asks = asks_of
trace = trace_of


# --- add -----------------------------------------------------------------------------------------


def _seed(plane: nu.Str, agent: nu.StrArg, cwd: nu.StrArg, system_prompt: nu.StrArg) -> nu.Nu:
    """Spec as given, and every other slot made, so a first read finds it. One State commit."""
    s, n, a, t = spec_of(plane), session_of(plane), asks_of(plane), trace_of(plane)
    return nuspace.atomic(
        s.agent.set(agent)
        >> s.cwd.set(cwd)
        >> s.system_prompt.set(system_prompt)
        >> n.session_id.set("")
        >> n.title.set("")
        >> n.usage.set(nu.Dict.create())
        >> n.plan.set([])
        >> n.commands.set([])
        >> n.config_options.set([])
        >> n.status.set(ASLEEP)
        >> n.owner.set("")
        >> n.error.set("")
        >> a.prompts.set(nu.Dict.create())
        >> a.cursor.set("")
        >> a.cancel_at.set(0)
        >> t.turns.set(nu.Dict.create())
        >> t.entries.set(nu.Dict.create())
    )


def add(
    agent: nu.StrArg,
    cwd: nu.StrArg,
    *,
    system_prompt: nu.StrArg = "",
    parent: nu.StrArg = ROOT,
    name: nu.StrArg | Unset = UNSET,
    into: nu.Ref | Unset = UNSET,
) -> nu.Nu:
    """Make an agent plane under ``parent`` and write its Spec. A wrapper: call it bare.

    The plane is made from :data:`~nuverse.planes.agent.PLANE`, headless, and
    asleep: nothing runs until the first :func:`ask`.

    Args:
        agent: The preset to bind, a name in :data:`PRESETS`.
        cwd: The Session's working directory, absolute. Fixed for its life.
        system_prompt: Appended to the agent's own, ``""`` for none.
        parent: The plane it hangs under.
        name: What to call it, when free in ``parent``, else its id.
            Absent: its id.
        into: A ref set to the new plane's id, once its state is written.

    Raises:
        ValueError: When it runs: an ``agent`` with no preset, or a ``cwd``
            that is not absolute.
    """
    unknown = nu.List.of(*PRESETS).contains(agent).not_()
    relative = nu.Str(cwd).startswith("/").not_()
    checks = nu.RaiseIf(
        unknown, "no agent preset ", agent, ", one of ", ", ".join(PRESETS), exc_cls=ValueError
    )
    checks = checks >> nu.RaiseIf(
        relative, "an agent's cwd is absolute, got ", cwd, exc_cls=ValueError
    )

    def made(pid: nu.ObjectRef) -> nu.Nu:
        plane = nu.Str(pid)
        called = UNSET if name is UNSET else free_name(parent, name)
        placed = PLANE.install(PLANE, parent=parent, name=called, id_into=pid)
        steps = placed >> _seed(plane, agent, cwd, system_prompt)
        return steps if into is UNSET else steps >> nuspace.atomic(into.set(plane))

    return checks >> nu.let(made, pid="")


# --- ask, cancel, answer ------------------------------------------------------------------------


def _wake(plane: nu.StrArg) -> nu.Nu:
    """A run of the agent plane, unless the engine has a live owner. One Space commit, the owner read from State."""
    owner = nu.Str(session_of(plane).owner.fallback(""))
    asleep = (owner == "").or_(nu.Not(owner_live(owner)))
    return nuspace.atomic(
        nu.IfDo(asleep, nuspace.run.add(nuspace.Cell.from_id(plane), by="nuverse.agents"))
    )


def ask(plane: nu.StrArg, text: nu.StrArg, *, by: nu.StrArg = "") -> nu.Nu:
    """Append a prompt to agent plane ``plane``, then start its engine if it has no live owner.

    A wrapper: one State commit, then one Space commit. The engine going to
    sleep is one commit that clears the owner only when no prompt is past
    the cursor, so either it sees this prompt and keeps working, or this
    sees the owner cleared and adds a run.

    Args:
        plane: The agent plane.
        text: The prompt, markdown.
        by: Who asks, eg a cell id or ``"user"``.

    Raises:
        Refused: ``text`` is blank.
        Missing: ``plane`` is no plane (from the run it adds).
    """
    prompts = asks_of(plane).prompts

    def append(qid: nu.ObjectRef) -> nu.Nu:
        prompt = nu.Dict.of(text=text, at=now_ms(), by=by)
        return nuspace.atomic(
            nu.RaiseIf(nu.Str(text).strip() == "", "an ask needs text", exc_cls=Refused)
            >> prompts.set_item(nu.Str(qid), prompt)
        )

    return nu.let(append, qid=MintId("q")) >> _wake(plane)


def cancel(plane: nu.StrArg) -> nu.Nu:
    """Stamp ``cancel_at`` on agent plane ``plane``: the engine cancels a turn started before it. One commit."""
    return nuspace.atomic(asks_of(plane).cancel_at.set(now_ms()))


def _offers(options: object, option_id: object) -> bool:
    return any(isinstance(o, dict) and o.get("option_id") == option_id for o in options or ())


#: Whether a permission request's options hold one with this ``option_id``.
Offers = nu.host(_offers, name="Offers")


def answer(plane: nu.StrArg, entry: nu.StrArg, option_id: nu.StrArg) -> nu.Nu:
    """Answer permission entry ``entry`` with ``option_id``. One commit; the engine sends it.

    Writes the entry's ``answer`` and nothing else, so the engine's own
    writes to the entry never clobber it.

    Raises:
        Missing: No entry ``entry``.
        Refused: The request did not offer ``option_id``.
    """
    entries = trace_of(plane).entries
    permission = entries[entry].permission
    offered = Offers(permission["options"].fallback([]), option_id)
    return nuspace.atomic(
        nu.RaiseIf(nu.Not(entries.contains(entry)), "no entry ", entry, exc_cls=Missing)
        >> nu.RaiseIf(
            nu.Not(offered), "entry ", entry, " offers no option ", option_id, exc_cls=Refused
        )
        >> permission.set_item("answer", option_id)
    )


# --- installed ------------------------------------------------------------------------------------


def _installed() -> list[str]:
    if importlib.util.find_spec("acp") is None or shutil.which("npx") is None:
        return []
    return [name for name, cli in CLIS.items() if shutil.which(cli) is not None]


#: Which agents this machine can run, as a list of preset names.
Installed = nu.host(_installed, name="Installed")


def installed() -> nu.Nu:
    """Which agents this machine can run, in :data:`CLIS` order: ``npx`` and the agent's CLI on PATH.

    Empty without the ACP SDK, which nuverse depends on. A read.
    """
    return Installed()
