"""A plane's first paint, category by category: each switch on exactly when its mixin is in the line.

Every category paints once (:meth:`~nuverse.plane._mixin.Category.enable`),
asking each of its mixins in the line for its part: viewport's switches
(Scroll, Screen, Virtualize) in one write then the follow command (Follow),
membership's switches (Add, Remove) in one write. The lines here are run on
a tab with no socket and read back as the browser would hold them.
"""

from __future__ import annotations

import asyncio
import contextlib
import itertools
from typing import TYPE_CHECKING

import pytest
from _support import fixed
from _support.plane import SRC, Tab, do, running, started, until

import nu
from nuspace.shapes import ROOT
from nuspace.web.refs.plane.membership import ADD_ENABLED, REMOVE_ENABLED
from nuspace.web.refs.plane.viewport import (
    FOLLOW,
    FOLLOW_BOTTOM,
    SCREEN_ENABLED,
    SCROLL_ENABLED,
    VIRTUALIZE_ENABLED,
)
from nuverse.plane import (
    BoardPlane,
    ChatPlane,
    DocPlane,
    ListPlane,
    Plane,
    arrangement,
    executors,
    membership,
    viewport,
)
from nuverse.plane.viewport import Viewport


if TYPE_CHECKING:
    from collections.abc import AsyncIterator


#: Each viewport switch and the mixin that turns it on.
VIEWPORT = {
    SCROLL_ENABLED: viewport.Scroll,
    SCREEN_ENABLED: viewport.Screen,
    VIRTUALIZE_ENABLED: viewport.Virtualize,
}

#: Each membership switch and the mixin that turns it on.
MEMBERSHIP = {ADD_ENABLED: membership.Add, REMOVE_ENABLED: membership.Remove}

VIEWPORT_MIXINS = (viewport.Scroll, viewport.Screen, viewport.Virtualize, viewport.Follow)


def subsets(mixins: tuple[type, ...]) -> list[tuple[type, ...]]:
    """Every non-empty subset of ``mixins``, in their order."""
    return [c for n in range(1, len(mixins) + 1) for c in itertools.combinations(mixins, n)]


def ids(line: tuple[type, ...]) -> str:
    return "+".join(m.__name__ for m in line)


@pytest.fixture
async def p(store) -> str:
    """Plane ``p``, cells ``a`` and ``b``, and a started run of it: the run's id."""
    await do(store, fixed.plane(ROOT, SRC, id="p", name="p"))
    await do(store, fixed.cell("p", SRC, id="a") >> fixed.cell("p", SRC, id="b"))
    return await started(store)


@contextlib.asynccontextmanager
async def drawn(store, run: str, plane: type[Plane]) -> AsyncIterator[Tab]:
    """``plane`` built and run as ``p``'s in a slot of a tab, until its first paint is all there."""
    tab = Tab()
    async with running(store, run, plane.build(), tab) as task:
        await until(lambda: SCROLL_ENABLED in tab.props() or task.done())
        yield tab


def line_of(*mixins: type, **attrs: object) -> type[Plane]:
    """A plane of ``mixins`` (behind a List unless one is an arrangement), with ``attrs`` set."""
    arranged = any(issubclass(m, arrangement.Arrangement) for m in mixins)
    bases = (Plane, *mixins) if arranged else (Plane, arrangement.List, *mixins)
    return type("Line", bases, {"__module__": __name__, **attrs})


# --- The hooks, without a tab ---------------------------------------------------------------


@pytest.mark.parametrize("line", subsets(VIEWPORT_MIXINS), ids=ids)
def test_each_viewport_hook_is_on_exactly_when_its_mixin_is_in_the_line(line):
    cls = line_of(*line)
    assert cls.scrolls() is (viewport.Scroll in line)
    assert cls.screens() is (viewport.Screen in line)
    assert cls.virtualizes() is (viewport.Virtualize in line)
    assert cls.follows() is (viewport.Follow in line)


@pytest.mark.parametrize("line", subsets((membership.Add, membership.Remove)), ids=ids)
def test_each_membership_hook_is_on_exactly_when_its_mixin_is_in_the_line(line):
    cls = line_of(*line)
    assert cls.adds() is (membership.Add in line)
    assert cls.removes() is (membership.Remove in line)


def test_the_category_alone_turns_nothing_on():
    assert (Viewport.scrolls(), Viewport.screens(), Viewport.virtualizes(), Viewport.follows()) == (
        False,
        False,
        False,
        False,
    )
    assert (membership.Membership.adds(), membership.Membership.removes()) == (False, False)


def test_a_switch_is_a_class_attr_a_line_can_turn_off():
    cls = line_of(viewport.Virtualize, viewport.Scroll, virtualize_enabled=False)
    assert (cls.virtualizes(), cls.scrolls()) == (False, True)


def test_virtualize_and_follow_need_no_scroll():
    """Neither reads the scroll: both build in a line without it."""
    assert isinstance(line_of(viewport.Virtualize, viewport.Follow).build(), nu.Nu)
    assert not issubclass(ChatPlane, viewport.Scroll)


def test_a_lazy_list_executor_needs_a_list_and_nothing_else():
    class Bare(Plane, arrangement.List):
        lazy = True
        executor = executors.web.lazy_list()

    class NoList(Plane, viewport.Scroll):
        executor = executors.web.lazy_list()

    assert isinstance(Bare.build(), nu.Nu)
    with pytest.raises(TypeError, match="needs List"):
        NoList.build()


