"""The ``planes`` Plane: a gallery of planes, each a variation of the PlaneRef API, nested under one plane.

Like recipes for pages, these are recipes for planes: each child is one
class line (:mod:`.presets`) with small, fixed content, so it can be read,
opened and changed on its own.

- **Chat**: the chat demo (:mod:`nudemos.chat`), a lazy List that follows its end.
- **Document**: :class:`.presets.Document`, a spec page with a chart beside a table.
- **Kanban**: :class:`.presets.Kanban`, three lanes, drag a card across.
- **Board**: :class:`.presets.Board`, stat cards and charts reflowing by width.
- **Notebook**: :class:`.presets.Notebook`, code cells in order.
- **Log tail**: :class:`.presets.LogTail`, a line a second, followed like ``tail -f``.
- **Feed**: :class:`.presets.Feed`, newest at the top, older loaded at the bottom.
- **Slides**: :class:`.presets.Slides`, buttons that turn the deck through the scroll.
- **Article**: :class:`.presets.Article`, read only.

The Document and the Kanban start from rows the install writes, spelled
with their cells' names; the rest lay out as their arrangement does.
"""

from __future__ import annotations

from nuspace.specs import PlaneSpec
from nuverse import installs
from nuverse.plane import DocPlane

from .. import chat
from . import cells, kit, presets


__all__ = [
    "ARTICLE",
    "BOARD",
    "DOCUMENT",
    "FEED",
    "GALLERY",
    "INTRO",
    "KANBAN",
    "LOG",
    "NOTEBOOK",
    "PLANE",
    "SLIDES",
]


def _cell(name: str) -> dict:
    return {"kind": "cell", "cell": name}


def _strip(*columns: tuple[str, ...]) -> dict:
    share = 1 / len(columns)
    return {"kind": "strip", "columns": [{"cells": list(c), "share": share} for c in columns]}


# --- Document ------------------------------------------------------------------------------

_SPEC = (
    (
        "title",
        "# Rate limits for the public API\n\n"
        "Status: **in review** · Owner: Ada Park · Last edit: March 3",
    ),
    (
        "why",
        "## Why\n\n"
        "One customer's export loop took the API down twice last month. Limits per plan keep "
        "one heavy caller from slowing everyone, and tell people what they can count on.",
    ),
    (
        "rollout",
        "## Rollout\n\n"
        "1. Count and log for two weeks, block nothing.\n"
        "2. Send the limit headers on every response.\n"
        "3. Block above the burst, Free first, then Team, then Business.",
    ),
    (
        "open",
        "## Open questions\n\n"
        "- Does an export count once, or once per page it streams?\n"
        "- Should a burst carry over from a quiet minute?",
    ),
)

DOCUMENT = PlaneSpec(
    "planes_document",
    "Document",
    group="Demos",
    icon="file-text",
    description="A spec page: text, and a chart beside a table.",
    install=installs.plane(
        presets.Document,
        cells=(
            *((name, cells.markdown(text)) for name, text in _SPEC[:2]),
            ("limits_chart", cells.LIMITS_CHART),
            ("limits_table", cells.LIMITS_TABLE),
            *((name, cells.markdown(text)) for name, text in _SPEC[2:]),
        ),
        rows=(
            _cell("title"),
            _cell("why"),
            _strip(("limits_chart",), ("limits_table",)),
            _cell("rollout"),
            _cell("open"),
        ),
    ),
)


# --- Kanban --------------------------------------------------------------------------------

KANBAN = PlaneSpec(
    "planes_kanban",
    "Kanban",
    group="Demos",
    icon="square-kanban",
    description="Three lanes of cards, drag a card from one to the next.",
    install=installs.plane(
        presets.Kanban,
        cells=(
            *((lane, cells.LANE) for lane in kit.LANES),
            *((card, cells.CARD) for card in kit.CARDS),
        ),
        rows=(_strip(*((lane, *kit.BOARD[lane]) for lane in kit.LANES)),),
    ),
)


# --- Board ---------------------------------------------------------------------------------

BOARD = PlaneSpec(
    "planes_board",
    "Board",
    group="Demos",
    icon="layout-dashboard",
    description="Stat cards and charts, three to a row wide and one narrow.",
    install=installs.plane(
        presets.Board,
        cells=(
            ("requests", cells.stat("Requests today", "48.2k", "+6.1%", "up")),
            ("errors", cells.stat("Error rate", "0.14%", "-0.03 pts", "down")),
            ("latency", cells.stat("p95 latency", "212 ms", "+9 ms", "up")),
            ("hourly", cells.HOURLY),
            ("by_service", cells.ERRORS),
        ),
    ),
)


