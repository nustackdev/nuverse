"""The gallery's plane progs: each a class line, a variation of the PlaneRef API.

- :class:`Document`: ``Layout + Add + Remove`` at the reading measure.
- :class:`Kanban`: ``Layout + Add + Remove``, full width: lanes as a strip's columns.
- :class:`Board`: ``Layout + Screen``, bare: its rows reflow by the width on screen.
- :class:`Notebook`: ``List + Add + Remove``, full width, every cell framed.
- :class:`LogTail`: a lazy ``List + Virtualize + Follow``: a line a second at the end.
- :class:`Feed`: a lazy, newest first ``List + Virtualize``: posts land at the top.
- :class:`Slides`: ``List + Scroll``, bare: buttons ask, the prog scrolls.
- :class:`Article`: a ``List`` that does not move: read only.

What a preset does of its own (a log appending, a deck turning) is its
``reactions`` (:class:`~nuverse.plane.Plane`), run on a tab beside the mixins'.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

import nu
import nuspace
import nustd.time
from nu.lang import UNSET, Unset
from nuspace import ops
from nuspace.kernel.here import here_id
from nuspace.ops.brackets import atomic
from nuverse.plane import Plane, arrangement, membership, viewport
from nuverse.plane.executors import web

from . import cells, kit


if TYPE_CHECKING:
    from nuspace.web.refs.plane import PlaneRef


__all__ = [
    "Article",
    "Board",
    "Document",
    "Feed",
    "Kanban",
    "LogTail",
    "Notebook",
    "Slides",
    "produce",
]


def _cells() -> nu.List:
    """The running plane's live cells, in order."""
    return ops.node.children(here_id(), exclude_planes=True)


def produce(source: str, prefix: str, *, seeded: int, cap: int, every: float, first: bool) -> nu.Nu:
    """A cell running ``source`` added to the running plane every ``every`` seconds, until it holds ``cap``.

    The n-th is named ``prefix`` and n, from ``seeded + 1`` on; it lands at
    the start of the plane when ``first``, else at the end. Every tab runs
    the plane's prog: the count and the time of the last add, kept in the
    plane's state (:class:`.kit.Feed`), hold them to one add a tick between
    them. Never returns.
    """
    plane = here_id()
    feed = nuspace.Cell.from_id(plane).state(kit.Feed)

    def added(n: nu.Int) -> nu.Nu:
        name = prefix + nu.str(n).zfill(4)

        def at(before: nu.StrArg | Unset = UNSET) -> nu.Nu:
            return nuspace.cell.add(
                plane,
                source,
                name=name,
                before=before,
                classes=["web"],
                fabrics=["ui"],
                skip_validation=True,
            )

        if not first:
            return at()

        def put(head: nu.ObjectRef) -> nu.Nu:
            held = nu.List(head)
            return nu.IfDo(held.len() == 0, at(), at(nu.Str(held[0])))

        return nu.let(put, head=ops.node.children(plane, exclude_planes=True, limit=1))

    def claim(now: nu.ObjectRef, got: nu.ObjectRef) -> nu.Nu:
        # Read once into a frame: the claim moves the count it is read from.
        def take(n: nu.ObjectRef) -> nu.Nu:
            due = (nu.Float(now) - feed.at.fallback(0.0) >= every * 0.9).and_(nu.Int(n) <= cap)
            return nu.IfDo(due, feed.count.set(n) >> feed.at.set(nu.Float(now)) >> got.set(n))

        return nu.let(take, n=feed.count.fallback(seeded) + 1)

    def tick(now: nu.ObjectRef, got: nu.ObjectRef) -> nu.Nu:
        claimed = atomic(claim(now, got))
        return claimed >> nu.IfDo(nu.Int(got) > 0, atomic(added(nu.Int(got))))

    return nu.ForeverDo(nu.DelayedDo(every, nu.let(tick, now=nustd.time.time(), got=0)))


class Document(Plane, arrangement.Layout, membership.Add, membership.Remove):
    """A document at the reading measure: rows of text and a strip, add a cell where you want it."""


class Kanban(Plane, arrangement.Layout, membership.Add, membership.Remove):
    """Lanes side by side, full width: one strip, a column a lane, the cards stacked. Drag a card across."""

    width = "full"


class Board(Plane, arrangement.Layout, viewport.Screen):
    """Stat cards and charts at a dashboard's width, bare, laid out by the width on screen.

    Attributes:
        columns: ``(min width, count)`` steps: how many cells to a strip from that width on.
    """

    width = "board"
    frame = "bare"
    columns: ClassVar[tuple[tuple[int, int], ...]] = ((0, 1), (720, 3))

    @classmethod
    def reactions(cls, ref: PlaneRef) -> list[nu.Nu]:
        """The rows reflowed by the width on screen."""
        return [arrangement.reflow(ref, cls.columns)]