# --- On a tab: viewport ---------------------------------------------------------------------


@pytest.mark.parametrize("line", subsets(VIEWPORT_MIXINS), ids=ids)
async def test_viewport_paints_each_switch_once_on_exactly_when_its_mixin_is_in_the_line(
    store, p, line
):
    async with drawn(store, p, line_of(*line)) as tab:
        pass
    props = tab.props()
    assert {k: props[k] for k in VIEWPORT} == {k: m in line for k, m in VIEWPORT.items()}
    # One write for the category, whatever subcategories the line holds.
    assert sum(1 for w in tab.writes() if VIEWPORT.keys() & w.keys()) == 1
    assert next(w for w in tab.writes() if SCROLL_ENABLED in w).keys() == VIEWPORT.keys()


@pytest.mark.parametrize("line", subsets(VIEWPORT_MIXINS), ids=ids)
async def test_follow_sends_bottom_once_after_the_switches_and_only_when_in_the_line(
    store, p, line
):
    async with drawn(store, p, line_of(*line)) as tab:
        if viewport.Follow in line:
            await until(tab.follows)
        else:
            await asyncio.sleep(0.1)
    if viewport.Follow not in line:
        assert tab.follows() == []
        return
    assert tab.follows() == [{"mode": FOLLOW_BOTTOM}]
    switches = next(
        i for i, f in enumerate(tab.frames) if f.op == "write" and SCROLL_ENABLED in f.payload
    )
    follow = next(i for i, f in enumerate(tab.frames) if f.op == FOLLOW)
    assert switches < follow


async def test_a_line_with_no_viewport_mixin_paints_no_viewport_switch(store, p):
    cls = line_of(membership.Add)
    tab = Tab()
    async with running(store, p, cls.build(), tab):
        await until(lambda: ADD_ENABLED in tab.props())
        await asyncio.sleep(0.1)
    assert not VIEWPORT.keys() & tab.props().keys()
    assert tab.follows() == []


async def test_a_switch_turned_off_in_the_line_paints_off(store, p):
    cls = line_of(viewport.Virtualize, viewport.Screen, virtualize_enabled=False)
    async with drawn(store, p, cls) as tab:
        pass
    props = tab.props()
    assert (props[VIRTUALIZE_ENABLED], props[SCREEN_ENABLED], props[SCROLL_ENABLED]) == (
        False,
        True,
        False,
    )


# --- On a tab: membership -------------------------------------------------------------------


@pytest.mark.parametrize("line", subsets((membership.Add, membership.Remove)), ids=ids)
@pytest.mark.parametrize(
    "arranged", [arrangement.List, arrangement.Layout], ids=lambda a: a.__name__
)
async def test_membership_paints_each_switch_once_on_exactly_when_its_mixin_is_in_the_line(
    store, p, line, arranged
):
    async with drawn(store, p, line_of(arranged, *line, viewport.Scroll)) as tab:
        await until(lambda: ADD_ENABLED in tab.props())
    props = tab.props()
    assert {k: props[k] for k in MEMBERSHIP} == {k: m in line for k, m in MEMBERSHIP.items()}
    assert sum(1 for w in tab.writes() if MEMBERSHIP.keys() & w.keys()) == 1


async def test_a_line_with_no_membership_mixin_paints_no_membership_switch(store, p):
    async with drawn(store, p, line_of(viewport.Scroll)) as tab:
        await asyncio.sleep(0.1)
    assert not MEMBERSHIP.keys() & tab.props().keys()


# --- Presets --------------------------------------------------------------------------------


def test_chat_plane_is_a_lazy_virtualized_list_that_follows():
    assert all(
        issubclass(ChatPlane, m)
        for m in (arrangement.List, viewport.Virtualize, viewport.Follow, membership.Add)
    )
    assert not issubclass(ChatPlane, viewport.Scroll)
    assert not issubclass(ChatPlane, membership.Remove)
    assert (ChatPlane.lazy, ChatPlane.frame) == (True, "bare")
    assert isinstance(ChatPlane.executor, executors.web.LazyList)


#: Each preset's first paint: view, switches, and whether it follows.
PAINTS = {
    DocPlane: (("doc", "full"), (True, False, False), (True, True), False),
    BoardPlane: (("board", "full"), (True, False, False), (True, True), False),
    ListPlane: (("doc", "full"), (True, False, False), (True, True), False),
    ChatPlane: (("doc", "bare"), (False, False, True), (True, False), True),
}


@pytest.mark.parametrize("preset", list(PAINTS), ids=lambda c: c.__name__)
async def test_each_preset_builds_and_paints_its_lines_switches(store, p, preset):
    view, switches, members, follows = PAINTS[preset]
    async with drawn(store, p, preset) as tab:
        await until(lambda: ADD_ENABLED in tab.props())
        if follows:
            await until(tab.follows)
        else:
            await asyncio.sleep(0.1)
    props = tab.props()
    assert (props["view.width"], props["view.frame"]) == view
    assert (props[SCROLL_ENABLED], props[SCREEN_ENABLED], props[VIRTUALIZE_ENABLED]) == switches
    assert (props[ADD_ENABLED], props[REMOVE_ENABLED]) == members
    assert tab.follows() == ([{"mode": FOLLOW_BOTTOM}] if follows else [])
