"""The gallery's cells, as sources. Each is a small Nu program, open it to read or change it.

Made from a few templates (:func:`markdown`, :func:`stat`) where a cell only
draws what it is given, and shared where every cell of a plane draws its
own entry, read from its name:

- :data:`LANE`, :data:`CARD`: the kanban's lane heads and cards (:data:`.kit.LANES`, :data:`.kit.CARDS`).
- :data:`SLIDE`: one slide and its buttons, which ask the plane's prog to turn (:class:`.kit.Deck`).
- :data:`LINE`: the n-th log line (:func:`.kit.log_line`).
- :data:`POST`: the n-th feed post (:func:`.kit.post`).
- :data:`LIMITS_CHART`, :data:`LIMITS_TABLE`: the spec's strip.
- :data:`HOURLY`, :data:`ERRORS`: the board's charts.
- :data:`ORDERS`, :data:`BY_DAY`, :data:`TOTALS`: the notebook's code.
"""

from __future__ import annotations


__all__ = [
    "BY_DAY",
    "CARD",
    "ERRORS",
    "HOURLY",
    "LANE",
    "LIMITS_CHART",
    "LIMITS_TABLE",
    "LINE",
    "ORDERS",
    "POST",
    "SLIDE",
    "TOTALS",
    "markdown",
    "stat",
]


#: Holds a cell that only draws, once it has.
_HOLD = "nu.ForeverDo(nu.Delay(3600.0))"


def markdown(text: str) -> str:
    """A cell that draws ``text`` as markdown, the text written out in its source."""
    if '"""' in text or "\\" in text:
        msg = "markdown cell text holds no triple quote and no backslash"
        raise ValueError(msg)
    return (
        "import nu\nimport nustd.ui\n\n"
        f'TEXT = """\\\n{text}\n"""\n\n'
        f'out = nustd.ui.MarkdownRef("text").set(TEXT) >> {_HOLD}\n'
    )


def stat(label: str, value: str, delta: str, trend: str) -> str:
    """A cell that draws one stat on a small card."""
    return f"""\
import nu
import nustd.ui


class View(nu.Shape):
    card = nustd.ui.CardRef.slot(size="sm")


tile = View.card[0].to(
    nustd.ui.StatRef.slot(label={label!r}, value={value!r}, delta={delta!r}, trend={trend!r})
)

out = tile.init() >> {_HOLD}
"""


# --- Document ------------------------------------------------------------------------------

LIMITS_CHART = f"""\
import nu
import nustd.ui


class View(nu.Shape):
    card = nustd.ui.CardRef.slot(title="Requests a minute", subtitle="By plan and kind")


chart = View.card[0].to(
    nustd.ui.BarChart.slot(("Free", "Team", "Business"), height=220, legend=True)
)

out = chart.set([["Read", 60, 600, 3000], ["Write", 10, 120, 600], ["Export", 1, 10, 60]]) >> {_HOLD}
"""

LIMITS_TABLE = f"""\
import nu
import nustd.ui

COLUMNS = [
    {{"key": "plan", "label": "Plan"}},
    {{"key": "read", "label": "Reads", "align": "end"}},
    {{"key": "write", "label": "Writes", "align": "end"}},
    {{"key": "burst", "label": "Burst", "align": "end"}},
]

ROWS = [
    {{"plan": "Free", "read": 60, "write": 10, "burst": "2x"}},
    {{"plan": "Team", "read": 600, "write": 120, "burst": "3x"}},
    {{"plan": "Business", "read": 3000, "write": 600, "burst": "5x"}},
]


class View(nu.Shape):
    table = nustd.ui.DataTableRef.slot(columns=COLUMNS, row_key="plan", density="compact", label="Limits")


out = View.table.set_rows(ROWS) >> {_HOLD}
"""


# --- Kanban --------------------------------------------------------------------------------

LANE = f"""\
import nu
import nustd.ui
import nuspace
from nudemos.planes import kit

text = nustd.ui.MarkdownRef("lane")
me = nuspace.Cell.from_entry(nuspace.Here.cell)


def draw(name):
    return text.set(nu.Dict(kit.LANES).get_item(name, "#### " + nu.Str(name)))


out = nu.let(draw, name=nuspace.atomic(me.entry().name)) >> {_HOLD}
"""

CARD = f"""\
import nu
import nustd.ui
import nuspace
from nudemos.planes import kit


class View(nu.Shape):
    card = nustd.ui.CardRef.slot(size="sm")


text = View.card["text"].to(nustd.ui.MarkdownRef)
me = nuspace.Cell.from_entry(nuspace.Here.cell)


def draw(name):
    # The card is the one its cell's name keys: k03 draws kit.CARDS["k03"].
    card = nu.Dict(nu.Dict(kit.CARDS).get_item(name, {{}}))
    who = nu.Str(card.get_item("who", ""))
    tag = nu.Str(card.get_item("tag", ""))
    return text.set("**" + nu.Str(card.get_item("title", name)) + "**\\n\\n" + who + " · `" + tag + "`")


out = nu.let(draw, name=nuspace.atomic(me.entry().name)) >> {_HOLD}
"""


# --- Board ---------------------------------------------------------------------------------

HOURLY = f"""\
import nu
import nustd.ui

HOURS = [["09", 1180], ["10", 1640], ["11", 1910], ["12", 2250], ["13", 2010], ["14", 2380], ["15", 2120]]


class View(nu.Shape):
    card = nustd.ui.CardRef.slot(title="Requests per hour")


chart = View.card[0].to(nustd.ui.LineChart.slot(("Requests",), x_type="category", smooth=True, height=200))

out = chart.set(HOURS) >> {_HOLD}
"""