# --- Notebook ------------------------------------------------------------------------------

NOTEBOOK = PlaneSpec(
    "planes_notebook",
    "Notebook",
    group="Demos",
    icon="notebook-pen",
    description="Code cells in order, each one a small program over a week of orders.",
    install=installs.plane(
        presets.Notebook,
        cells=(
            (
                "about",
                cells.markdown(
                    "# A week of orders\n\nEach cell is code, run in order. "
                    "Open one to read it, change it, and run it again with Cmd+Enter."
                ),
            ),
            ("orders", cells.ORDERS),
            ("by_day", cells.BY_DAY),
            ("totals", cells.TOTALS),
        ),
    ),
)


# --- Log tail ------------------------------------------------------------------------------

LOG = PlaneSpec(
    "planes_log",
    "Log tail",
    group="Demos",
    icon="scroll-text",
    description="A log that grows a line a second, followed like tail -f.",
    install=installs.plane(
        presets.LogTail,
        cells=tuple(
            installs.Cell(kit.numbered("l", n), cells.LINE)
            for n in range(1, presets.LogTail.seeded + 1)
        ),
    ),
)


# --- Feed ----------------------------------------------------------------------------------

FEED = PlaneSpec(
    "planes_feed",
    "Feed",
    group="Demos",
    icon="rss",
    description="Newest at the top, new posts landing while you read, older ones as you scroll.",
    install=installs.plane(
        presets.Feed,
        # Newest first in core order: the highest number at the start.
        cells=tuple(
            installs.Cell(kit.numbered("p", n), cells.POST)
            for n in range(presets.Feed.seeded, 0, -1)
        ),
    ),
)


# --- Slides --------------------------------------------------------------------------------

SLIDES = PlaneSpec(
    "planes_slides",
    "Slides",
    group="Demos",
    icon="presentation",
    description="A deck whose buttons turn it through the scroll.",
    install=installs.plane(presets.Slides, cells=tuple((s, cells.SLIDE) for s in kit.SLIDES)),
)


# --- Article -------------------------------------------------------------------------------

_ARTICLE = (
    (
        "headline",
        "# The plane is the program\n\n"
        "*Why a page of cells, a chat and a dashboard are one thing with different settings.*",
    ),
    (
        "lede",
        "Every surface in a space is a plane: a set of cells and a program that arranges them. "
        "A chat, a document and a board differ in a handful of choices, not in their code.",
    ),
    (
        "choices",
        "## Three choices\n\n"
        "How the cells sit, a list or rows. Who may add or remove them. What the program hears "
        "of the screen: the scroll, the size, the end.",
    ),
    ("quote", "> A setting is a variation of one capability. A mixin is a capability."),
    (
        "close",
        "## Read only\n\n"
        "This article is a List with nothing else: no adding, no removing, and nothing moves. "
        "It is the smallest plane there is.",
    ),
)

ARTICLE = PlaneSpec(
    "planes_article",
    "Article",
    group="Demos",
    icon="newspaper",
    description="An article to read: nothing to add, remove or move.",
    install=installs.plane(
        presets.Article, cells=tuple((name, cells.markdown(text)) for name, text in _ARTICLE)
    ),
)


# --- The gallery ---------------------------------------------------------------------------

INTRO = cells.markdown(
    "### Planes\n\n"
    "A gallery of planes, each a few lines of class and a variation of the same API, "
    "nested under this one.\n\n"
    "- **Chat**: a lazy list that follows its end.\n"
    "- **Document**: rows and a strip, add a cell anywhere.\n"
    "- **Kanban**: three lanes, drag a card across.\n"
    "- **Board**: stat cards and charts that reflow by width.\n"
    "- **Notebook**: code cells in order.\n"
    "- **Log tail**: a line a second, followed like tail -f.\n"
    "- **Feed**: newest at the top, older as you scroll.\n"
    "- **Slides**: buttons turn the deck through the scroll.\n"
    "- **Article**: read only."
)

#: The gallery's children, in order.
GALLERY = (chat.PLANE, DOCUMENT, KANBAN, BOARD, NOTEBOOK, LOG, FEED, SLIDES, ARTICLE)

PLANE = PlaneSpec(
    "planes",
    "Planes",
    group="Demos",
    icon="layers",
    description="A gallery of planes: chat, document, kanban, board, feed, slides and more.",
    install=installs.plane(DocPlane, cells=(("intro", INTRO),), planes=GALLERY),
)
