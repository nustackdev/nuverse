"""``Plane``: the base every plane prog is built from, and ``build()``, which folds its class line.

A plane draws itself: its prog supervises its cells and drives its
PlaneRef (:mod:`nuspace.web.refs.plane`) the way a cell's prog drives the
cell's ui. A prog is a class line read once, at build::

    class DocPlane(Plane, Layout, Edit, Scrollbar): ...
    prog = DocPlane.build()

``Plane`` brings ``supervise``, the first paint (``protocol`` and the
``caps`` the line names) and the kept props ``width``, ``frame`` and
``editable`` (:func:`~.kept.kept`), kept in its own State Shape,
:class:`Kept`. Each half after it brings its own handlers and painters,
its cap, its own State Shape when it keeps anything, and maybe what
``supervise`` keeps arms for. Everything a half reads, it reads where the prog runs (``Here``), so
one built prog serves every plane and every slot that runs it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

import nu
import nustd.kv
from nu.lang import UNSET, Unset
from nuspace.kernel.here import Here, here_id
from nuspace.utils import policies
from nuspace.web.refs.plane import CAPS, FRAME, FRAMES, WIDTH, WIDTHS, here
from nuverse.progs.blocks import supervise
from nuverse.progs.blocks.children import listed, membership

from ._legacy import adopted, taken
from ._state import state_of
from .kept import kept


if TYPE_CHECKING:
    from collections.abc import Callable

    from nuspace.web.refs.plane import PlaneRef


__all__ = ["Kept", "Plane", "on_tab", "unlocked"]


class Kept(nu.Shape):
    """The base's kept props on the plane's State. Each unset means the preset's default.

    ``width`` one of ``WIDTHS``, ``frame`` one of ``FRAMES``, ``editable``
    the lock (false turns editing off, the halves stay).
    """

    width = nustd.kv.StrRef.slot()
    frame = nustd.kv.StrRef.slot()
    editable = nustd.kv.BoolRef.slot()


def unlocked(default: bool) -> nu.Bool:
    """Whether the running plane takes edits: its ``editable``, ``default`` (the preset's) while unset."""
    return nu.Bool(state_of(Kept).editable.fallback(default))


def on_tab() -> nu.Bool:
    """Whether the running plane runs in a slot of a tab: its env names ``web``, as nav's runs do."""
    return nu.Bool(nu.Dict(Here.env).contains("web"))


class Plane:
    """A plane's prog: ``supervise`` its cells, and on a tab draw its PlaneRef.

    The class attrs are the preset's defaults, read at build. A subclass
    sets them in its body. ``NAME`` and ``SOURCE`` are made for every
    subclass: the source a plane stores is a shim that builds it where the
    run is hosted, so its code ships with the package and is never baked
    into the space.

    Attributes:
        place: Where a cell runs (:mod:`nuverse.progs.blocks.placements`), a
            ``staticmethod``. None runs each in the plane's process, as a task.
        width: The width drawn while State holds none, one of ``WIDTHS``.
        frame: The cell frame drawn while State holds none, one of ``FRAMES``.
        editable: The lock while State holds none: false refuses edits.
        NAME: The shim's first line. Default: the class's dotted path.
        SOURCE: The shim a plane stores to run this prog.
    """

    place: ClassVar[Callable[..., nu.Nu] | None] = None
    width: ClassVar[str] = WIDTH
    frame: ClassVar[str] = FRAME
    editable: ClassVar[bool] = True
    NAME: ClassVar[str] = "plane"
    SOURCE: ClassVar[str] = ""

    def __init_subclass__(cls, **kwargs: object) -> None:
        super().__init_subclass__(**kwargs)
        cls.NAME = vars(cls).get("NAME") or f"{cls.__module__}.{cls.__qualname__}"
        cls.SOURCE = (
            f"# {cls.NAME}\nfrom {cls.__module__} import {cls.__name__}\n\n"
            f"out = {cls.__name__}.build()\n"
        )

    # --- The fold --------------------------------------------------------------------------

    @classmethod
    def line(cls) -> list[type]:
        """The class line, base first: what :meth:`build` folds."""
        return [k for k in reversed(cls.__mro__) if k is not object]

    @classmethod
    def caps(cls) -> list[str]:
        """The caps the line names, in the protocol's order."""
        named = {vars(k)["cap"] for k in cls.line() if "cap" in vars(k)}
        return [c for c in CAPS if c in named]

    @classmethod
    def _own(cls, hook: str) -> Callable[..., nu.Nu] | None:
        """The nearest half's own ``hook``, None when no half has one."""
        for k in cls.__mro__:
            if hook in vars(k):
                return vars(k)[hook].__get__(None, cls)
        return None

    @classmethod
    def items(cls) -> nu.List:
        """What ``supervise`` keeps arms for on a tab: a half's own (a window), else every live cell."""
        own = cls._own("_items")
        return listed() if own is None else own()

    @classmethod
    def wake(cls) -> nu.Nu:
        """What says :meth:`items` moved: a half's own, else the plane's membership."""
        own = cls._own("_wake")
        return membership() if own is None else own()

    @classmethod
    def _adopt(cls, row: nu.Dict) -> nu.Nu:
        """Temporary (:mod:`._legacy`): width and lock from the plane's old view row, where unset."""
        state = state_of(Kept)
        return taken(row, {"width": state.width, "editable": state.editable})

    @classmethod
    def _arms(cls, ref: PlaneRef) -> list[nu.Nu]:
        """The kept props' handlers and painters."""
        state = state_of(Kept)
        return [
            *kept(
                ref,
                "width",
                state.width,
                cls.width,
                ref.set_width,
                valid=lambda v: nu.List.of(*WIDTHS).contains(v),
            ),
            *kept(
                ref,
                "frame",
                state.frame,
                cls.frame,
                ref.set_frame,
                valid=lambda v: nu.List.of(*FRAMES).contains(v),
            ),
            *kept(
                ref,
                "editable",
                state.editable,
                cls.editable,
                ref.set_editable,
                valid=lambda v: nu.IsInstance(v, bool),
            ),
        ]

    @classmethod
    def build(cls, *, place: Callable[..., nu.Nu] | Unset | None = UNSET) -> nu.Nu:
        """The prog: on a tab, ``supervise`` beside the line's ui arms; headless, ``supervise`` alone.

        The ui arms are the line's handlers and painters, each kept alive on
        its own (``nuspace.utils.policies.kept``): one failing never takes
        ``supervise`` or a sibling down. Headless (no ``web`` in the env:
        ``/.init``, agents, jobs, tests) there is no PlaneRef to talk to, so
        nothing is drawn and every live cell is supervised.

        Args:
            place: Where a cell runs, over the class's ``place``.
        """
        placing = cls.place if place is UNSET else place
        ref = here()
        arms = [
            policies.kept(arm, "plane", here_id())
            for k in cls.line()
            if "_arms" in vars(k)
            for arm in vars(k)["_arms"].__get__(None, cls)(ref)
        ]
        halves = [vars(k)["_adopt"].__get__(None, cls) for k in cls.line() if "_adopt" in vars(k)]
        # Before any arm: the Layout painter's first heal would set the slot it adopts into.
        old = policies.isolated(adopted(halves), "plane adopt", here_id())
        painted = policies.isolated(ref.set_caps(cls.caps()), "plane caps", here_id())
        drawn = (
            old
            >> painted
            >> nu.ParallelAsync(supervise(placing, items=cls.items, wake=cls.wake), *arms)
        )
        for k in cls.line():
            if "_around" in vars(k):
                drawn = vars(k)["_around"].__get__(None, cls)(drawn)
        return nu.IfDo(on_tab(), drawn, supervise(placing))
