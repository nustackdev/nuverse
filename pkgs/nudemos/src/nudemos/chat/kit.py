"""The chat's data: the thread kept on the plane, and the opening conversation.

The plane holds every message in its own state (:class:`Thread`), keyed by
the name of the cell that draws it. A message cell reads its own entry
name and draws that one message; the composer writes a message and adds
its cell in one go.
"""

from __future__ import annotations

import nu
import nustd.kv


__all__ = ["SEED", "Message", "Thread", "message_name"]


class Message(nu.Shape):
    """One message: who said it (``you`` or ``agent``) and what."""

    who = nustd.kv.StrRef.slot()
    text = nustd.kv.StrRef.slot()


class Thread(nu.Shape):
    """The plane's state: every message by the name of its cell, how many, and the title.

    ``count`` is kept beside the messages so nothing counts their keys: one
    read, whatever the thread holds.
    """

    title = nustd.kv.StrRef.slot()
    count = nustd.kv.IntRef.slot()
    messages = nustd.kv.DictRef.slot(Message)


def message_name(n: int) -> str:
    """The name of the n-th message's cell, from 1: ``m0001``."""
    return f"m{n:04d}"


_TOPICS = [
    (
        "the retry loop in the uploader",
        "It backs off twice then gives up; the third attempt never runs.",
    ),
    (
        "why the build is slow",
        "Most of it is the type check; the bundle itself is under ten seconds.",
    ),
    ("the flaky login test", "It races the cookie write. Waiting on the redirect fixes it."),
    (
        "naming the new module",
        "`ledger` reads better than `accounts`: it holds entries, not people.",
    ),
    (
        "the memory spike at noon",
        "The report job loads every row at once. Streaming it keeps us flat.",
    ),
    (
        "dark mode contrast",
        "Body text is 4.1:1 on the card surface. One step lighter gets us past 4.5.",
    ),
    ("the migration plan", "Two steps: write both columns for a week, then drop the old one."),
    (
        "caching the search results",
        "Key on the query and the index version, so a reindex clears it for free.",
    ),
    (
        "the empty state copy",
        "Say what the page is for and give one button. No illustration needed.",
    ),
    (
        "splitting the settings page",
        "Account, workspace, billing. Three tabs, each one short form.",
    ),
]


#: How many messages the plane opens with.
COUNT = 1000


def _seed() -> dict[str, dict[str, str]]:
    """:data:`COUNT` messages, you and the agent taking turns over the topics, round after round."""
    out: dict[str, dict[str, str]] = {}
    n = 0
    rounds = COUNT // (len(_TOPICS) * 10)
    for t, (topic, answer) in enumerate(_TOPICS * rounds):
        lines = [
            ("you", f"Can you look at {topic}?"),
            ("agent", f"Sure. Reading through it now. Topic {t + 1}."),
            ("you", "What did you find?"),
            ("agent", answer),
            ("you", "Is that the whole story?"),
            ("agent", "Mostly. There is one edge case when the input is empty, worth a test."),
            ("you", "Write the test first, then the fix."),
            (
                "agent",
                "Done: the test fails on main and passes with the fix.\n\n```\n1 passed in 0.12s\n```",
            ),
            ("you", "Nice. Next one."),
            ("agent", f"Closing out {topic}. Ready when you are."),
        ]
        for who, text in lines:
            n += 1
            out[message_name(n)] = {"who": who, "text": text}
    return out


#: The opening conversation: ``m0001`` to ``m1000``.
SEED = _seed()
