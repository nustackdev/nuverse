"""``Plane``: the base every plane prog is built from, and ``build()``, which folds its class line.

A plane is a base, mixins by category and an executor::

    class DocPlane(Plane, arrangement.Layout, membership.Add, membership.Remove, viewport.Scroll): ...
    prog = DocPlane.build()

The base carries the View settings (``width``, ``frame``, ``gutter``),
prog-declared and painted on first paint, never kept. The mixins say what
the UI can do (:mod:`.arrangement`, :mod:`.membership`, :mod:`.viewport`);
the executor says how the children run (:mod:`.executors`). Everything a
part reads, it reads where the prog runs (``Here``), so one built prog
serves every plane and every slot that runs it.

A preset that does something of its own (a deck turning its slides, a
log appending its lines) defines ``reactions`` on its class, as a mixin
does, never a mixin of one use::

    class Slides(Plane, arrangement.List, viewport.Scroll):
        @classmethod
        def reactions(cls, ref):
            return [nu.ReactEvery(ref.viewport.on_scrolled(), seen)]
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, ClassVar

import nu
from nu.lang import UNSET, Unset
from nuspace.kernel.here import here_id
from nuspace.utils import policies
from nuspace.web.refs.plane import here

from ._mixin import Category, Mixin, on_tab
from .arrangement import Arrangement
from .executors import Executor, supervise
from .membership import Membership


if TYPE_CHECKING:
    from nuspace.web.refs.plane import PlaneRef


__all__ = ["Plane"]


class Plane:
    """A plane's prog: its executor, and on a tab its PlaneRef drawn beside it.

    The class attrs are the preset's, read at build. ``NAME`` and ``SOURCE``
    are made for every subclass: the source a plane stores is a shim that
    builds it where the run is hosted, so its code ships with the package
    and is never baked into the space.

    A preset's own behaviour is a classmethod ``reactions(cls, ref)`` on
    it, returning terms that listen to ``ref`` (its scroll, its size) or to
    State and drive ``ref`` back, as a mixin's do. The fold runs the
    ``reactions`` every class of the line defines itself, beside the
    mixins', each kept alive on its own, on a tab only and isolated from
    the executor. So an override never calls ``super()``: the classes
    above add their own already. ``Plane`` defines none, so calling
    ``reactions`` on a line still reaches its mixins'.

    Attributes:
        width: ``view.width``: ``doc``, ``board`` or ``full``.
        frame: ``view.frame``: ``full`` or ``bare``.
        gutter: ``view.gutter``: the empty space under the last cell.
        executor: How the children run (:mod:`.executors`).
        NAME: The shim's first line. Default: the class's dotted path.
        SOURCE: The shim a plane stores to run this prog.
    """

    width: ClassVar[str] = "doc"
    frame: ClassVar[str] = "full"
    gutter: ClassVar[bool] = True
    executor: ClassVar[Executor] = supervise()
    NAME: ClassVar[str] = "plane"
    SOURCE: ClassVar[str] = ""

    def __init_subclass__(cls, **kwargs: object) -> None:
        super().__init_subclass__(**kwargs)
        cls.NAME = vars(cls).get("NAME") or f"{cls.__module__}.{cls.__qualname__}"
        cls.SOURCE = cls.source()

    @classmethod
    def source(cls, **view: str | bool) -> str:
        """The shim a plane stores, with View settings given at install over the class's."""
        said = ", ".join(
            f"{k}={json.dumps(v) if isinstance(v, str) else repr(v)}" for k, v in view.items()
        )
        return (
            f"# {cls.NAME}\nfrom {cls.__module__} import {cls.__name__}\n\n"
            f"out = {cls.__name__}.build({said})\n"
        )

    # --- The fold --------------------------------------------------------------------------

    @classmethod
    def line(cls) -> list[type]:
        """The class line, base first: what :meth:`build` folds."""
        return [k for k in reversed(cls.__mro__) if k is not object]

    @classmethod
    def check(cls, executor: Executor) -> None:
        """The line's structure.

        Raises:
            TypeError: Two arrangements, a membership mixin without one, or
                a mixin ``executor`` requires missing from the line.
        """
        kinds = {
            vars(k)["kind"] for k in cls.line() if issubclass(k, Arrangement) and "kind" in vars(k)
        }
        kinds.discard("")
        if len(kinds) > 1:
            msg = f"{cls.__name__}: one arrangement per plane, the line has {sorted(kinds)}"
            raise TypeError(msg)
        if issubclass(cls, Membership) and not kinds:
            msg = f"{cls.__name__}: Add and Remove need an arrangement, put List or Layout in the line"
            raise TypeError(msg)
        missing = [r.__name__ for r in executor.requires if not issubclass(cls, r)]
        if missing:
            msg = (
                f"{cls.__name__}: {type(executor).__name__} needs {', '.join(missing)} in the line"
            )
            raise TypeError(msg)

    @classmethod
    def _first(cls, ref: PlaneRef, width: str, frame: str, gutter: bool) -> nu.Nu:
        """The first paint: the protocol, the View settings, then each category's switches."""
        enables = [
            vars(k)["enable"].__get__(None, cls)(ref)
            for k in cls.line()
            if issubclass(k, Category) and vars(k).get("category")
        ]
        return nu.Sequential(ref.paint_protocol(), ref.view.set(width, frame, gutter), *enables)

    @classmethod
    def _reactions(cls, ref: PlaneRef) -> list[nu.Nu]:
        """Every ``reactions`` a class of the line defines, the mixins' and the presets' own, each kept alive on its own."""
        return [
            policies.kept(arm, "plane", here_id())
            for k in cls.line()
            if "reactions" in vars(k)
            for arm in vars(k)["reactions"].__get__(None, cls)(ref)
        ]

    @classmethod
    def _around(cls, prog: nu.Nu, *, tab: bool) -> nu.Nu:
        """``prog`` inside what the line's mixins put around it (``around``), base first."""
        for k in cls.line():
            if issubclass(k, Mixin) and "around" in vars(k):
                prog = vars(k)["around"].__get__(None, cls)(prog, tab=tab)
        return prog

    @classmethod
    def build(
        cls,
        *,
        executor: Executor | Unset = UNSET,
        width: str | Unset = UNSET,
        frame: str | Unset = UNSET,
        gutter: bool | Unset = UNSET,
    ) -> nu.Nu:
        """The prog: on a tab the executor beside the UI part; headless the executor alone.

        The UI part (first paint, then every mixin's reactions) is isolated:
        a failure there never takes the executor down. Headless (no ``web``
        in the env: ``/.init``, agents, jobs, tests) there is no PlaneRef to
        talk to. A mixin may put something around either (``around``: List
        binds its window there).

        Args:
            executor: Over the class's ``executor``.
            width: ``view.width`` over the class's, as an install chooses it.
            frame: ``view.frame`` over the class's.
            gutter: ``view.gutter`` over the class's.

        Raises:
            TypeError: The line's structure is wrong (:meth:`check`).
        """
        if executor is not UNSET and executor != cls.executor:
            # The line with this executor, so a mixin reading ``cls.executor`` reads the one that runs.
            given = {"executor": executor, "NAME": cls.NAME, "__module__": cls.__module__}
            return type(cls.__name__, (cls,), given).build(width=width, frame=frame, gutter=gutter)
        running = cls.executor
        cls.check(running)
        ref = here()
        first = cls._first(
            ref,
            cls.width if width is UNSET else width,
            cls.frame if frame is UNSET else frame,
            cls.gutter if gutter is UNSET else gutter,
        )
        painted = policies.isolated(first, "plane paint", here_id())
        ui = policies.isolated(
            painted >> nu.ParallelAsync(*cls._reactions(ref)), "plane", here_id()
        )
        body = running.term(cls)
        tabbed = cls._around(nu.ParallelAsync(body, ui), tab=True)
        return nu.IfDo(on_tab(), tabbed, cls._around(body, tab=False))