ERRORS = f"""\
import nu
import nustd.ui

ERRORS = [["api", 41], ["worker", 17], ["auth", 6], ["db", 3]]


class View(nu.Shape):
    card = nustd.ui.CardRef.slot(title="Errors by service")


chart = View.card[0].to(nustd.ui.BarChart.slot(("Errors",), horizontal=True, height=200))

out = chart.set(ERRORS) >> {_HOLD}
"""


# --- Notebook ------------------------------------------------------------------------------

ORDERS = f"""\
import nu
import nustd.ui

# A week of orders: day, how many, what they came to.
WEEK = [
    {{"day": "Mon", "orders": 42, "revenue": 1260}},
    {{"day": "Tue", "orders": 38, "revenue": 1104}},
    {{"day": "Wed", "orders": 51, "revenue": 1632}},
    {{"day": "Thu", "orders": 47, "revenue": 1457}},
    {{"day": "Fri", "orders": 63, "revenue": 2079}},
    {{"day": "Sat", "orders": 71, "revenue": 2414}},
    {{"day": "Sun", "orders": 29, "revenue": 841}},
]

COLUMNS = [
    {{"key": "day", "label": "Day"}},
    {{"key": "orders", "label": "Orders", "align": "end"}},
    {{"key": "revenue", "label": "Revenue", "align": "end"}},
]


class View(nu.Shape):
    table = nustd.ui.DataTableRef.slot(columns=COLUMNS, row_key="day", density="compact", label="Week")


out = View.table.set_rows(WEEK) >> {_HOLD}
"""

BY_DAY = f"""\
import nu
import nustd.ui

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
ORDERS = [42, 38, 51, 47, 63, 71, 29]


class View(nustd.ui.Column):
    busiest = nustd.ui.TextRef.slot(tone="secondary")
    chart = nustd.ui.BarChart.slot(("Orders",), height=220)


def show(top):
    bars = nu.List(DAYS).iter().zip(ORDERS).to_list()
    return View.busiest.set("Busiest day: " + nu.Str(top)) >> View.chart.set(bars)


# The day with the most orders, then one bar a day in the week's order.
orders = nu.List(ORDERS)
top = nu.List(DAYS)[orders.index(orders.iter().max())]
out = nu.let(show, top=top) >> {_HOLD}
"""

TOTALS = f"""\
import nu
import nustd.ui

ORDERS = [42, 38, 51, 47, 63, 71, 29]
REVENUE = [1260, 1104, 1632, 1457, 2079, 2414, 841]


class View(nustd.ui.Row):
    orders = nustd.ui.StatRef.slot(label="Orders this week")
    average = nustd.ui.StatRef.slot(label="Average order")


def show(orders, revenue):
    avg = nu.Float(revenue) / nu.Float(orders)
    return View.orders.set_value(nu.str(orders)) >> View.average.set_value("$" + nu.str(nu.int(avg)))


total = nu.List(ORDERS).iter().sum()
earned = nu.List(REVENUE).iter().sum()
out = nu.let(show, orders=total, revenue=earned) >> {_HOLD}
"""


# --- Log tail ------------------------------------------------------------------------------

LINE = f"""\
import nu
import nustd.ui
import nuspace
from nudemos.planes import kit


class View(nu.Shape):
    line = nustd.ui.TextRef.slot(mono=True, size="sm")


me = nuspace.Cell.from_entry(nuspace.Here.cell)


def draw(name):
    # Numbered from the cell's own name: l0042 draws line 42.
    return View.line.set(kit.LogLine(nu.int(nu.Str(name)[1:])))


out = nu.let(draw, name=nuspace.atomic(me.entry().name)) >> {_HOLD}
"""


# --- Feed ----------------------------------------------------------------------------------

POST = f"""\
import nu
import nustd.ui
import nuspace
from nudemos.planes import kit


class View(nu.Shape):
    card = nustd.ui.CardRef.slot(size="sm")


text = View.card["text"].to(nustd.ui.MarkdownRef)
me = nuspace.Cell.from_entry(nuspace.Here.cell)


def draw(name):
    # Numbered from the cell's own name: p0042 draws post 42.
    return text.set(kit.Post(nu.int(nu.Str(name)[1:])))


out = nu.let(draw, name=nuspace.atomic(me.entry().name)) >> {_HOLD}
"""


# --- Slides --------------------------------------------------------------------------------

SLIDE = """\
import nu
import nustd.ui
import nuspace
from nudemos.planes import kit


class View(nu.Shape):
    slide = nustd.ui.ColumnRef.slot(min_height="80vh", justify="center", gap=6, padding=8)


text = View.slide["text"].to(nustd.ui.MarkdownRef)
nav = View.slide["nav"].to(nustd.ui.RowRef.slot(gap=2))
back = nav["back"].to(nustd.ui.ButtonRef.slot(label="Back", icon="arrow-left", variant="secondary"))
next_ = nav["next"].to(nustd.ui.ButtonRef.slot(label="Next", icon="arrow-right"))

me = nuspace.Cell.from_entry(nuspace.Here.cell)
deck = me.parent().state(kit.Deck)


def ask(step):
    # The plane's prog hears every ask and scrolls to the slide after or before the one in view.
    return nuspace.atomic(deck.step.set(step) >> deck.asks.set(deck.asks.fallback(0) + 1))


def draw(name):
    return text.set(nu.Dict(kit.SLIDES).get_item(name, ""))


shown = nu.let(draw, name=nuspace.atomic(me.entry().name)) >> back.init() >> next_.init()
out = shown >> nu.ParallelAsync(
    nu.ReactEvery(back.on_click(), lambda _: ask(-1)),
    nu.ReactEvery(next_.on_click(), lambda _: ask(1)),
)
"""
