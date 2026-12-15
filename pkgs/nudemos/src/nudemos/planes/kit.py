"""The gallery's data: the state its planes keep, and their content, small and fixed.

- :class:`Feed`: what a producing plane keeps (the log, the feed): how many
  items it made and when it made the last, so two tabs make one a tick.
- :class:`Deck`: the slides' asks, written by a slide's buttons, heard by
  the plane's prog.
- :data:`CARDS`, :data:`LANES`, :data:`SLIDES`: what the kanban and the
  slides draw, keyed by the name of the cell that draws it.
- :func:`log_line` and :func:`post`: the n-th log line and feed post, made
  from n alone, with their hosts (:data:`LogLine`, :data:`Post`).
"""

from __future__ import annotations

import nu
import nustd.kv


__all__ = [
    "BOARD",
    "CARDS",
    "LANES",
    "SLIDES",
    "Deck",
    "Feed",
    "LogLine",
    "Post",
    "log_line",
    "numbered",
    "post",
]


class Feed(nu.Shape):
    """A producing plane's state: how many items it made, and when it made the last."""

    count = nustd.kv.IntRef.slot()
    at = nustd.kv.FloatRef.slot()


class Deck(nu.Shape):
    """The slides' asks: the step a button asked for (``1`` next, ``-1`` back), and how many asks so far.

    ``asks`` moves on every press, so the same step asked twice is heard twice.
    """

    step = nustd.kv.IntRef.slot()
    asks = nustd.kv.IntRef.slot()


def numbered(prefix: str, n: int) -> str:
    """The name of the n-th cell, from 1: ``numbered("l", 7)`` is ``l0007``."""
    return f"{prefix}{n:04d}"


# --- Kanban --------------------------------------------------------------------------------

#: The three lanes' heads, by cell name.
LANES = {
    "todo": "#### To do",
    "doing": "#### Doing",
    "done": "#### Done",
}

#: Every card, by cell name: its title, who has it and its tag.
CARDS = {
    "k01": {"title": "Rate limit the export endpoint", "who": "Ada", "tag": "api"},
    "k02": {"title": "Empty state for the billing page", "who": "Lin", "tag": "web"},
    "k03": {"title": "Retry the webhook on a 502", "who": "Sam", "tag": "api"},
    "k04": {"title": "Move the nightly report to streaming", "who": "Ada", "tag": "data"},
    "k05": {"title": "Dark mode contrast on cards", "who": "Lin", "tag": "web"},
    "k06": {"title": "Split the settings page in three tabs", "who": "Noor", "tag": "web"},
    "k07": {"title": "Index orders by customer", "who": "Sam", "tag": "data"},
    "k08": {"title": "Fix the flaky login test", "who": "Noor", "tag": "tests"},
    "k09": {"title": "Cache search by query and index version", "who": "Ada", "tag": "api"},
}

#: Which cards each lane starts with, top to bottom.
BOARD = {
    "todo": ("k01", "k02", "k03", "k04"),
    "doing": ("k05", "k06"),
    "done": ("k07", "k08", "k09"),
}


# --- Slides --------------------------------------------------------------------------------

#: Every slide, by cell name, in order.
SLIDES = {
    "s01": "# Planes\n\nOne model, many surfaces. A plane is cells plus a prog that arranges them.",
    "s02": "## Arrangement\n\nA **List** in core order, or a **Layout** of rows and strips the prog keeps.",
    "s03": "## Membership\n\n**Add** and **Remove** say whether the person can change which cells the plane holds.",
    "s04": "## Viewport\n\n**Scroll**, **Screen**, **Virtualize**, **Follow**: what the prog hears of the screen and drives.",
    "s05": "## Settings\n\nA setting is a variation of one capability: `lazy`, `window`, `width`, `frame`, `gutter`.",
    "s06": "## This deck\n\nA List with Scroll. The buttons ask, the prog scrolls, the scroll tells the prog where you are.",
}


# --- Log tail ------------------------------------------------------------------------------

_SERVICES = ("api", "worker", "auth", "db")
_ROUTES = ("GET /orders", "POST /orders", "GET /customers/42", "GET /search?q=mug", "POST /login")
_JOBS = ("report.nightly", "mail.digest", "index.orders", "thumbs.resize")


def log_line(n: int) -> str:
    """The n-th line of the log, from 1: a time, a level, a service and what happened. The same n, the same line."""
    t = 9 * 3600 + n * 1
    stamp = f"{t // 3600 % 24:02d}:{t // 60 % 60:02d}:{t % 60:02d}"
    service = _SERVICES[n % len(_SERVICES)]
    if n % 23 == 0:
        return f"{stamp} ERROR {service:<6} upstream timed out after 5000ms, retrying (1/3)"
    if n % 7 == 0:
        return f"{stamp} WARN  {service:<6} slow query: {40 + n % 60 * 7}ms on orders_by_day"
    if service == "worker":
        return (
            f"{stamp} INFO  {service:<6} job {_JOBS[n % len(_JOBS)]} done in {n % 9 + 1}.{n % 10}s"
        )
    return f"{stamp} INFO  {service:<6} {_ROUTES[n % len(_ROUTES)]} 200 {8 + n * 13 % 90}ms"


#: ``LogLine(n)``: :func:`log_line`.
LogLine = nu.host(log_line, name="DemoLogLine")


# --- Feed ----------------------------------------------------------------------------------

_PEOPLE = ("Ada Park", "Lin Okafor", "Sam Ruiz", "Noor Haddad", "Theo Lind")
_POSTS = (
    "Shipped the CSV export. Big files stream now, nothing waits on the whole table.",
    "The login test is green ten runs in a row. It was racing the cookie write.",
    "Reading list for the week: three papers on retrieval, one on caching.",
    "Moved the nightly report to a stream. Memory at noon is flat for the first time.",
    "New empty state on billing: one line on what the page is for, one button.",
    "Index on orders by customer is live. The account page loads in a third of the time.",
    "Pairing on the webhook retries this afternoon, come by if you are curious.",
)


def post(n: int) -> str:
    """The n-th post of the feed, from 1, as markdown: who, when, what. The same n, the same post."""
    who = _PEOPLE[n % len(_PEOPLE)]
    text = _POSTS[n * 3 % len(_POSTS)]
    return f"**{who}** · post {n}\n\n{text}"


#: ``Post(n)``: :func:`post`.
Post = nu.host(post, name="DemoPost")