class Notebook(Plane, arrangement.List, membership.Add, membership.Remove):
    """Code cells in order, full width, each in its frame."""

    width = "full"


class LogTail(Plane, arrangement.List, viewport.Virtualize, viewport.Follow):
    """A log that grows a line a second at its end and keeps it in view, like ``tail -f``.

    Only the window runs and only what is near the view mounts. It stops at
    :attr:`cap` lines, so a space does not grow for ever.

    Attributes:
        seeded: How many lines the install makes.
        cap: How many lines it stops at.
        every: Seconds between lines.
    """

    width = "full"
    frame = "bare"
    lazy = True
    executor = web.lazy_list()
    seeded: ClassVar[int] = 200
    cap: ClassVar[int] = 1000
    every: ClassVar[float] = 1.0

    @classmethod
    def reactions(cls, ref: PlaneRef) -> list[nu.Nu]:
        """A line a second at the end, while a tab shows it."""
        return [
            produce(cells.LINE, "l", seeded=cls.seeded, cap=cls.cap, every=cls.every, first=False)
        ]


class Feed(Plane, arrangement.List, viewport.Virtualize):
    """A feed: newest at the top, new posts landing there while you read, older ones loaded at the bottom.

    It stops at :attr:`cap` posts.

    Attributes:
        seeded: How many posts the install makes.
        cap: How many posts it stops at.
        every: Seconds between posts.
    """

    frame = "bare"
    lazy = True
    newest_first = True
    window = 30
    executor = web.lazy_list()
    seeded: ClassVar[int] = 300
    cap: ClassVar[int] = 600
    every: ClassVar[float] = 4.0

    @classmethod
    def reactions(cls, ref: PlaneRef) -> list[nu.Nu]:
        """A post every few seconds at the top, while a tab shows it."""
        return [
            produce(cells.POST, "p", seeded=cls.seeded, cap=cls.cap, every=cls.every, first=True)
        ]


class Slides(Plane, arrangement.List, viewport.Scroll):
    """A deck, full width, bare, no gutter: a slide's buttons ask, the prog scrolls to the next one."""

    width = "full"
    frame = "bare"
    gutter = False

    @classmethod
    def reactions(cls, ref: PlaneRef) -> list[nu.Nu]:
        """The slide in view, kept from the scroll, and a scroll to the one after or before it on each ask.

        The slide in view is the one under the middle of the view: the
        slides stand about a screen tall each, so its share of the scroll
        says which.
        """
        deck = nuspace.Cell.from_id(here_id()).state(kit.Deck)

        def steer(at: nu.ObjectRef) -> nu.Nu:
            def seen(event: nu.ObjectRef) -> nu.Nu:
                said = nu.Dict(event)
                top = nu.Float(said.get_item("top", 0))
                height = nu.Float(said.get_item("height", 0))
                whole = nu.Float(said.get_item("max", 0)) + height

                def put(ids: nu.ObjectRef) -> nu.Nu:
                    n = nu.List(ids).len()
                    i = nu.int((top + height / 2) * nu.Float(n) / whole)
                    return nu.IfDo((whole > 0).and_(n > 0), at.set(nu.If(i >= n, n - 1, i)))

                return nu.let(put, ids=atomic(_cells()))

            def asked(_: nu.ObjectRef) -> nu.Nu:
                def go(ids: nu.ObjectRef, step: nu.ObjectRef) -> nu.Nu:
                    held = nu.List(ids)
                    want = nu.Int(at) + nu.Int(step)
                    last = held.len() - 1

                    def turn(to: nu.ObjectRef) -> nu.Nu:
                        cell = nu.Str(held[nu.Int(to)])
                        return at.set(to) >> ref.viewport.to_cell(cell, smooth=True)

                    # Read once into a frame: ``want`` reads ``at``, which the turn moves.
                    clamped = nu.If(want < 0, 0, nu.If(want > last, last, want))
                    return nu.IfDo(held.len() > 0, nu.let(turn, to=clamped))

                return nu.let(go, ids=atomic(_cells()), step=atomic(deck.step.fallback(0)))

            return nu.ParallelAsync(
                nu.ReactEvery(ref.viewport.on_scrolled(), seen),
                nu.ReactEvery(atomic(deck.asks.on_change()), asked),
            )

        return [nu.let(steer, at=0)]


class Article(Plane, arrangement.List):
    """An article to read: no adding or removing, nothing moves, bare, no gutter."""

    arrangement_enabled = False
    frame = "bare"
    gutter = False
